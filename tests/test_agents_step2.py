"""Step 2: validation and deterministic agents (form, policy, document)."""

import json

import pytest

from vericlaim import config
from vericlaim.agents import document_agent, form_agent, policy_agent
from vericlaim.agents.base import safe_run, unique_id
from vericlaim.agents.document_agent import find_amount, parse_amount
from vericlaim.inspect_claim import analyze_claim, load_all_claims
from vericlaim.loaders import load_claims, load_policies, validate_against_contract_schema
from vericlaim.schemas import Evidence, EvidenceStore, ErrorState, SourceType
from vericlaim.validation import validate_claim


@pytest.fixture(scope="module")
def policies():
    return load_policies(config.POLICIES_PATH)


@pytest.fixture(scope="module")
def analyses(policies):
    return {cid: analyze_claim(c, policies) for cid, c in load_all_claims().items()}


def attr(analysis, evidence_id, key):
    ev = analysis.store.get(evidence_id)
    assert ev is not None, f"{evidence_id} absent de {sorted(analysis.store.ids())}"
    return ev.attributes[key]


def states(errors):
    return [e.state for e in errors]


# --- Repository cases --------------------------------------------------------


def test_clm_syn_001(analyses):
    a = analyses["CLM-SYN-001"]
    assert a.validation.is_valid
    assert a.validation.missing_documents == []
    assert attr(a, "ev-pdf-estimate-amount", "amount_eur") == 1850
    assert attr(a, "ev-policy-incident-covered", "covered") is True
    assert attr(a, "ev-policy-period", "incident_in_period") is True
    assert a.store.get("ev-pdf-estimate-amount").source_ref == "repair-estimate.txt#Montant total TTC"
    assert a.store.get("ev-form-incident-date").source_ref == "claims.json#/incident/date"
    assert a.errors == []


def test_clm_syn_002_missing_estimate(analyses):
    a = analyses["CLM-SYN-002"]
    assert a.validation.is_valid
    assert a.validation.missing_documents == ["repair_estimate"]
    assert ErrorState.NEEDS_HUMAN_REVIEW in states(a.validation.errors)
    assert attr(a, "ev-form-description", "declared_severity") == "minor"
    assert a.store.get("ev-pdf-estimate-amount") is None


def test_clm_syn_003_fraud_signals(analyses):
    a = analyses["CLM-SYN-003"]
    assert attr(a, "ev-form-amount", "amount_eur") == 9800
    assert attr(a, "ev-pdf-estimate-amount", "amount_eur") == 1850
    assert attr(a, "ev-form-description", "declared_severity") == "major"
    indicators = attr(a, "ev-form-risk-indicators", "indicators")
    assert "overnight" in indicators and "alleged" in indicators
    assert a.store.get("ev-form-risk-indicators").confidence == 0.7
    assert attr(a, "ev-policy-period", "policy_age_days_at_incident") < 183


def test_clm_syn_004_not_covered(analyses):
    a = analyses["CLM-SYN-004"]
    assert attr(a, "ev-policy-incident-covered", "covered") is False
    assert attr(a, "ev-policy-incident-covered", "required_coverage") is None


def test_clm_demo_001_inline_policy(analyses):
    a = analyses["CLM-DEMO-001"]
    assert a.validation.is_valid
    policy = a.validation.policy
    assert policy is not None and policy.product == "inline"
    assert policy.policy_id == "POL-SYN-001"
    assert policy.coverage == ["collision_damage"]
    assert policy.deductible_eur == 300
    assert policy.effective_from is None and policy.effective_to is None
    assert attr(a, "ev-policy-period", "incident_in_period") is None
    assert a.store.get("ev-policy-period").confidence == 0.5
    assert attr(a, "ev-form-declared-at", "reporting_delay_days") == 1
    assert a.store.get("ev-form-incident-date").source_ref == "claim.json#/incident/date"
    assert attr(a, "ev-pdf-estimate-amount", "amount_eur") == 1850


@pytest.mark.parametrize("claim_id", ["CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004", "CLM-DEMO-001"])
def test_store_matches_schema_and_ids_unique(analyses, claim_id):
    a = analyses[claim_id]
    assert validate_against_contract_schema(a.store.to_contract_json()) == []
    assert a.schema_errors == []
    ids = [e.evidence_id for e in a.store.evidences]
    assert len(ids) == len(set(ids))


# --- Perturbations -----------------------------------------------------------


