from app.services.scifact_evaluation import evaluate_scifact


def test_scifact_evaluation_reports_support_and_contradiction_retrieval():
    corpus = [
        {
            "doc_id": 1,
            "title": "Graph method improves retrieval",
            "abstract": ["Graph retrieval improved precision."],
        },
        {
            "doc_id": 2,
            "title": "Graph method reduces retrieval",
            "abstract": ["Graph retrieval reduced precision."],
        },
        {
            "doc_id": 3,
            "title": "Unrelated chemistry study",
            "abstract": ["A chemical reaction was measured."],
        },
    ]
    claims = [
        {
            "id": 1,
            "claim": "Graph retrieval improved precision",
            "evidence": {"1": [{"label": "SUPPORT", "sentences": [0]}]},
        },
        {
            "id": 2,
            "claim": "Graph retrieval improves precision",
            "evidence": {"2": [{"label": "CONTRADICT", "sentences": [0]}]},
        },
        {
            "id": 3,
            "claim": "The sky is green",
            "evidence": {},
        },
    ]

    report = evaluate_scifact(corpus, claims)

    assert report["claims_total"] == 3
    assert report["claims_with_evidence"] == 2
    assert report["claims_without_evidence"] == 1
    assert report["retrieval"]["recall_at_10"] == 1.0
    assert report["evidence_recall_at_10_by_label"] == {
        "SUPPORT": 1.0,
        "CONTRADICT": 1.0,
    }
