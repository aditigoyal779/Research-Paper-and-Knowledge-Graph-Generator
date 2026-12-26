from app.services.scientific_analysis import analyze_paper
from app.db.session import Base
from app.models.graph import GraphEdge, GraphEvidence, GraphNode
from app.models.identity import Tenant
from app.models.paper import Paper
from app.services.graph_service import (
    KnowledgeGraphBuilder,
    _extract_author_candidates,
    extract_acronyms,
    normalize_name,
)


def test_entity_normalization_deduplicates_names():
    assert normalize_name("  XGBoost ") == "xgboost"
    assert normalize_name("SQuAD Dataset") == "squad dataset"
    assert normalize_name("图 神经网络") == "图 神经网络"


def test_long_form_acronyms_are_resolved():
    aliases = extract_acronyms(
        "[PAGE 1]\nWe use Bidirectional Encoder Representations from Transformers (BERT)."
    )
    assert aliases == {"bert": "Bidirectional Encoder Representations from Transformers"}


def test_author_extraction_reports_local_model_or_explicit_fallback():
    names, method = _extract_author_candidates(
        "[PAGE 1]\nJane Smith, Alex Lee\nAbstract: We study evidence.",
        "Research paper",
    )
    assert names == ["Jane Smith", "Alex Lee"]
    assert method in {"local_spacy_person_ner", "regex_fallback"}


def test_phase_three_entity_types_have_evidence():
    text = (
        "[PAGE 1]\nThis paper aims to evaluate retrieval. "
        "We propose a transformer on the SQuAD dataset using accuracy. "
        "We find that the proposed method improves accuracy."
    )
    analysis = analyze_paper(text)

    assert analysis["research_objectives"]
    assert analysis["algorithms_and_methods"]
    assert analysis["datasets"]
    assert analysis["evaluation_metrics"]
    assert analysis["research_findings"]


def test_shared_author_is_resolved_across_papers_with_per_paper_provenance():
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    text = (
        "[PAGE 1]\nShared Research Methods\n"
        "Jane Smith, Alex Lee\n"
        "Abstract: We study evidence-grounded retrieval across scientific papers."
    )
    try:
        with Session(engine) as db:
            tenant = Tenant(name="Test Workspace", slug="graph-test")
            db.add(tenant)
            db.flush()
            papers = [
                Paper(
                    tenant_id=tenant.id,
                    title=f"Shared Research Study {index}",
                    filename=f"shared-{index}.pdf",
                    sha256=f"{index:064x}",
                    storage_path=f"shared-{index}.pdf",
                    page_count=1,
                    extracted_text=text,
                    status="processed",
                )
                for index in (1, 2)
            ]
            db.add_all(papers)
            db.flush()
            for paper in papers:
                KnowledgeGraphBuilder(db, paper).build()
            db.commit()

            shared_author = db.scalar(
                select(GraphNode).where(
                    GraphNode.entity_type == "Author",
                    GraphNode.normalized_name == "jane smith",
                )
            )
            assert shared_author is not None
            author_edges = db.scalars(
                select(GraphEdge).where(
                    GraphEdge.source_id == shared_author.id,
                    GraphEdge.relation_type == "AUTHORS",
                )
            ).all()
            assert len(author_edges) == 2
            evidence = db.scalars(
                select(GraphEvidence).where(
                    GraphEvidence.edge_id.in_([edge.id for edge in author_edges]),
                )
            ).all()
            assert {item.paper_id for item in evidence} == {paper.id for paper in papers}
            assert all(item.page == 1 for item in evidence)
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()
