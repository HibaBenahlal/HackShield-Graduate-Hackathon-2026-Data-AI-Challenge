"""Évaluation de scénarios synthétiques distincts des quatre cas du starter."""
from pathlib import Path

from run import write_json
from vericlaim.core import index_contract, policy_index, process, validate_citations

QUOTE = "../sample-claim/repair-estimate.txt"
YEAR_END_QUOTE = "../sample-claim/repair-estimate-year-end.txt"
SIDE = "../sample-claim/damage-left-side.svg"

# Oracles fixés avant l'exécution. Les pièces fictives sont réutilisées.
SCENARIOS = [
    ("date-debut", "2026-01-01", "collision", 1850, [QUOTE, SIDE], "covered", "automatic", 1550),
    ("date-fin", "2026-12-31", "collision", 1850, [YEAR_END_QUOTE, SIDE], "covered", "automatic", 1550),
    ("avant-periode", "2025-12-31", "collision", 1850, [QUOTE, SIDE], "not_covered", "automatic", 0),
    ("apres-periode", "2027-01-01", "collision", 1850, [QUOTE, SIDE], "not_covered", "automatic", 0),
    ("franchise-plafonnee", "2026-09-12", "collision", 200, [QUOTE, SIDE], "covered", "automatic", 0),
    ("devis-seul", "2026-09-12", "collision", 1850, [QUOTE], "undetermined", "human_review", None),
    ("devis-absent", "2026-09-12", "collision", 1850, [SIDE], "undetermined", "human_review", None),
    ("piece-introuvable", "2026-09-12", "collision", 1850, [QUOTE, "missing.svg"], "undetermined", "human_review", None),
    ("ecart-montant", "2026-09-12", "collision", 4100, [QUOTE, SIDE], "undetermined", "fraud_review", None),
    ("devis-avant-sinistre", "2026-11-25", "collision", 1850, [QUOTE, SIDE], "undetermined", "fraud_review", None),
    ("panne-sans-piece", "2026-09-12", "mechanical_failure", 950, [], "not_covered", "automatic", 0),
]


def main():
    policies, contract = policy_index(), index_contract()
    observations = []
    for name, date, kind, amount, attachments, expected_decision, expected_route, expected_amount in SCENARIOS:
        claim = {"claim_id": f"EVAL-{name}", "policy_id": "POL-SYN-AUTO-001",
                 "incident": {"type": kind, "date": date, "description": "Vehicle incident report."},
                 "estimated_amount_eur": amount, "attachments": attachments}
        result = process(claim, policies, contract)
        decision = result["decision"]
        actual = [decision["decision"], decision["route"], decision["eligible_amount_eur"]]
        expected = [expected_decision, expected_route, expected_amount]
        observations.append({"id": name, "expected": expected, "actual": actual,
                             "matches": actual == expected,
                             "valid_citations": validate_citations(decision, result["evidence_store"])})
    total = len(observations)
    passed = sum(row["matches"] and row["valid_citations"] for row in observations)
    output = Path("results/scenario-evaluation.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    write_json(output, {"passed": passed, "total": total, "scenarios": observations})
    print(f"{passed}/{total} scénarios conformes")
    raise SystemExit(0 if passed == total else 1)


if __name__ == "__main__":
    main()
