"""Tests for schemas and data loaders."""

import json

import pytest
from pydantic import ValidationError

from vericlaim import config
from vericlaim.loaders import (
    load_claims,
    load_contract,
    load_expected_results,
    load_policies,
    validate_against_contract_schema,
)
from vericlaim.schemas import Evidence, EvidenceStore, SourceType


def test_synthetic_claims_load():
    claims = {c.claim_id: c for c in load_claims(config.CLAIMS_PATH)}
    assert set(claims) == {"CLM-SYN-001", "CLM-SYN-002", "CLM-SYN-003", "CLM-SYN-004"}
    assert len(claims["CLM-SYN-002"].attachments) == 1
    assert claims["CLM-SYN-004"].incident.type == "mechanical_failure"
    # Relative paths resolve against claims.json and point to real files.
    att = claims["CLM-SYN-001"].attachments
    assert [a.type for a in att] == ["image", "document"]
    assert all(a.exists for a in att)


def test_sample_claim_loads():
    (claim,) = load_claims(config.SAMPLE_CLAIM_PATH)
    assert claim.claim_id == "CLM-DEMO-001"
    assert claim.policy_id == "POL-SYN-001"
    assert claim.estimated_amount_eur == 1850
    assert len(claim.attachments) == 4
    assert all(a.exists for a in claim.attachments)


def test_policies_deductibles():
    policies = load_policies(config.POLICIES_PATH)
    deductibles = [policies[f"POL-SYN-AUTO-00{i}"].deductible_eur for i in range(1, 5)]
    assert deductibles == [300, 500, 750, 0]


def test_contract_has_five_clauses():
    clauses = load_contract(config.CONTRACT_MD_PATH)
    assert [c.clause_id for c in clauses] == ["C-01", "C-02", "C-03", "C-04", "C-05"]
    assert clauses[1].title == "Mechanical failure"
    assert "excluded" in clauses[1].text


def test_expected_results_load():
    expected = load_expected_results(config.EXPECTED_RESULTS_PATH)
    assert expected["CLM-SYN-003"]["route"] == "fraud_review"


def test_expected_evidence_store_valid():
    data = json.loads(config.SAMPLE_EXPECTED_STORE_PATH.read_text(encoding="utf-8"))
    assert validate_against_contract_schema(data) == []
    store = EvidenceStore.model_validate(data)
    assert "ev-pdf-estimate-amount" in store.ids()
    # Round-trip stays schema-compliant.
    assert validate_against_contract_schema(store.to_contract_json()) == []


def test_invalid_evidence_id_rejected():
    with pytest.raises(ValidationError):
        Evidence(evidence_id="EV_Bad", source_type=SourceType.FORM, claim="x", confidence=1)


def test_duplicate_evidence_rejected():
    store = EvidenceStore(claim_id="CLM-X")
    ev = Evidence(evidence_id="ev-a", source_type=SourceType.FORM, claim="x", confidence=1)
    store.add(ev)
    with pytest.raises(ValueError):
        store.add(ev)
    assert store.get("ev-a") is ev and store.get("ev-missing") is None


def test_missing_attachment_does_not_raise(tmp_path):
    claim_file = tmp_path / "claim.json"
    claim_file.write_text(
        json.dumps(
            {
                "claim_id": "CLM-T",
                "policy_id": "POL-T",
                "incident": {"date": "2026-01-01", "type": "collision", "description": "d"},
                "attachments": ["absent.png"],
            }
        ),
        encoding="utf-8",
    )
    (claim,) = load_claims(claim_file)
    assert claim.attachments[0].exists is False
    assert claim.attachments[0].type == "image"


def test_invalid_store_reports_schema_errors():
    errors = validate_against_contract_schema({"claim_id": "X", "domain": "home"})
    assert errors
