import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any

from app.services.retrieval_service import bm25_scores_from_tokens, tokenize

DEFAULT_DATASET_DIR = (
    Path(__file__).resolve().parents[3]
    / "data"
    / "evaluation"
    / "scicite"
)
STANCE_LABELS = {"supportive", "not_supportive", "cant_determine"}


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    records = []
    with path.open(encoding="utf-8") as dataset_file:
        for line_number, line in enumerate(dataset_file, start=1):
            if not line.strip():
                continue
            record = json.loads(line)
            if not isinstance(record, dict):
                raise ValueError(f"{path}:{line_number} must contain a JSON object.")
            records.append(record)
    return records


def _labeled_contexts(records: list[dict[str, Any]], split: str) -> list[dict[str, str]]:
    contexts = []
    for record in records:
        context = record.get("string")
        label = record.get("label2")
        if not isinstance(context, str) or not context.strip():
            raise ValueError(f"SciCite {split} rows must include citation context text.")
        if label is None:
            continue
        if label not in STANCE_LABELS:
            raise ValueError(f"Unknown SciCite citation stance label: {label!r}.")
        contexts.append({"text": context, "label": label})
    return contexts


def _classification_metrics(
    expected: list[str],
    predicted: list[str | None],
) -> dict[str, Any]:
    labels = sorted(set(expected))
    per_label = {}
    f1_values = []
    for label in labels:
        true_positive = sum(
            actual == label and prediction == label
            for actual, prediction in zip(expected, predicted, strict=True)
        )
        false_positive = sum(
            actual != label and prediction == label
            for actual, prediction in zip(expected, predicted, strict=True)
        )
        false_negative = sum(
            actual == label and prediction != label
            for actual, prediction in zip(expected, predicted, strict=True)
        )
        precision = (
            true_positive / (true_positive + false_positive)
            if true_positive + false_positive
            else 0.0
        )
        recall = (
            true_positive / (true_positive + false_negative)
            if true_positive + false_negative
            else 0.0
        )
        f1 = (
            2 * precision * recall / (precision + recall)
            if precision + recall
            else 0.0
        )
        per_label[label] = {
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
            "support": sum(actual == label for actual in expected),
        }
        f1_values.append(f1)

    return {
        "accuracy": round(
            sum(actual == prediction for actual, prediction in zip(
                expected,
                predicted,
                strict=True,
            )) / len(expected),
            4,
        ),
        "macro_f1": round(sum(f1_values) / len(f1_values), 4),
        "coverage": round(
            sum(prediction is not None for prediction in predicted) / len(predicted),
            4,
        ),
        "per_label": per_label,
    }


def evaluate_scicite(
    train_records: list[dict[str, Any]],
    test_records: list[dict[str, Any]],
) -> dict[str, Any]:
    train = _labeled_contexts(train_records, "train")
    test = _labeled_contexts(test_records, "test")
    if not train:
        raise ValueError("SciCite train split has no labeled citation contexts.")
    if not test:
        raise ValueError("SciCite test split has no labeled citation contexts.")

    tokenized_train = {
        str(index): tokenize(item["text"])
        for index, item in enumerate(train)
    }
    expected = []
    predicted: list[str | None] = []
    for item in test:
        expected.append(item["label"])
        scores = bm25_scores_from_tokens(tokenized_train, item["text"])
        nearest = sorted(scores.items(), key=lambda score: (-score[1], score[0]))
        predicted.append(
            train[int(nearest[0][0])]["label"] if nearest else None
        )

    label_counts = Counter(item["label"] for item in test)
    return {
        "dataset": "SciCite",
        "split": "official test",
        "method": "BM25 1-nearest-neighbor label transfer",
        "train_labeled_contexts": len(train),
        "test_labeled_contexts": len(test),
        "test_labels": dict(sorted(label_counts.items())),
        "metrics": _classification_metrics(expected, predicted),
        "quality_note": (
            "Evaluation-only lexical baseline. SciCite's not_supportive label is not "
            "equivalent to a verified contradiction. Results do not justify showing "
            "citation stance counts for user papers."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Evaluate a lexical citation-context baseline on SciCite."
    )
    parser.add_argument(
        "--dataset-dir",
        type=Path,
        default=DEFAULT_DATASET_DIR,
        help="Directory containing train.jsonl and test.jsonl.",
    )
    args = parser.parse_args()
    report = evaluate_scicite(
        _read_jsonl(args.dataset_dir / "train.jsonl"),
        _read_jsonl(args.dataset_dir / "test.jsonl"),
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
