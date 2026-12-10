import copy
import unittest

from vericlaim.core import PACK, ROOT, arbitrate, cases, index_contract, load, policy_index, process, validate_citations


def statuses(result):
    return [error["status"] for error in result["evidence_store"]["errors"]]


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
                replay = dict(decision)
                replay.pop("latency_ms")
                self.assertEqual(arbitrate(copy.deepcopy(store)), replay)

    def test_covered_amount(self):
        self.assertEqual(self.run_case(self.claims[0])["decision"]["eligible_amount_eur"], 1550)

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
        self.assertIn("citation_invalid", statuses(result))

    def test_clause_with_reversed_meaning_is_rejected(self):
        contract = dict(self.contract)
        contract["C-05"] = contract["C-05"].replace("is subtracted", "is not subtracted")
        result = process(self.claims[0], self.policies, contract)
        self.assertEqual(result["decision"]["route"], "human_review")
        self.assertIn("citation_invalid", statuses(result))

    def test_out_of_domain_router_sends_for_review(self):
        result = process(self.claims[0], self.policies, self.contract, router=lambda _: False)
        self.assertEqual(result["decision"]["route"], "human_review")
        self.assertIn("invalid_input", statuses(result))

    def test_large_difference(self):
        claim = dict(self.claims[0], estimated_amount_eur=9000)
        self.assertEqual(self.run_case(claim)["decision"]["route"], "fraud_review")
