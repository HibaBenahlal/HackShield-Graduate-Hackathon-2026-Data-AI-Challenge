import copy
import unittest

from vericlaim.core import PACK, ROOT, arbitrate, cases, index_contract, load, policy_index, process, validate_citations


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.claims = cases()
        self.policies = policy_index()
        self.contract = index_contract()

    def run_case(self, claim):
        return process(claim, self.policies, self.contract)

    def test_reference_cases_and_schema(self):
        from jsonschema import validate
        schema = load(ROOT / "contracts/evidence-store.schema.json")
        for claim, expected in zip(self.claims, load(PACK / "expected-results.json"), strict=True):
            with self.subTest(claim=claim["claim_id"]):
                result = self.run_case(claim)
                decision = result["decision"]
                store = result["evidence_store"]
                validate(store, schema)
                self.assertEqual(decision["decision"], expected["coverage_decision"])
                self.assertEqual(decision["route"], expected["route"])
                self.assertEqual(decision["fraud_risk"], expected["fraud_risk"])
                self.assertLessEqual(set(expected["required_citations"]), set(decision["citations"]))
                self.assertTrue(validate_citations(decision, store))
                self.assertEqual(arbitrate(copy.deepcopy(store)), decision)

    def test_covered_amount(self):
        self.assertEqual(self.run_case(self.claims[0])["decision"]["eligible_amount_eur"], 1550)

    def test_covered_decision_requires_support(self):
        result = self.run_case(self.claims[0])
        store = result["evidence_store"]
        decision = result["decision"]
        self.assertTrue(any(entry["attributes"].get("clause_id") == "C-04"
                            for entry in store["evidences"]))
        self.assertTrue(validate_citations(decision, store))
        for variant in (
            dict(decision, citations=[item for item in decision["citations"]
                                      if not item.startswith("ev-pdf-estimate-")]),
            dict(decision, citations=decision["citations"] + ["C-04"]),
            dict(decision, eligible_amount_eur=1500),
        ):
            with self.subTest(variant=variant):
                self.assertFalse(validate_citations(variant, store))

    def test_estimate_before_incident_triggers_review(self):
        claim = copy.deepcopy(self.claims[0])
        claim["incident"]["date"] = "2026-11-25"
        decision = self.run_case(claim)["decision"]
        self.assertEqual(decision["route"], "fraud_review")
        self.assertIn("C-04", decision["citations"])
        signals = [signal for signal in decision["fraud_signals"] if signal.startswith("S7")]
        self.assertEqual(len(signals), 1)
        self.assertIn("2026-11-18", signals[0])
        self.assertIn("2026-11-25", signals[0])
        self.assertIn("repair-estimate.txt", signals[0])

    def test_image_extracts_a_different_zone(self):
        result = self.run_case(self.claims[1])
        image = next(entry for entry in result["evidence_store"]["evidences"]
                     if entry["source_type"] == "image")
        self.assertIn("front", image["attributes"]["zones"])

    def test_missing_estimate(self):
        claim = copy.deepcopy(self.claims[0])
        claim["attachments"].pop()
        self.assertEqual(self.run_case(claim)["decision"]["route"], "human_review")

    def test_outside_policy(self):
        claim = copy.deepcopy(self.claims[0])
        claim["incident"]["date"] = "2027-02-01"
        self.assertEqual(self.run_case(claim)["decision"]["decision"], "not_covered")

    def test_unknown_policy(self):
        claim = dict(self.claims[0], policy_id="unknown")
        result = self.run_case(claim)
        self.assertEqual(result["evidence_store"]["errors"][0]["status"], "invalid_input")
        self.assertEqual(result["decision"]["route"], "human_review")

    def test_unknown_citation(self):
        result = self.run_case(self.claims[0])
        result["decision"]["citations"].append("ev-invented")
        self.assertFalse(validate_citations(result["decision"], result["evidence_store"]))

    def test_duplicate_evidence_id_invalidates_citations(self):
        result = self.run_case(self.claims[0])
        store = result["evidence_store"]
        store["evidences"].append(copy.deepcopy(store["evidences"][0]))
        self.assertFalse(validate_citations(result["decision"], store))

    def test_invalid_dates_and_amounts_route_to_review(self):
        for field, value in (
            ("date", "2026-02-30"),
            ("estimated_amount_eur", -1),
            ("estimated_amount_eur", "1e999"),
        ):
            with self.subTest(field=field, value=value):
                claim = copy.deepcopy(self.claims[0])
                claim["incident"][field] = value
                result = self.run_case(claim)
                self.assertEqual(result["decision"]["route"], "human_review")
                self.assertEqual(result["evidence_store"]["errors"][0]["status"], "invalid_input")

    def test_missing_clause_rejects_automatic_decision(self):
        contract = dict(self.contract)
        del contract["C-05"]
        result = process(self.claims[0], self.policies, contract)
        self.assertEqual(result["decision"]["route"], "human_review")
        self.assertEqual(result["decision"]["citations"], [])
        self.assertEqual(result["evidence_store"]["errors"][-1]["status"], "citation_invalid")

    def test_clause_with_reversed_meaning_is_rejected(self):
        contract = dict(self.contract)
        contract["C-05"] = contract["C-05"].replace("is subtracted", "is not subtracted")
        result = process(self.claims[0], self.policies, contract)
        self.assertEqual(result["decision"]["route"], "human_review")
        self.assertEqual(result["evidence_store"]["errors"][-1]["status"], "citation_invalid")

    def test_out_of_domain_router_sends_for_review(self):
        result = process(self.claims[0], self.policies, self.contract, router=lambda _: False)
        self.assertEqual(result["decision"]["route"], "human_review")
        self.assertEqual(result["evidence_store"]["errors"][-1]["status"], "invalid_input")

    def test_large_difference(self):
        claim = dict(self.claims[0], estimated_amount_eur=9000)
        self.assertEqual(self.run_case(claim)["decision"]["route"], "fraud_review")