def make_claim(tmp_path, files=None, attachments=None, **overrides):
    """Write files + a claims.json into tmp_path and load it back."""
    for name, content in (files or {}).items():
        path = tmp_path / name
        path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
    raw = {
        "claim_id": "CLM-T",
        "policy_id": "POL-SYN-AUTO-001",
        "incident": {"date": "2026-11-17", "type": "collision", "description": "Lateral impact while parking."},
        "estimated_amount_eur": 1000,
        "attachments": attachments if attachments is not None else list(files or {}),
    }
    raw.update(overrides)
    (tmp_path / "claims.json").write_text(json.dumps([raw]), encoding="utf-8")
    (claim,) = load_claims(tmp_path / "claims.json")
    return claim


PHOTO = '<svg xmlns="http://www.w3.org/2000/svg"></svg>'


def test_unknown_policy_is_invalid(tmp_path, policies):
    claim = make_claim(tmp_path, {"photo.svg": PHOTO}, policy_id="POL-NOPE")
    result = validate_claim(claim, policies)
    assert result.is_valid is False
    assert result.policy is None
    assert ErrorState.INVALID_INPUT in states(result.errors)
    # The pipeline still runs without a policy.
    a = analyze_claim(claim, policies)
    assert a.store.get("ev-policy-coverage") is None
    assert a.schema_errors == []


def test_empty_estimate_is_low_quality(tmp_path, policies):
    claim = make_claim(tmp_path, {"photo.svg": PHOTO, "devis.txt": b""})
    result = validate_claim(claim, policies)
    assert ErrorState.LOW_QUALITY in states(result.errors)
    assert "repair_estimate" in result.missing_documents  # an empty file does not count
    store = EvidenceStore(claim_id=claim.claim_id)
    assert ErrorState.LOW_QUALITY in states(document_agent.run(claim, store))


def test_estimate_without_amount_extraction_failed(tmp_path, policies):
    claim = make_claim(tmp_path, {"photo.svg": PHOTO, "devis.txt": "Bonjour"})
    store = EvidenceStore(claim_id=claim.claim_id)
    errors = safe_run("document_agent", document_agent.run, claim, store)
    assert states(errors) == [ErrorState.EXTRACTION_FAILED]
    assert errors[0].agent == "document_agent"
    assert store.get("ev-pdf-estimate-amount") is None


def test_amount_missing_but_other_fields_kept(tmp_path):
    claim = make_claim(tmp_path, {"devis.txt": "Devis\nReference: DV-42\nZone: capot\nDate du devis: 18/11/2026\n"})
    store = EvidenceStore(claim_id=claim.claim_id)
    errors = document_agent.run(claim, store)
    assert states(errors) == [ErrorState.EXTRACTION_FAILED]
    assert store.get("ev-pdf-estimate-reference").attributes["reference"] == "DV-42"
    assert store.get("ev-pdf-estimate-zone").attributes["zone"] == "capot"
    assert store.get("ev-pdf-estimate-date").attributes["estimate_date"] == "2026-11-18"


def test_missing_attachment_is_warning(tmp_path, policies):
    claim = make_claim(tmp_path, {"photo.svg": PHOTO}, attachments=["photo.svg", "absent-devis.txt"])
    result = validate_claim(claim, policies)
    assert any("absent-devis.txt" in w for w in result.warnings)
    assert result.is_valid
    a = analyze_claim(claim, policies)
    assert not any(e.state == ErrorState.EXTRACTION_FAILED for e in a.errors)


def test_invalid_date_is_invalid_input(tmp_path, policies):
    claim = make_claim(
        tmp_path,
        {"photo.svg": PHOTO},
        incident={"date": "2026-13-45", "type": "collision", "description": "Impact."},
    )
    result = validate_claim(claim, policies)
    assert result.is_valid is False
    assert any(e.state == ErrorState.INVALID_INPUT and "date" in e.message.lower() for e in result.errors)
    a = analyze_claim(claim, policies)  # agents do not crash
    assert a.store.get("ev-form-incident-date") is None
    assert a.store.get("ev-policy-period").attributes["incident_in_period"] is None
    assert a.schema_errors == []


def test_empty_description_and_negative_amount(tmp_path, policies):
    claim = make_claim(
        tmp_path,
        {"photo.svg": PHOTO},
        incident={"date": "2026-11-17", "type": "collision", "description": "  "},
        estimated_amount_eur=-5,
    )
    result = validate_claim(claim, policies)
    assert result.is_valid is False
    assert states(result.errors).count(ErrorState.INVALID_INPUT) == 2


