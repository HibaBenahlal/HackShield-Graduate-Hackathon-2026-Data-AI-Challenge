"""Loaders for the repository data files (claims, policies, contract, labels)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import jsonschema

from vericlaim.config import EVIDENCE_STORE_SCHEMA_PATH
from vericlaim.schemas import Attachment, Claim, ContractClause, Incident, Policy

_EXT_TO_TYPE = {
    ".svg": "image",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".pdf": "document",
    ".txt": "document",
    ".wav": "audio",
    ".mp3": "audio",
}

_CLAUSE_RE = re.compile(r"^##\s+Clause\s+(C-\d{2})\s+-\s+(.+?)\s*$", re.MULTILINE)


def _read_json(path: str | Path) -> Any:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _attachment_type(path: str) -> str:
    return _EXT_TO_TYPE.get(Path(path).suffix.lower(), "unknown")


def _build_attachment(item: str | dict, base_dir: Path) -> Attachment:
    """Accept a bare path string or a {"type", "path"} object."""
    rel = item if isinstance(item, str) else item.get("path", "")
    declared = None if isinstance(item, str) else item.get("type")
    resolved = (base_dir / rel).resolve()
    return Attachment(
        type=_attachment_type(rel),
        path=str(resolved),
        exists=resolved.is_file(),
        declared_type=declared,
    )


def _normalize_claim(raw: dict, base_dir: Path, source_file: str | None = None) -> Claim:
    """Map either claim format (synthetic list or sample-claim) to Claim."""
    inc = raw.get("incident", {})
    policy = raw.get("policy") or {}
    amount = raw.get("estimated_amount_eur", inc.get("estimated_amount_eur"))
    return Claim(
        claim_id=raw["claim_id"],
        policy_id=raw.get("policy_id") or policy.get("policy_id"),
        domain=raw.get("domain", "auto"),
        declared_at=raw.get("declared_at"),
        incident=Incident(
            date=inc["date"],
            type=inc.get("type", "unknown"),
            description=inc.get("description", ""),
            location=inc.get("location"),
        ),
        estimated_amount_eur=amount,
        attachments=[_build_attachment(a, base_dir) for a in raw.get("attachments", [])],
        reported_by=raw.get("reported_by"),
        source_file=source_file,
        raw=raw,
    )


def load_claims(path: str | Path) -> list[Claim]:
    """Load claims; attachment paths are resolved relative to the JSON file."""
    path = Path(path).resolve()
    data = _read_json(path)
    items = data if isinstance(data, list) else [data]
    return [_normalize_claim(item, path.parent, path.name) for item in items]


def load_policies(path: str | Path) -> dict[str, Policy]:
    return {p["policy_id"]: Policy(**p) for p in _read_json(path)}


def load_contract(path: str | Path) -> list[ContractClause]:
    """Split the contract markdown on '## Clause C-0X - Title' headings."""
    text = Path(path).read_text(encoding="utf-8")
    matches = list(_CLAUSE_RE.finditer(text))
    clauses = []
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        body = text[m.end():end].strip()
        clauses.append(ContractClause(clause_id=m.group(1), title=m.group(2), text=body))
    return clauses


def load_expected_results(path: str | Path) -> dict[str, dict]:
    return {r["claim_id"]: r for r in _read_json(path)}


def validate_against_contract_schema(
    evidence_store_dict: dict, schema_path: str | Path = EVIDENCE_STORE_SCHEMA_PATH
) -> list[str]:
    """Validate a dict against the EvidenceStore JSON schema; return error messages."""
    schema = _read_json(schema_path)
    validator = jsonschema.Draft202012Validator(schema)
    return [
        f"{'/'.join(map(str, e.absolute_path)) or '<root>'}: {e.message}"
        for e in validator.iter_errors(evidence_store_dict)
    ]
