"""Form agent: turns the declared claim fields into evidences (source_type=form)."""

from __future__ import annotations

import re

from vericlaim.agents.base import fmt_amount, parse_iso_date, unique_id
from vericlaim.schemas import AgentError, Claim, ErrorState, Evidence, EvidenceStore, SourceType

AGENT = "form_agent"

# Checked in order: "major" wins if both appear.
SEVERITY_KEYWORDS: dict[str, list[str]] = {
    "major": ["major", "majeur", "majeurs", "majeure", "majeures", "important", "importants", "importante",
              "importantes", "total", "totale", "severe", "sévère", "sévères", "heavy", "lourd", "lourds"],
    "minor": ["minor", "mineur", "mineure", "léger", "légère", "leger", "legere", "low speed",
              "faible vitesse", "basse vitesse", "slight", "superficiel", "superficial"],
}

# Canonical indicator -> FR/EN phrases. These are hints, not proof of fraud.
RISK_INDICATORS: dict[str, list[str]] = {
    "overnight": ["overnight", "night", "nuit", "nocturne"],
    "alleged": ["alleged", "allegedly", "allégué", "alléguée", "allégués", "allegue", "alleguee", "prétendu", "prétendue", "supposé", "supposée"],
    "no_witness": ["no witness", "no witnesses", "without witness", "without witnesses", "sans témoin", "sans témoins", "sans temoin", "sans temoins", "aucun témoin", "aucun temoin"],
}


def _contains(text: str, phrase: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", text, re.IGNORECASE) is not None


def declared_severity(description: str) -> str:
    for level, words in SEVERITY_KEYWORDS.items():
        if any(_contains(description, w) for w in words):
            return level
    return "unknown"


def risk_indicators(description: str) -> list[str]:
    return [name for name, words in RISK_INDICATORS.items() if any(_contains(description, w) for w in words)]


def run(claim: Claim, store: EvidenceStore) -> list[AgentError]:
    errors: list[AgentError] = []
    src = claim.source_file or "claim.json"
    form = SourceType.FORM
    inc = claim.incident

    incident_date = parse_iso_date(inc.date)
    if incident_date is not None:
        store.add(
            Evidence(
                evidence_id=unique_id(store, "ev-form-incident-date"),
                source_type=form,
                source_ref=f"{src}#/incident/date",
                claim=f"La date du sinistre déclarée est le {incident_date.isoformat()}.",
                confidence=1.0,
                attributes={"incident_date": incident_date.isoformat()},
            )
        )
    else:
        errors.append(
            AgentError(agent=AGENT, state=ErrorState.INVALID_INPUT, message=f"Date d'incident illisible : {inc.date!r}", details={"field": "incident.date"})
        )

    incident_type = inc.type or "unknown"
    store.add(
        Evidence(
            evidence_id=unique_id(store, "ev-form-incident-type"),
            source_type=form,
            source_ref=f"{src}#/incident/type",
            claim=(
                f"Le type de sinistre déclaré est {incident_type}."
                if incident_type != "unknown"
                else "Le formulaire ne précise pas le type de sinistre."
            ),
            confidence=1.0 if incident_type != "unknown" else 0.5,
            attributes={"incident_type": incident_type},
        )
    )

    if claim.estimated_amount_eur is not None:
        pointer = "/estimated_amount_eur" if "estimated_amount_eur" in claim.raw else "/incident/estimated_amount_eur"
        store.add(
            Evidence(
                evidence_id=unique_id(store, "ev-form-amount"),
                source_type=form,
                source_ref=f"{src}#{pointer}",
                claim=f"Le montant estimé déclaré par l'assuré est de {fmt_amount(claim.estimated_amount_eur)} EUR.",
                confidence=1.0,
                attributes={"amount_eur": float(claim.estimated_amount_eur)},
            )
        )

    description = (inc.description or "").strip()
    if description:
        severity = declared_severity(description)
        store.add(
            Evidence(
                evidence_id=unique_id(store, "ev-form-description"),
                source_type=form,
                source_ref=f"{src}#/incident/description",
                claim=f"Description déclarée : « {description} » (gravité déclarée : {severity}).",
                confidence=1.0,
                attributes={"description": description, "declared_severity": severity},
            )
        )
        indicators = risk_indicators(description)
        if indicators:
            store.add(
                Evidence(
                    evidence_id=unique_id(store, "ev-form-risk-indicators"),
                    source_type=form,
                    source_ref=f"{src}#/incident/description",
                    claim=f"La description contient des indices à vérifier (pas une preuve) : {', '.join(indicators)}.",
                    confidence=0.7,
                    attributes={"indicators": indicators},
                )
            )

    if claim.declared_at:
        declared = parse_iso_date(claim.declared_at)
        if declared is None:
            errors.append(
                AgentError(agent=AGENT, state=ErrorState.INVALID_INPUT, message=f"Date de déclaration illisible : {claim.declared_at!r}", details={"field": "declared_at"})
            )
        else:
            delay = (declared - incident_date).days if incident_date else None
            delay_txt = f", soit {delay} jour(s) après l'incident" if delay is not None else ""
            store.add(
                Evidence(
                    evidence_id=unique_id(store, "ev-form-declared-at"),
                    source_type=form,
                    source_ref=f"{src}#/declared_at",
                    claim=f"Le sinistre a été déclaré le {declared.isoformat()}{delay_txt}.",
                    confidence=1.0,
                    attributes={"declared_at": claim.declared_at, "reporting_delay_days": delay},
                )
            )
    return errors
