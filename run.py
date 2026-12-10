"""Exécute les dossiers de démonstration et écrit leurs résultats."""
import argparse
import json
from pathlib import Path
from statistics import mean, quantiles
from time import perf_counter

from vericlaim.core import PACK, cases, index_contract, load, policy_index, process, validate_citations


def write_json(path, payload):
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--all", action="store_true")
    selection.add_argument("--claim-id")
    selection.add_argument("--claim-file", type=Path, help="Formulaire JSON avec pièces sous data/")
    parser.add_argument("--out", type=Path, default=Path("results"))
    parser.add_argument("--yolo-weights", type=Path)
    parser.add_argument("--ollama-model")
    parser.add_argument("--hybrid", action="store_true")
    parser.add_argument("--encoder", default="BAAI/bge-m3")
    parser.add_argument("--reranker", default="BAAI/bge-reranker-v2-m3")
    parser.add_argument("--bart-model")
    parser.add_argument("--fraud-model", type=Path)
    args = parser.parse_args()
    from vericlaim.models import BartRouter, HybridRanker
    ranker = HybridRanker.load(args.encoder, args.reranker) if args.hybrid else None
    router = BartRouter(args.bart_model) if args.bart_model else None
    from vericlaim.fraud_model import FraudModel
    fraud_model = FraudModel(args.fraud_model) if args.fraud_model else None
    try:
        selected = ([load(args.claim_file)] if args.claim_file else
                    [claim for claim in cases() if args.all or claim["claim_id"] == args.claim_id])
    except (OSError, ValueError) as error:
        parser.error(str(error))
    if not selected:
        parser.error("Identifiant de dossier inconnu")
    detector = None
    if args.yolo_weights:
        from ultralytics import YOLO
        detector = YOLO(str(args.yolo_weights))
    args.out.mkdir(parents=True, exist_ok=True)
    policies, contract = policy_index(), index_contract()
    expected = {} if args.claim_file else {
        item["claim_id"]: item for item in load(PACK / "expected-results.json")
    }
    timings, matches, reviews, invalid, rejected = [], 0, 0, 0, 0
    for claim in selected:
        start = perf_counter()
        directory = args.claim_file.resolve().parent if args.claim_file else PACK
        result = process(claim, policies, contract, directory=directory, detector=detector,
                         ollama_model=args.ollama_model, ranker=ranker, router=router,
                         fraud_model=fraud_model)
        timings.append((perf_counter() - start) * 1000)
        decision = result["decision"]
        if not args.claim_file:
            target = expected[claim["claim_id"]]
            matches += (decision["decision"] == target["coverage_decision"]
                        and decision["route"] == target["route"]
                        and decision["fraud_risk"] == target["fraud_risk"]
                        and set(target["required_citations"]) <= set(decision["citations"]))
        reviews += decision["needs_human_review"]
        invalid += not validate_citations(decision, result["evidence_store"])
        rejected += sum(error["status"] == "citation_invalid" for error in result["evidence_store"]["errors"])
        name = "custom-claim" if args.claim_file else claim["claim_id"]
        write_json(args.out / f"{name}.json", result)
        print(f"{name}  {decision['decision']} / {decision['route']}")
    p95 = quantiles(timings, n=20, method="inclusive")[18] if len(timings) > 1 else timings[0]
    write_json(args.out / "metrics.json", dict(cases=len(selected), matching_expected=None if args.claim_file else matches,
                                               human_reviews=reviews, invalid_citations=invalid,
                                               rejected_citation_outputs=rejected,
                                               mean_ms=round(mean(timings), 3),
                                               p95_ms=round(p95, 3),
                                               max_ms=round(max(timings), 3)))


if __name__ == "__main__":
    main()
