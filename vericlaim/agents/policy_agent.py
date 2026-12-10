"""Policy agent: coverage, policy period and incident coverage (source_type=contract)."""

from __future__ import annotations

import re

from vericlaim.agents.base import fmt_amount, parse_iso_date, unique_id
from vericlaim.schemas import AgentError, Claim, ErrorState, Evidence, EvidenceStore, Policy, SourceType

AGENT = "policy_agent"

# Incident type -> coverage that must be in the policy. None: no coverage applies.
INCIDENT_COVERAGE: dict[str, str | None] = {
    "collision": "collision_damage",
    "theft": "theft",
    "glass": "glass",
    "glass_breakage": "glass",
    "mechanical_failure": None,
}

# Used only when the form gives no incident type (sample-claim).
INCIDENT_TYPE_KEYWORDS: dict[str, list[str]] = {
    "collision": ["choc", "collision", "impact", "accrochage", "heurt", "percuté", "crash", "accident"],
    "theft": ["vol", "volé", "volée", "theft", "stolen"],
    "glass": ["pare-brise", "vitre", "bris de glace", "windshield", "windscreen", "glass"],
    "mechanical_failure": ["panne", "moteur", "breakdown", "engine failure", "mechanical"],
}


def infer_incident_type(description: str) -> str | None:
    for incident_type, words in INCIDENT_TYPE_KEYWORDS.items():
        if any(re.search(rf"(?<!\w){re.escape(w)}", description, re.IGNORECASE) for w in words):
            return incident_type
    return None


def run(claim: Claim, policy: Policy | None, store: EvidenceStore) -> list[AgentError]:
    if policy is None:
        return [AgentError(agent=AGENT, state=ErrorState.INVALID_INPUT, message="Aucune police : analyse contractuelle impossible")]

    errors: list[AgentError] = []
    contract = SourceType.CONTRACT
    ref = policy.policy_id
    inline = policy.product == "inline"

    # Coverage
    coverage_txt = ", ".join(policy.coverage) if policy.coverage else "aucune garantie"
    store.add(
        Evidence(
            evidence_id=unique_id(store, "ev-policy-coverage"),
            source_type=contract,
            source_ref=f"{ref}#coverage",
            claim=f"La police {ref} couvre {coverage_txt} ; franchise {fmt_amount(policy.deductible_eur)} EUR.",
            confidence=0.9 if inline else 1.0,
            attributes={
                "policy_id": ref,
                "product": policy.product,
                "coverage": list(policy.coverage),
                "deductible_eur": policy.deductible_eur,
            },
        )
    )

    # Period
    incident = parse_iso_date(claim.incident.date)
    start, end = parse_iso_date(policy.effective_from), parse_iso_date(policy.effective_to)
    in_period: bool | None = None
    age_days: int | None = None
    if incident and start and end:
        in_period = start <= incident <= end
        age_days = (incident - start).days
        claim_txt = (
            f"L'incident du {incident.isoformat()} est {'dans' if in_period else 'HORS de'} la période de la police "
            f"({start.isoformat()} → {end.isoformat()}) ; ancienneté de la police : {age_days} jour(s)."
        )
        confidence = 1.0
    else:
        if incident and start:
            age_days = (incident - start).days
        claim_txt = f"Période de validité de la police {ref} inconnue : couverture temporelle non vérifiable."
        confidence = 0.5
    store.add(
        Evidence(
            evidence_id=unique_id(store, "ev-policy-period"),
            source_type=contract,
            source_ref=f"{ref}#effective-dates",
            claim=claim_txt,
            confidence=confidence,
            attributes={
                "effective_from": policy.effective_from,
                "effective_to": policy.effective_to,
                "incident_in_period": in_period,
                "policy_age_days_at_incident": age_days,
            },
        )
    )

    # Incident covered?
    declared_type = (claim.incident.type or "unknown").lower()
    incident_type, inferred = declared_type, False
    if declared_type == "unknown":
        guess = infer_incident_type(claim.incident.description or "")
        if guess:
            incident_type, inferred = guess, True

    attributes: dict = {"incident_type": incident_type}
    if incident_type in INCIDENT_COVERAGE:
        required = INCIDENT_COVERAGE[incident_type]
        covered = required is not None and required in policy.coverage
        if required is None:
            claim_txt = f"Aucune garantie de la police {ref} ne couvre un sinistre de type {incident_type}."
        else:
            claim_txt = f"Le sinistre de type {incident_type} requiert la garantie {required}, {'présente' if covered else 'absente'} dans la police {ref}."
        confidence = 0.7 if inferred else 0.95 if inline else 1.0
    else:
        required, covered = None, False
        claim_txt = f"Type de sinistre {incident_type!r} non reconnu : couverture à vérifier par un humain."
        confidence = 0.3
        errors.append(
            AgentError(
                agent=AGENT,
                state=ErrorState.NEEDS_HUMAN_REVIEW,
                message=f"Type de sinistre {incident_type!r} non mappé à une garantie",
                details={"incident_type": incident_type},
            )
        )
    if inferred:
        attributes["incident_type_inferred_from_description"] = True
        claim_txt = claim_txt.rstrip(".") + " (type déduit de la description)."
    attributes.update({"required_coverage": required, "covered": covered})
    store.add(
        Evidence(
            evidence_id=unique_id(store, "ev-policy-incident-covered"),
            source_type=contract,
            source_ref=f"{ref}#coverage",
            claim=claim_txt,
            confidence=confidence,
            attributes=attributes,
        )
    )
    return errors