def test_unsupported_extension_non_blocking(tmp_path, policies):
    claim = make_claim(tmp_path, {"photo.svg": PHOTO, "notes.docx": b"x", "repair-estimate.txt": "Total: 10 EUR"})
    result = validate_claim(claim, policies)
    assert ErrorState.INVALID_INPUT in states(result.errors)
    assert result.is_valid
    assert result.missing_documents == []


def test_corrupt_pdf_is_low_quality(tmp_path):
    claim = make_claim(tmp_path, {"devis.pdf": b"%PDF-1.4 garbage"})
    store = EvidenceStore(claim_id=claim.claim_id)
    errors = safe_run("document_agent", document_agent.run, claim, store)
    assert states(errors) == [ErrorState.LOW_QUALITY]


def test_estimate_detected_by_content(tmp_path, policies):
    claim = make_claim(tmp_path, {"photo.svg": PHOTO, "piece2.txt": "DEVIS DE REPARATION\nTotal: 500 EUR"})
    assert validate_claim(claim, policies).missing_documents == []


def test_missing_photo_needs_review(tmp_path, policies):
    claim = make_claim(tmp_path, {"repair-estimate.txt": "Total: 500 EUR"})
    result = validate_claim(claim, policies)
    assert result.missing_documents == ["damage_photo"]
    assert result.is_valid
    assert ErrorState.NEEDS_HUMAN_REVIEW in states(result.errors)


# --- Units -------------------------------------------------------------------


@pytest.mark.parametrize(
    "text, expected",
    [
        ("1850", 1850),
        ("1 850", 1850),
        ("1 850,50", 1850.5),
        ("1.850", 1850),
        ("1,850.00", 1850),
        ("1.850,00", 1850),
        ("18,50", 18.5),
        ("1850.5", 1850.5),
        ("12 345 678", 12345678),
    ],
)
def test_parse_amount(text, expected):
    assert parse_amount(text) == expected


@pytest.mark.parametrize(
    "text, amount, label",
    [
        ("Montant total TTC: 1850 EUR", 1850, "Montant total TTC"),
        ("montant total ttc : 1 850,00 €", 1850, "montant total ttc"),
        ("Sous-total: 100 EUR\nTotal HT: 1500 EUR\nTotal TTC: 1 800,00 EUR", 1800, "Total TTC"),
        ("Total amount: EUR 2,300.50", 2300.5, "Total amount"),
        ("Amount due 990 euros", 990, "Amount due"),
    ],
)
def test_find_amount(text, amount, label):
    found = find_amount(text)
    assert found is not None
    assert found[0] == amount and found[1] == label


def test_unique_id():
    store = EvidenceStore(claim_id="X")
    assert unique_id(store, "ev-a") == "ev-a"
    store.add(Evidence(evidence_id="ev-a", source_type=SourceType.FORM, claim="x", confidence=1))
    assert unique_id(store, "ev-a") == "ev-a-2"
    store.add(Evidence(evidence_id="ev-a-2", source_type=SourceType.FORM, claim="x", confidence=1))
    assert unique_id(store, "ev-a") == "ev-a-3"


def test_two_estimates_get_unique_ids(tmp_path):
    claim = make_claim(tmp_path, {"devis-a.txt": "Total: 100 EUR", "devis-b.txt": "Total: 200 EUR"})
    store = EvidenceStore(claim_id=claim.claim_id)
    assert document_agent.run(claim, store) == []
    assert store.get("ev-pdf-estimate-amount").attributes["amount_eur"] == 100
    assert store.get("ev-pdf-estimate-amount-2").attributes["amount_eur"] == 200


def test_safe_run_catches_exceptions():
    def boom(*_):
        raise RuntimeError("kaboom")

    errors = safe_run("x_agent", boom, 1)
    assert states(errors) == [ErrorState.EXTRACTION_FAILED]
    assert "kaboom" in errors[0].message


def test_form_and_policy_agents_direct(policies, tmp_path):
    claim = make_claim(tmp_path, {}, incident={"date": "2026-11-17", "type": "theft", "description": "Vol de nuit sans témoin."})
    store = EvidenceStore(claim_id=claim.claim_id)
    assert form_agent.run(claim, store) == []
    assert store.get("ev-form-risk-indicators").attributes["indicators"] == ["overnight", "no_witness"]
    assert policy_agent.run(claim, policies["POL-SYN-AUTO-001"], store) == []
    assert store.get("ev-policy-incident-covered").attributes["required_coverage"] == "theft"
    assert store.get("ev-policy-incident-covered").attributes["covered"] is True
