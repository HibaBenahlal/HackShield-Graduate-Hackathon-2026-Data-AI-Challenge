"""Benchmark XGBoost sur des sinistres étiquetés et inférence optionnelle."""
import argparse
import csv
import json
from pathlib import Path

FEATURES = ("PoliceReportFiled", "WitnessPresent", "Days_Policy_Claim")


def features(fields):
    report, witness = ({"yes": 1.0, "no": 0.0, True: 1.0, False: 0.0}.get(
        value.strip().lower() if isinstance(value, str) else value, float("nan"))
        for value in fields[:2])
    delay = {"none": 0.0, "1 to 7": 1.0, "8 to 15": 2.0, "15 to 30": 3.0,
             "more than 30": 4.0}.get(str(fields[2]).strip().lower(), float("nan"))
    return [report, witness, delay]


class FraudModel:
    def __init__(self, path):
        from xgboost import XGBClassifier
        self.model = XGBClassifier()
        self.model.load_model(path)

    def __call__(self, claim, days_since_policy):
        import math
        import numpy as np
        delay = None if days_since_policy is None else (
            "none" if days_since_policy == 0 else "1 to 7" if days_since_policy <= 7 else
            "8 to 15" if days_since_policy <= 15 else "15 to 30" if days_since_policy <= 30 else "more than 30")
        vector = features((claim.get("police_report_filed"), claim.get("witness_present"), delay))
        if sum(not math.isnan(value) for value in vector) < 2:
            return None
        return float(self.model.predict_proba(np.asarray([vector]))[0, 1])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", type=Path, required=True)
    parser.add_argument("--model", type=Path, default=Path("data/raw/fraud-model.json"))
    parser.add_argument("--metrics", type=Path, default=Path("results/fraud-benchmark.json"))
    args = parser.parse_args()
    import numpy as np
    from sklearn.metrics import average_precision_score, confusion_matrix, f1_score, precision_recall_curve
    from sklearn.metrics import precision_score, recall_score, roc_auc_score
    from sklearn.model_selection import GroupShuffleSplit, train_test_split
    from xgboost import XGBClassifier

    with args.csv.open(encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source))
    vectors = np.asarray([features(tuple(row[column] for column in FEATURES)) for row in rows])
    labels = np.asarray([int(row["FraudFound_P"]) for row in rows])
    groups = [row.get("PolicyNumber") for row in rows]
    if all(groups) and len(set(groups)) < len(groups):
        base, test = next(GroupShuffleSplit(test_size=.2, random_state=42).split(vectors, labels, groups))
        fit, valid = next(GroupShuffleSplit(test_size=.25, random_state=43).split(
            vectors[base], labels[base], np.asarray(groups)[base]))
        train, validation = base[fit], base[valid]
        split = "grouped_by_policy"
    else:
        base, test = train_test_split(np.arange(len(rows)), test_size=.2, random_state=42, stratify=labels)
        train, validation = train_test_split(base, test_size=.25, random_state=43, stratify=labels[base])
        split = "stratified"
    positives = labels[train].sum()
    model = XGBClassifier(n_estimators=100, max_depth=3, learning_rate=.05,
                          scale_pos_weight=(len(train) - positives) / positives,
                          random_state=42, n_jobs=2)
    model.fit(vectors[train], labels[train])
    precision, recall, thresholds = precision_recall_curve(labels[validation], model.predict_proba(vectors[validation])[:, 1])
    strength = 2 * precision[:-1] * recall[:-1] / np.maximum(precision[:-1] + recall[:-1], 1e-12)
    threshold = float(thresholds[np.argmax(strength)])
    probability = model.predict_proba(vectors[test])[:, 1]
    prediction = probability >= threshold
    metrics = dict(rows=len(rows), train=len(train), validation=len(validation), test=len(test), split=split,
                   fields=list(FEATURES), threshold=threshold, roc_auc=roc_auc_score(labels[test], probability),
                   average_precision=average_precision_score(labels[test], probability),
                   precision=precision_score(labels[test], prediction, zero_division=0),
                   recall=recall_score(labels[test], prediction, zero_division=0),
                   f1=f1_score(labels[test], prediction, zero_division=0),
                   confusion_matrix=confusion_matrix(labels[test], prediction, labels=[0, 1]).tolist())
    for path in (args.model, args.metrics):
        path.parent.mkdir(parents=True, exist_ok=True)
    model.save_model(args.model)
    args.metrics.write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
