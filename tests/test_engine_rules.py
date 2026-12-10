"""Signaux S3 et S7, validateur de citations niveau 3, confiance calculée et états d'erreur."""
import copy
import unittest
from unittest import mock

from vericlaim import core
from vericlaim.citations import CLAUSE_DECISIONS, citation_report
from vericlaim.core import (
    ERROR_STATES, arbitrate, assess, cases, decision_confidence, estimate_date, evidence,
    index_contract, policy_index, process, validate_citations,
)


def statuses(result):
    return [error["status"] for error in result["evidence_store"]["errors"]]


def base_entries(estimate_zone_keys, image_zone_keys, quote_date="2026-11-18"):
    return [
        evidence("form-incident", "form", "f", "Lateral impact.", date="2026-11-20",
                 incident_type="collision", amount_eur=1850.0, declared_at=None),
        evidence("policy-coverage", "contract", "p", "Police.", coverage=["collision_damage"],
                 start="2026-01-01", end="2026-12-31", deductible_eur=300.0),
        evidence("image-1", "image", "i", "Dommage.", 0.9, severity="moderate",
                 zone_keys=image_zone_keys, zone=None),
        evidence("pdf-estimate-2", "pdf", "d", "Devis TTC : 1850 EUR.", 0.99, amount_eur=1850.0,
                 zone_keys=estimate_zone_keys, estimate_date=quote_date),
    ]


