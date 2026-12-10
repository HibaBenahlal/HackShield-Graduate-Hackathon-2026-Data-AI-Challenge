"""Contrôle sémantique ciblé sur les cinq clauses du contrat de démonstration."""
import re


CLAUSE_SUPPORT = {
    "C-01": r"collision damage is covered when the incident occurs between the policy effective dates",
    "C-02": r"mechanical failure without an insured collision is excluded from collision_damage coverage",
    "C-03": r"missing evidence does not prove fraud.{0,4} it requires human review",
    "C-04": r"material contradictions between the declared date, the damage description, the repair estimate and available history require a fraud review",
    "C-05": r"the deductible stated in the policy is subtracted from the eligible repair amount",
}


def supports_clause(identifier, text):
    normalized = " ".join(text.lower().replace("`", "").split())
    return bool(re.search(CLAUSE_SUPPORT[identifier], normalized)) if identifier in CLAUSE_SUPPORT else False
