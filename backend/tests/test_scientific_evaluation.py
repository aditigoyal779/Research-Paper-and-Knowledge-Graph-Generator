import json
from pathlib import Path

from app.services.scientific_evaluation import evaluate_cases


def test_scientific_analysis_seed_evaluation_reports_page_aware_metrics():
    dataset_path = (
        Path(__file__).resolve().parents[2]
        / "data"
        / "evaluation"
        / "scientific_analysis_seed.json"
    )
    with dataset_path.open(encoding="utf-8") as dataset_file:
        report = evaluate_cases(json.load(dataset_file))

    assert report["case_count"] == 2
    assert report["overall"] == {"precision": 1.0, "recall": 1.0, "f1": 1.0}
    assert all(
        field["page_reference_accuracy"] == 1.0
        for field in report["fields"].values()
    )
    assert "not a representative benchmark" in report["quality_note"]
