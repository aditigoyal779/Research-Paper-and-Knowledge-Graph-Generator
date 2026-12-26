import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from app.services.scientific_analysis import analyze_paper

EVALUATED_FIELDS = (
    "research_objectives",
    "research_problems",
    "research_findings",
    "research_gaps",
    "limitations_and_future_work",
    "author_contributions",
)
DEFAULT_DATASET = (
    Path(__file__).resolve().parents[3]
    / "data"
    / "evaluation"
    / "scientific_analysis_seed.json"
)


def _text_key(text: str) -> str:
    return " ".join(re.sub(r"\s+", " ", text).casefold().split())


def _precision_recall_f1(true_positive: int, predicted: int, expected: int) -> dict[str, float]:
    precision = true_positive / predicted if predicted else 0.0
    recall = true_positive / expected if expected else 0.0
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision + recall
        else 0.0
    )
    return {
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
    }


def evaluate_cases(cases: list[dict[str, Any]]) -> dict[str, Any]:
    if not cases:
        raise ValueError("The scientific-analysis evaluation dataset is empty.")

    counts: dict[str, Counter[str]] = defaultdict(Counter)
    for case in cases:
        analysis = analyze_paper(case["text"])
        expected_fields = case["expected"]
        for field in EVALUATED_FIELDS:
            expected = expected_fields.get(field, [])
            predicted = analysis[field]
            gold_labels = Counter(
                (_text_key(item["text"]), item["page"])
                for item in expected
            )
            predicted_labels = Counter(
                (_text_key(item["text"]), item["page"])
                for item in predicted
            )
            counts[field]["true_positive"] += sum((gold_labels & predicted_labels).values())
            counts[field]["predicted"] += sum(predicted_labels.values())
            counts[field]["expected"] += sum(gold_labels.values())

            gold_by_text: dict[str, Counter[int]] = defaultdict(Counter)
            predicted_by_text: dict[str, Counter[int]] = defaultdict(Counter)
            for text, page in gold_labels.elements():
                gold_by_text[text][page] += 1
            for text, page in predicted_labels.elements():
                predicted_by_text[text][page] += 1
            text_matches = sum(
                min(sum(gold_pages.values()), sum(predicted_by_text[text].values()))
                for text, gold_pages in gold_by_text.items()
                if text in predicted_by_text
            )
            page_matches = sum(
                sum((gold_pages & predicted_by_text[text]).values())
                for text, gold_pages in gold_by_text.items()
                if text in predicted_by_text
            )
            counts[field]["page_matches"] += page_matches
            counts[field]["text_matches"] += text_matches

    field_results = {}
    totals: Counter[str] = Counter()
    for field in EVALUATED_FIELDS:
        field_counts = counts[field]
        field_results[field] = {
            **_precision_recall_f1(
                field_counts["true_positive"],
                field_counts["predicted"],
                field_counts["expected"],
            ),
            "predicted": field_counts["predicted"],
            "expected": field_counts["expected"],
            "page_reference_accuracy": round(
                field_counts["page_matches"] / field_counts["text_matches"],
                4,
            ) if field_counts["text_matches"] else 0.0,
        }
        for key in ("true_positive", "predicted", "expected"):
            totals[key] += field_counts[key]
    return {
        "case_count": len(cases),
        "evaluated_fields": list(EVALUATED_FIELDS),
        "overall": _precision_recall_f1(
            totals["true_positive"],
            totals["predicted"],
            totals["expected"],
        ),
        "fields": field_results,
        "quality_note": (
            "This small seed set is a regression check for explicit trigger patterns, "
            "not a representative benchmark or a claim of scientific extraction accuracy."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate page-aware scientific analysis.")
    parser.add_argument(
        "dataset",
        nargs="?",
        type=Path,
        default=DEFAULT_DATASET,
        help="JSON dataset containing text and expected evidence labels.",
    )
    arguments = parser.parse_args()
    with arguments.dataset.open(encoding="utf-8") as dataset_file:
        cases = json.load(dataset_file)
    print(json.dumps(evaluate_cases(cases), indent=2))


if __name__ == "__main__":
    main()
