from app.services.scientific_analysis import analyze_paper


def marked_page(page: int, text: str) -> str:
    return f"[PAGE {page}]\n{text}"


def test_analyzer_extracts_phase_two_entities_with_page_provenance():
    text = "\n\n".join([
        marked_page(1, (
            "This study aims to assess graph retrieval. "
            "The problem is that existing approaches are limited by incomplete evidence."
        )),
        marked_page(2, (
            "We propose a transformer and perform empirical research using the "
            "SQuAD dataset. We evaluate accuracy, precision, and F1-score."
        )),
        marked_page(3, (
            "We find that the proposed method improves accuracy. "
            "Our main contribution is an evidence-grounded framework."
        )),
        marked_page(4, (
            "More empirical research is needed because the research gap remains unclear. "
            "A limitation is that we use a small sample."
        )),
    ])

    analysis = analyze_paper(text)

    assert analysis["statistics"]["sentences_analyzed"] >= 4
    assert analysis["research_objectives"]
    assert analysis["research_problems"]
    assert analysis["research_findings"]
    assert analysis["research_gaps"]
    assert analysis["limitations_and_future_work"]
    assert analysis["author_contributions"]
    assert analysis["methodology"]["primary_methodology"] == "empirical_research"
    assert any(item["name"].lower() == "transformer" for item in analysis["algorithms_and_methods"])
    assert any(item["name"].lower() == "squad" for item in analysis["datasets"])
    assert any(item["name"].lower() == "accuracy" for item in analysis["evaluation_metrics"])

    for evidence_items in (
        analysis["research_objectives"],
        analysis["research_problems"],
        analysis["research_findings"],
        analysis["research_gaps"],
        analysis["limitations_and_future_work"],
        analysis["author_contributions"],
    ):
        assert all("page" in item and item["page"] in {1, 2, 3, 4} for item in evidence_items)


def test_analyzer_excludes_reference_pages_from_findings():
    text = (
        "[PAGE 1]\nWe find that the proposed model improves accuracy. "
        "[PAGE 5]\nReferences\n"
        "[PAGE 6]\nWe find that literature-only reference claims are not findings."
    )

    analysis = analyze_paper(text)
    finding_pages = [item["page"] for item in analysis["research_findings"]]

    assert 1 in finding_pages
    assert 5 not in finding_pages
    assert 6 not in finding_pages


def test_contributions_require_explicit_claim_and_do_not_copy_problem_as_limitation():
    text = (
        "[PAGE 1]\n"
        "This study aims to assess evidence-linked retrieval. "
        "The main problem is that existing approaches are limited by missing provenance. "
        "Our main contribution is a page-aware evidence framework."
    )

    analysis = analyze_paper(text)

    assert [item["text"] for item in analysis["author_contributions"]] == [
        "Our main contribution is a page-aware evidence framework."
    ]
    assert all(
        "existing approaches" not in item["text"]
        for item in analysis["limitations_and_future_work"]
    )


def test_analyzer_extracts_context_named_entities_and_ranked_metrics():
    text = marked_page(
        7,
        "We evaluate on MedNLI and QNLI datasets using AdamW optimizer and "
        "DeBERTa model. We report nDCG@10, BERTScore, and mean reciprocal rank. "
        "Our model handles domain shift.",
    )

    analysis = analyze_paper(text)

    assert {item["name"].casefold() for item in analysis["datasets"]} >= {
        "mednli",
        "qnli",
    }
    assert {item["name"].casefold() for item in analysis["algorithms_and_methods"]} >= {
        "adamw",
        "deberta",
    }
    assert {item["name"].casefold() for item in analysis["evaluation_metrics"]} >= {
        "ndcg@10",
        "bertscore",
        "mean reciprocal rank",
    }
    assert all(
        item["page"] == 7
        for field in ("datasets", "algorithms_and_methods", "evaluation_metrics")
        for item in analysis[field]
    )
    assert not any(item["name"].casefold() == "our" for item in analysis["algorithms_and_methods"])
