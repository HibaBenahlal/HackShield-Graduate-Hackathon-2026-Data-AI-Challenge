"""Claim validation: policy lookup, required fields, attachments, required documents.

Never raises: every anomaly becomes an AgentError, a warning or a missing document.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from vericlaim.agents.base import parse_iso_date
from vericlaim.schemas import AgentError, Attachment, Claim, ErrorState, Policy

AGENT = "validation"

SUPPORTED_EXTENSIONS = {".svg", ".png", ".jpg", ".jpeg", ".pdf", ".txt", ".wav", ".mp3"}

# Free-text coverage labels (inline policies) -> canonical coverage codes.
COVERAGE_ALIASES: dict[str, str] = {
    "dommages collision": "collision_damage",
    "dommage collision": "collision_damage",
    "collision": "collision_damage",
    "collision damage": "collision_damage",
    "collision_damage": "collision_damage",
    "vol": "theft",
    "theft": "theft",
    "bris de glace": "glass",
    "bris de glaces": "glass",
    "glass": "glass",
    "responsabilite civile": "third_party_liability",
    "responsabilité civile": "third_party_liability",
    "third_party_liability": "third_party_liability",
}

# Incident types for which a repair estimate and a damage photo are expected.
TYPES_REQUIRING_DAMAGE_EVIDENCE = {"collision", "unknown"}

ESTIMATE_KEYWORDS = re.compile(r"devis|estimate|repair", re.IGNORECASE)


class ValidationResult(BaseModel):
    is_valid: bool
    policy: Policy | None = None
    errors: list[AgentError] = Field(default_factory=list)
    missing_documents: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


def _err(state: ErrorState, message: str, **details: Any) -> AgentError:
    return AgentError(agent=AGENT, state=state, message=message, details=details)


def normalize_coverage(value: Any) -> list[str]:
    """'dommages collision' -> ['collision_damage']; lists and ',' / ';' separated strings accepted."""
    if value is None:
        return []
    items = value if isinstance(value, list) else re.split(r"[,;]", str(value))
    result = []
    for item in items:
        key = str(item).strip().lower()
        if key:
            code = COVERAGE_ALIASES.get(key, key.replace(" ", "_"))
            if code not in result:
                result.append(code)
    return result


def build_inline_policy(claim: Claim) -> Policy | None:
    """Build a Policy from the claim's own 'policy' block (sample-claim format)."""
    block = claim.raw.get("policy")
    if not isinstance(block, dict):
        return None
    try:
        deductible = float(block.get("deductible_eur") or 0)
    except (TypeError, ValueError):
        deductible = 0.0
    return Policy(
        policy_id=block.get("policy_id") or claim.policy_id or "POL-INLINE",
        product="inline",
        effective_from=block.get("effective_from"),
        effective_to=block.get("effective_to"),
        coverage=normalize_coverage(block.get("coverage")),
        deductible_eur=deductible,
    )


def _is_repair_estimate(att: Attachment) -> bool:
    if ESTIMATE_KEYWORDS.search(Path(att.path).name):
        return True
    try:
        from vericlaim.agents.document_agent import read_document_text

        return bool(ESTIMATE_KEYWORDS.search(read_document_text(att.path)[:5000]))
    except Exception:
        return False


def _validate(claim: Claim, policies: dict[str, Policy]) -> ValidationResult:
    errors: list[AgentError] = []
    warnings: list[str] = []
    missing: list[str] = []
    blocking = False

    # a) Policy
    policy = policies.get(claim.policy_id) if claim.policy_id else None
    if policy is None:
        policy = build_inline_policy(claim)
        if policy is not None:
            warnings.append(f"Police {policy.policy_id} absente du référentiel : police inline construite depuis le dossier (dates inconnues).")
    if policy is None:
        blocking = True
        errors.append(_err(ErrorState.INVALID_INPUT, f"Police introuvable : {claim.policy_id!r}", policy_id=claim.policy_id))

    # b) Fields
    if parse_iso_date(claim.incident.date) is None:
        blocking = True
        errors.append(_err(ErrorState.INVALID_INPUT, f"Date d'incident invalide (ISO attendu) : {claim.incident.date!r}", field="incident.date"))
    if not (claim.incident.description or "").strip():
        blocking = True
        errors.append(_err(ErrorState.INVALID_INPUT, "Description de l'incident vide", field="incident.description"))
    if claim.estimated_amount_eur is not None and claim.estimated_amount_eur <= 0:
        blocking = True
        errors.append(
            _err(ErrorState.INVALID_INPUT, f"Montant estimé non positif : {claim.estimated_amount_eur}", field="estimated_amount_eur")
        )

    # c) Attachments
    valid_atts: list[Attachment] = []
    unsupported = 0
    for att in claim.attachments:
        name = Path(att.path).name
        if not att.exists:
            warnings.append(f"Pièce jointe absente, ignorée : {name}")
            continue
        if Path(att.path).suffix.lower() not in SUPPORTED_EXTENSIONS or att.type == "unknown":
            unsupported += 1
            errors.append(_err(ErrorState.INVALID_INPUT, f"Extension non supportée : {name}", path=att.path))
            continue
        if Path(att.path).stat().st_size == 0:
            errors.append(_err(ErrorState.LOW_QUALITY, f"Pièce jointe vide (0 octet) : {name}", path=att.path))
            continue
        valid_atts.append(att)
    if unsupported and not valid_atts:
        blocking = True  # only unsupported files: nothing usable

    # d) Required documents
    has_image = any(a.type == "image" for a in valid_atts)
    has_estimate = any(a.type in ("document", "pdf") and _is_repair_estimate(a) for a in valid_atts)
    incident_type = (claim.incident.type or "unknown").lower()
    if incident_type in TYPES_REQUIRING_DAMAGE_EVIDENCE:
        if not has_estimate:
            missing.append("repair_estimate")
        if not has_image:
            missing.append("damage_photo")
    if missing:
        errors.append(
            _err(
                ErrorState.NEEDS_HUMAN_REVIEW,
                f"Pièces requises manquantes : {', '.join(missing)} (clause C-03 : revue humaine, pas une preuve de fraude)",
                missing_documents=list(missing),
            )
        )

    return ValidationResult(is_valid=not blocking, policy=policy, errors=errors, missing_documents=missing, warnings=warnings)


def validate_claim(claim: Claim, policies: dict[str, Policy]) -> ValidationResult:
    try:
        return _validate(claim, policies)
    except Exception as exc:  # never raise
        return ValidationResult(
            is_valid=False,
            errors=[_err(ErrorState.INVALID_INPUT, f"Erreur inattendue pendant la validation : {type(exc).__name__}: {exc}")],
        )