class EngineRulesTests(unittest.TestCase):
    def setUp(self):
        self.claims = {claim["claim_id"]: claim for claim in cases()}
        self.policies = policy_index()
        self.contract = index_contract()

    def run_case(self, claim_id, **changes):
        claim = copy.deepcopy(self.claims[claim_id])
        claim.update(changes)
        return process(claim, self.policies, self.contract)

    # --- Extraction -----------------------------------------------------------------
    def test_estimate_date_formats(self):
        self.assertEqual(estimate_date("Date du devis: 2026-11-18"), "2026-11-18")
        self.assertEqual(estimate_date("Date du devis : 18/11/2026"), "2026-11-18")
        self.assertIsNone(estimate_date("Date du devis: 2026-02-30"))
        self.assertIsNone(estimate_date("Montant total TTC: 1850 EUR"))

    def test_extraction_reads_date_and_zones(self):
        store = self.run_case("CLM-SYN-001")["evidence_store"]
        quote = next(e for e in store["evidences"] if e["source_type"] == "pdf")
        image = next(e for e in store["evidences"] if e["source_type"] == "image")
        self.assertEqual(quote["attributes"]["estimate_date"], "2026-11-18")
        self.assertEqual(quote["attributes"]["zone_keys"], ["front_left_fender", "front_left_door"])
        self.assertEqual(image["attributes"]["zone"], "front_left_door")
        self.assertIn("front_left_door", image["attributes"]["zone_keys"])

    def test_svg_zone_comes_from_text(self):
        store = self.run_case("CLM-SYN-002")["evidence_store"]
        image = next(e for e in store["evidences"] if e["source_type"] == "image")
        self.assertEqual(image["attributes"]["zone"], "front_bumper")

    # --- S7 -------------------------------------------------------------------------
    def test_s7_fires_on_syn_003(self):
        result = self.run_case("CLM-SYN-003")
        fraud = result["evidence_store"]["fraud"]
        self.assertTrue(any(signal.startswith("S7") for signal in fraud["signals"]))
        self.assertEqual(result["evidence_store"]["consistency"]["status"], "inconsistent")
        self.assertEqual(result["decision"]["route"], "fraud_review")

    def test_s7_absent_when_estimate_after_incident(self):
        fraud = self.run_case("CLM-SYN-001")["evidence_store"]["fraud"]
        self.assertFalse(any(signal.startswith("S7") for signal in fraud["signals"]))

    def test_s7_only_for_collisions(self):
        result = self.run_case("CLM-SYN-004")
        self.assertEqual(result["evidence_store"]["fraud"]["signals"], [])
        self.assertEqual(result["decision"]["fraud_risk"], "low")

    def test_s7_alone_triggers_verification(self):
        claim = copy.deepcopy(self.claims["CLM-SYN-001"])
        claim["incident"]["date"] = "2026-11-20"
        decision = process(claim, self.policies, self.contract)["decision"]
        self.assertEqual((decision["decision"], decision["route"]), ("undetermined", "fraud_review"))
        self.assertIn("C-04", decision["citations"])

    # --- S3 -------------------------------------------------------------------------
    def test_s3_zone_mismatch_is_not_material(self):
        fraud, consistency = assess(base_entries(["rear_bumper"], ["front_left_door"], "2026-11-25"), [])
        self.assertTrue(any(signal.startswith("S3") for signal in fraud["signals"]))
        self.assertEqual(fraud["score"], 0.15)
        self.assertEqual(consistency["status"], "consistent")
        self.assertIn("ev-image-1", fraud["evidence_ids"])

    def test_s3_absent_when_zones_adjacent(self):
        fraud, _ = assess(base_entries(["front_left_fender"], ["front_left_door"], "2026-11-25"), [])
        self.assertFalse(any(signal.startswith("S3") for signal in fraud["signals"]))

    # --- Citations niveau 3 -----------------------------------------------------------
    def test_clause_table(self):
        self.assertEqual(CLAUSE_DECISIONS["C-04"], {"fraud_review"})
        self.assertEqual(CLAUSE_DECISIONS["C-01"], {"covered", "not_covered", "fraud_review"})

    def test_reference_cases_reach_level_3(self):
        for claim_id in self.claims:
            with self.subTest(claim=claim_id):
                result = self.run_case(claim_id)
                report = citation_report(result["decision"], result["evidence_store"])
                self.assertTrue(report["valid"], report["problems"])
                self.assertTrue(all(item["level"] == 3 for item in report["citations"]))

    def test_covered_with_c04_rejected(self):
        result = self.run_case("CLM-SYN-001")
        result["decision"]["citations"].append("C-04")
        result["evidence_store"]["evidences"].append(evidence(
            "contract-c-04", "contract", "c", self.contract["C-04"], clause_id="C-04"))
        report = citation_report(result["decision"], result["evidence_store"])
        self.assertFalse(report["valid"])
        self.assertEqual(next(i for i in report["citations"] if i["citation"] == "C-04")["level"], 2)

    def test_covered_without_estimate_rejected(self):
        result = self.run_case("CLM-SYN-001")
        result["decision"]["citations"].remove("ev-pdf-estimate-2")
        self.assertFalse(validate_citations(result["decision"], result["evidence_store"]))

    def test_covered_without_policy_rejected(self):
        result = self.run_case("CLM-SYN-001")
        result["decision"]["citations"].remove("ev-policy-coverage")
        self.assertFalse(validate_citations(result["decision"], result["evidence_store"]))

    def test_not_covered_with_c05_rejected(self):
        result = self.run_case("CLM-SYN-004")
        result["decision"]["citations"].append("C-05")
        result["evidence_store"]["evidences"].append(evidence(
            "contract-c-05", "contract", "c", self.contract["C-05"], clause_id="C-05"))
        self.assertFalse(validate_citations(result["decision"], result["evidence_store"]))

    def test_not_covered_without_form_rejected(self):
        result = self.run_case("CLM-SYN-004")
        result["decision"]["citations"].remove("ev-form-incident")
        self.assertFalse(validate_citations(result["decision"], result["evidence_store"]))

    def test_unknown_clause_rejected(self):
        result = self.run_case("CLM-SYN-001")
        result["decision"]["citations"].append("C-09")
        report = citation_report(result["decision"], result["evidence_store"])
        self.assertFalse(report["valid"])
        self.assertEqual(report["citations"][-1]["level"], 0)

    # --- Confiance ----------------------------------------------------------------------
    def test_confidence_formula(self):
        decision = self.run_case("CLM-SYN-001")["decision"]
        self.assertEqual(decision["route"], "automatic")
        self.assertAlmostEqual(decision["confidence"], round(((1 + 1 + .99 + .9) / 4 + .9) / 2, 3))
        entries = {"ev-a": {"confidence": .8, "attributes": {}}}
        self.assertEqual(decision_confidence([], entries, 0), 0.5)
        self.assertEqual(decision_confidence(["ev-a"], entries, 0.4), round(.8 * .8, 3))

    def test_low_confidence_routes_to_human_review(self):
        store = copy.deepcopy(self.run_case("CLM-SYN-001")["evidence_store"])
        store["evidences"][0]["confidence"] = 0.3
        decision = arbitrate(store)
        self.assertLess(decision["confidence"], core.CONFIDENCE_THRESHOLD)
        self.assertEqual((decision["decision"], decision["route"]), ("undetermined", "human_review"))
        self.assertTrue(validate_citations(decision, store))

    # --- États d'erreur, règle appliquée, latence -------------------------------------
    def test_only_official_error_states(self):
        perturbations = [
            dict(policy_id="unknown"),
            dict(attachments=["../sample-claim/missing.svg"]),
            dict(attachments=["../sample-claim/claim.json"]),
            dict(attachments=["../../README.md"]),
        ]
        for changes in perturbations:
            with self.subTest(changes=changes):
                result = self.run_case("CLM-SYN-001", **changes)
                self.assertTrue(set(statuses(result)) <= set(ERROR_STATES), statuses(result))
                self.assertIn("needs_human_review", statuses(result))

    def test_schema_error_becomes_extraction_failed(self):
        broken = [evidence("image-1", "image", "x", "Image.", 2.0, severity="moderate")]
        with mock.patch.object(core, "extract_attachment", return_value=broken):
            result = self.run_case("CLM-SYN-001")
        failures = [e for e in result["evidence_store"]["errors"] if e["status"] == "extraction_failed"]
        self.assertTrue(failures)
        self.assertIn("schéma", failures[0]["message"])
        self.assertTrue(set(statuses(result)) <= set(ERROR_STATES))
        self.assertEqual(result["decision"]["route"], "human_review")

    def test_needs_human_review_only_when_not_automatic(self):
        self.assertNotIn("needs_human_review", statuses(self.run_case("CLM-SYN-001")))
        self.assertNotIn("needs_human_review", statuses(self.run_case("CLM-SYN-004")))
        self.assertIn("needs_human_review", statuses(self.run_case("CLM-SYN-002")))
        self.assertIn("needs_human_review", statuses(self.run_case("CLM-SYN-003")))

    def test_rule_fired_and_latency(self):
        for claim_id in self.claims:
            with self.subTest(claim=claim_id):
                decision = self.run_case(claim_id)["decision"]
                self.assertTrue(decision["rule_fired"])
                self.assertEqual(set(decision["latency_ms"]),
                                 {"validation", "extraction", "risk", "clauses", "decision", "citations", "letter"})
                self.assertTrue(all(value >= 0 for value in decision["latency_ms"].values()))


if __name__ == "__main__":
    unittest.main()
