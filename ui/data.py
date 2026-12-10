"""Accès aux données de l'interface : analyses (mises en cache), résultats publiés, dépôts et journal de revue."""
import json
import re
import secrets
from datetime import date, datetime
from pathlib import Path

import streamlit as st

from vericlaim.citations import citation_report
from vericlaim.core import DATA, PACK, ROOT, cases, index_contract, load, policy_index, process

RESULTS = ROOT / "results"
UPLOADS = DATA / "raw" / "uploads"
REVIEW_LOG = RESULTS / "tmp" / "review_log.json"
SAMPLE = DATA / "sample-claim"
EXAMPLE_FILES = (SAMPLE / "damage-left-side.svg", SAMPLE / "repair-estimate.txt")
EXAMPLE = dict(policy="POL-SYN-AUTO-001", date=date(2026, 11, 17), kind="collision",
               description="Choc latéral pendant une manœuvre de stationnement, portière avant gauche enfoncée.",
               amount=1850.0)
PHOTO_TYPES = ["svg", "png", "jpg", "jpeg"]
QUOTE_TYPES = ["txt", "pdf"]


# --- Moteur ------------------------------------------------------------------------
@st.cache_resource(show_spinner=False)
def engine_resources():
    return policy_index(), index_contract()


@st.cache_data(show_spinner=False)
def demo_claims():
    return {claim["claim_id"]: claim for claim in cases()}


@st.cache_data(show_spinner="Analyse du dossier en cours…")
def analyse_demo(claim_id):
    policies, contract = engine_resources()
    return process(demo_claims()[claim_id], policies, contract)


def report_for(result):
    return citation_report(result["decision"], result["evidence_store"])


# --- Résultats publiés --------------------------------------------------------------
@st.cache_data(show_spinner=False)
def _read(path, _mtime):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def read_result(name):
    path = RESULTS / name
    if not path.exists():
        return None
    return _read(str(path), path.stat().st_mtime)


def expected_results():
    return {item["claim_id"]: item for item in load(PACK / "expected-results.json")}


def published_cases():
    return {claim_id: read_result(f"{claim_id}.json") for claim_id in demo_claims()}


# --- Dossiers déposés ---------------------------------------------------------------
def _safe_name(name):
    stem = Path(name).name
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", stem).strip(".-")
    return cleaned or "piece"


def new_claim_id():
    return f"CLM-UPL-{datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(2).upper()}"


def submit_claim(values, photos, quote, use_example_files):
    """Enregistre les pièces dans data/raw/uploads/<id>/, analyse le dossier et renvoie (id, résultat)."""
    claim_id = new_claim_id()
    folder = UPLOADS / claim_id
    folder.mkdir(parents=True, exist_ok=True)
    attachments = []
    files = [(path.name, path.read_bytes()) for path in EXAMPLE_FILES] if use_example_files else []
    files += [(item.name, item.getvalue()) for item in photos or []]
    if quote is not None:
        files.append((quote.name, quote.getvalue()))
    for name, content in files:
        target = _safe_name(name)
        while target in attachments or target in ("claim.json", "result.json"):
            target = f"2-{target}"
        (folder / target).write_bytes(content)
        attachments.append(target)
    claim = {
        "claim_id": claim_id, "domain": "auto", "policy_id": values["policy"],
        "incident": {"date": values["date"].isoformat(), "type": values["kind"],
                     "description": values["description"].strip()},
        "estimated_amount_eur": float(values["amount"]),
        "attachments": attachments,
        "declared_at": date.today().isoformat(),
        "reported_by": "policyholder",
    }
    (folder / "claim.json").write_text(json.dumps(claim, indent=2, ensure_ascii=False), encoding="utf-8")
    policies, contract = engine_resources()
    result = process(claim, policies, contract, directory=folder)
    (folder / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    st.session_state.setdefault("uploaded", {})[claim_id] = result
    return claim_id, result


def uploaded_results():
    """Dossiers déposés : ceux de la session et ceux enregistrés localement."""
    found = {}
    if UPLOADS.exists():
        for path in sorted(UPLOADS.glob("CLM-UPL-*/result.json")):
            try:
                found[path.parent.name] = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
    found.update(st.session_state.get("uploaded", {}))
    return found


def all_cases():
    """Identifiant -> (origine, résultat) pour tous les dossiers consultables."""
    items = {claim_id: ("Dossier de démonstration", None) for claim_id in demo_claims()}
    items.update({claim_id: ("Dossier déposé", result) for claim_id, result in uploaded_results().items()})
    return items


def result_for(claim_id):
    origin, result = all_cases().get(claim_id, (None, None))
    if origin == "Dossier de démonstration":
        return analyse_demo(claim_id)
    return result


# --- File de revue ------------------------------------------------------------------
RISK_RANK = {"high": 3, "medium": 2, "unknown": 1, "low": 0}


def priority(decision):
    score = RISK_RANK.get(decision.get("fraud_risk"), 1) * 2 + len(decision.get("missing_documents", []))
    score += 2 if decision.get("route") == "fraud_review" else 0
    return score, ("Haute" if score >= 6 else "Moyenne" if score >= 2 else "Normale")


def review_queue():
    rows = []
    for claim_id in all_cases():
        result = result_for(claim_id)
        if not result or result["decision"]["route"] == "automatic":
            continue
        score, label = priority(result["decision"])
        rows.append(dict(claim_id=claim_id, result=result, priority=score, priority_label=label))
    return sorted(rows, key=lambda row: (-row["priority"], row["claim_id"]))


# --- Journal des actions de revue (démonstration) -----------------------------------
REVIEW_ACTIONS = {
    "validate": "Orientation validée",
    "request": "Pièce demandée",
    "expert": "Transmis à un expert",
}


def read_review_log():
    try:
        return json.loads(REVIEW_LOG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def log_review_action(claim_id, action):
    entries = read_review_log()
    entry = {"claim_id": claim_id, "action": action, "label": REVIEW_ACTIONS[action],
             "at": datetime.now().isoformat(timespec="seconds")}
    entries.append(entry)
    REVIEW_LOG.parent.mkdir(parents=True, exist_ok=True)
    REVIEW_LOG.write_text(json.dumps(entries, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return entry


def last_review_action(claim_id, entries=None):
    entries = read_review_log() if entries is None else entries
    return next((entry for entry in reversed(entries) if entry["claim_id"] == claim_id), None)
