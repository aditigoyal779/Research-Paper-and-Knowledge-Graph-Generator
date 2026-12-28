import pytest

from app.services.scicite_evaluation import evaluate_scicite


def test_scicite_evaluation_uses_only_labeled_contexts_and_reports_metrics():
    train = [
        {"string": "The proposed method supports the main hypothesis.", "label2": "supportive"},
        {"string": "The earlier result does not support this claim.", "label2": "not_supportive"},
        {"string": "A context without stance annotation.", "label2": None},
    ]
    test = [
        {"string": "The proposed method supports the main hypothesis.", "label2": "supportive"},
        {"string": "The earlier result does not support this claim.", "label2": "not_supportive"},
        {"string": "This context has no stance annotation.", "label2": None},
    ]

    report = evaluate_scicite(train, test)

    assert report["train_labeled_contexts"] == 2
    assert report["test_labeled_contexts"] == 2
    assert report["test_labels"] == {
        "not_supportive": 1,
        "supportive": 1,
    }
    assert report["metrics"]["accuracy"] == 1.0
    assert report["metrics"]["macro_f1"] == 1.0
    assert report["metrics"]["coverage"] == 1.0


def test_scicite_evaluation_rejects_unknown_stance_labels():
    with pytest.raises(ValueError, match="Unknown SciCite"):
        evaluate_scicite(
            [{"string": "Context.", "label2": "contradictory"}],
            [{"string": "Context.", "label2": "supportive"}],
        )
