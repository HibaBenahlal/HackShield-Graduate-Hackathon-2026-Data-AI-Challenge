"""Inspect a claim: validation + agents (form, policy, document, image), printed for humans.

Usage:
    python -m vericlaim.inspect_claim CLM-SYN-001
    python -m vericlaim.inspect_claim --all
    python -m vericlaim.inspect_claim --all --brief
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field

from vericlaim import config
from vericlaim.agents import document_agent, form_agent, image_agent, policy_agent
from vericlaim.agents.base import safe_run
from vericlaim.loaders import load_claims, load_policies, validate_against_contract_schema
from vericlaim.schemas import AgentError, Claim, EvidenceStore, Policy
from vericlaim.validation import ValidationResult, validate_claim


@dataclass
class ClaimAnalysis:
    claim: Claim
    validation: ValidationResult
    store: EvidenceStore
    errors: list[AgentError] = field(default_factory=list)  # validation + agents
    schema_errors: list[str] = field(default_factory=list)


def analyze_claim(claim: Claim, policies: dict[str, Policy]) -> ClaimAnalysis:
    """Run validation then the agents (form, policy, document, image). Never raises."""
    validation = validate_claim(claim, policies)
    store = EvidenceStore(claim_id=claim.claim_id)
    errors = list(validation.errors)
    errors += safe_run("form_agent", form_agent.run, claim, store)
    if validation.policy is not None:
        errors += safe_run("policy_agent", policy_agent.run, claim, validation.policy, store)
    errors += safe_run("document_agent", document_agent.run, claim, store)
    errors += safe_run("image_agent", image_agent.run, claim, store)
    schema_errors = validate_against_contract_schema(store.to_contract_json())
    return ClaimAnalysis(claim, validation, store, errors, schema_errors)


def load_all_claims() -> dict[str, Claim]:
    claims = load_claims(config.CLAIMS_PATH) + load_claims(config.SAMPLE_CLAIM_PATH)
    return {c.claim_id: c for c in claims}


def _print_analysis(a: ClaimAnalysis, brief: bool) -> None:
    v = a.validation
    bar = "=" * 72
    print(bar)
    print(f"Dossier {a.claim.claim_id}  (police {a.claim.policy_id}, type {a.claim.incident.type})")
    print(bar)
    print(f"Validation : {'VALIDE' if v.is_valid else 'INVALIDE'}")
    if v.policy:
        print(f"  Police retenue      : {v.policy.policy_id} ({v.policy.product}) {v.policy.coverage}")
    print(f"  Pièces manquantes   : {v.missing_documents or 'aucune'}")
    for w in v.warnings:
        print(f"  ! {w}")

    print(f"\nEvidenceStore : {len(a.store.evidences)} preuve(s)")
    if brief:
        for ev in a.store.evidences:
            print(f"  - {ev.evidence_id:<28} [{ev.source_type.value:<8} {ev.confidence:.2f}] {ev.claim}")
    else:
        print(json.dumps(a.store.to_contract_json(), indent=2, ensure_ascii=False))

    print(f"\nErreurs : {len(a.errors) or 'aucune'}")
    for e in a.errors:
        print(f"  - [{e.state.value}] {e.agent} : {e.message}")

    print(f"\nSchéma JSON EvidenceStore : {'OK' if not a.schema_errors else 'KO'}")
    for s in a.schema_errors:
        print(f"  - {s}")
    print()


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Inspecte un dossier VeriClaim (validation + agents déterministes).")
    parser.add_argument("claim_id", nargs="?", help="ex. CLM-SYN-001 ou CLM-DEMO-001")
    parser.add_argument("--all", action="store_true", help="tous les dossiers (synthétiques + démo)")
    parser.add_argument("--brief", action="store_true", help="une ligne par preuve au lieu du JSON complet")
    args = parser.parse_args(argv)

    claims = load_all_claims()
    if args.all:
        selected = list(claims.values())
    elif args.claim_id:
        if args.claim_id not in claims:
            print(f"Dossier inconnu : {args.claim_id}. Disponibles : {', '.join(claims)}", file=sys.stderr)
            return 2
        selected = [claims[args.claim_id]]
    else:
        parser.print_help()
        return 2

    policies = load_policies(config.POLICIES_PATH)
    schema_ok = True
    for claim in selected:
        analysis = analyze_claim(claim, policies)
        schema_ok &= not analysis.schema_errors
        _print_analysis(analysis, args.brief)
    return 0 if schema_ok else 1


if __name__ == "__main__":
    sys.exit(main())
