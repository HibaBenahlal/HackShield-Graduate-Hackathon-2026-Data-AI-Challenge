"""Contrôle des citations en trois niveaux sur les cinq clauses du contrat de démonstration.

Niveau 1 : la référence existe dans le registre de preuves.
Niveau 2 : le contenu est cohérent (sens de la clause vérifié, identifiant unique).
Niveau 3 : la citation est compatible avec l'issue de la décision.
"""
import re


CLAUSE_SUPPORT = {
    "C-01": r"collision damage is covered when the incident occurs between the policy effective dates",
    "C-02": r"mechanical failure without an insured collision is excluded from collision_damage coverage",
    "C-03": r"missing evidence does not prove fraud.{0,4} it requires human review",
    "C-04": r"material contradictions between the declared date, the damage description, the repair estimate and available history require a fraud review",
    "C-05": r"the deductible stated in the policy is subtracted from the eligible repair amount",
}

# Issues que chaque clause peut justifier. La clé d'issue est la route si elle vaut
# human_review ou fraud_review, sinon la décision.
CLAUSE_DECISIONS = {
    "C-01": {"covered", "not_covered", "fraud_review"},
    "C-02": {"not_covered"},
    "C-03": {"human_review"},
    "C-04": {"fraud_review"},
    "C-05": {"covered"},
}

ESTIMATE = "estimate"  # n'importe quelle preuve de devis (source_type pdf)
REQUIRED_BY_OUTCOME = {
    "covered": ("ev-policy-coverage", ESTIMATE),
    "not_covered": ("ev-form-incident", "ev-policy-coverage"),
}
REQUIREMENT_LABELS = {
    "ev-policy-coverage": "la police (garanties et franchise)",
    "ev-form-incident": "la déclaration de sinistre",
    ESTIMATE: "un devis de réparation",
}


def supports_clause(identifier, text):
    normalized = " ".join(text.lower().replace("`", "").split())
    return bool(re.search(CLAUSE_SUPPORT[identifier], normalized)) if identifier in CLAUSE_SUPPORT else False


def outcome_key(decision):
    route = decision.get("route")
    return route if route in ("human_review", "fraud_review") else decision.get("decision")


def citation_report(decision, store):
    """Rapport détaillé : niveau atteint et raison pour chaque citation, plus les exigences de l'issue."""
    evidences = store.get("evidences", [])
    ids = [entry["evidence_id"] for entry in evidences]
    duplicates = sorted({identifier for identifier in ids if ids.count(identifier) > 1})
    by_id = {entry["evidence_id"]: entry for entry in evidences}
    clauses = {entry["attributes"]["clause_id"]: entry for entry in evidences
               if "clause_id" in entry.get("attributes", {})}
    citations = list(decision.get("citations", []))
    key = outcome_key(decision)
    problems = []
    if duplicates:
        problems.append(f"Identifiants de preuve en double : {', '.join(duplicates)}.")
    if not citations and decision.get("route") == "automatic":
        problems.append("Décision automatique sans aucune citation.")

    requirements = []
    for need in REQUIRED_BY_OUTCOME.get(key, ()):
        found = (any(by_id.get(c, {}).get("source_type") == "pdf" for c in citations) if need == ESTIMATE
                 else need in citations and need in by_id)
        requirements.append({"requirement": need, "label": REQUIREMENT_LABELS[need], "met": found})
        if not found:
            problems.append(f"L'issue « {key} » doit citer {REQUIREMENT_LABELS[need]}.")
    requirements_met = all(item["met"] for item in requirements)

    items = []
    for citation in citations:
        if citation in clauses:
            entry = clauses[citation]
            if not supports_clause(citation, entry["claim"]):
                level, reason = 1, "La clause existe mais son texte ne correspond pas au sens attendu."
            elif key not in CLAUSE_DECISIONS.get(citation, set()):
                level, reason = 2, f"La clause {citation} ne peut pas justifier l'issue « {key} »."
            else:
                level, reason = 3, f"Clause présente, sens vérifié et compatible avec l'issue « {key} »."
            items.append(dict(citation=citation, kind="clause", evidence_id=entry["evidence_id"],
                              level=level, valid=level == 3, reason=reason))
        elif citation in by_id:
            if citation in duplicates:
                level, reason = 1, "Identifiant présent plusieurs fois dans le registre."
            elif not requirements_met:
                level, reason = 2, "Preuve présente, mais les preuves exigées par l'issue sont incomplètes."
            else:
                level, reason = 3, "Preuve présente, unique et cohérente avec les exigences de l'issue."
            items.append(dict(citation=citation, kind="evidence", evidence_id=citation,
                              level=level, valid=level == 3, reason=reason))
        else:
            items.append(dict(citation=citation, kind="unknown", evidence_id=None, level=0, valid=False,
                              reason="Référence absente du registre de preuves et du contrat indexé."))
    problems.extend(f"{item['citation']} : {item['reason']}" for item in items if not item["valid"])
    return {"valid": not problems, "outcome": key, "citations": items,
            "requirements": requirements, "problems": problems}


def validate_citations(decision, store):
    return citation_report(decision, store)["valid"]
