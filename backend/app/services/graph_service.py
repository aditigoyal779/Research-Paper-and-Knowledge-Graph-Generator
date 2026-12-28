import re
import unicodedata
from functools import lru_cache
from typing import Any
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.graph import GraphAlias, GraphEdge, GraphEvidence, GraphNode
from app.models.paper import Paper
from app.services.scientific_analysis import analyze_paper


def normalize_name(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).lower()
    return " ".join(
        "".join(char if char.isalnum() else " " for char in value).split()
    )


def canonical_name(value: str) -> str:
    value = re.sub(r"\s+", " ", value).strip(" .,:;-")
    return value[:500]


def normalize_evidence(evidence: dict | None) -> dict | None:
    if not evidence:
        return None
    text = evidence.get("text") or evidence.get("evidence")
    page = evidence.get("page")
    if not text or not isinstance(page, int):
        return None
    return {"text": str(text), "page": page}


def extract_authors(extracted_text: str, paper_title: str) -> list[str]:
    authors, _ = extract_author_evidence(extracted_text, paper_title)
    return [item["name"] for item in authors]


@lru_cache(maxsize=1)
def _load_local_nlp():
    try:
        import spacy
    except ImportError:
        return None
    try:
        return spacy.load(settings.SPACY_MODEL, disable=["parser", "lemmatizer"])
    except OSError:
        return None


def _extract_author_candidates(extracted_text: str, paper_title: str) -> tuple[list[str], str]:
    first_page_match = re.search(
        r"\[PAGE\s+1\](.*?)(?=\[PAGE\s+\d+\]|\Z)",
        extracted_text,
        re.IGNORECASE | re.DOTALL,
    )
    first_page = first_page_match.group(1) if first_page_match else extracted_text[:3000]
    header = re.split(
        r"\b(?:abstract|introduction|keywords)\b",
        first_page,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0]
    title_key = normalize_name(paper_title)

    nlp = _load_local_nlp()
    if nlp:
        names = []
        for entity in nlp(header).ents:
            name = canonical_name(entity.text)
            if (
                entity.label_ == "PERSON"
                and len(name.split()) >= 2
                and normalize_name(name) != title_key
            ):
                names.append(name)
        if names:
            return _deduplicate_names(names)[:12], "local_spacy_person_ner"

    authors = []
    for match in re.finditer(
        r"\b([A-Z][A-Za-z-]*(?:\s+[A-Z]\.?){0,2}\s+[A-Z][A-Za-z-]*)"
        r"(?=\s*(?:,|and|\n)|\s+\{)",
        header,
    ):
        name = canonical_name(match.group(1))
        if name and normalize_name(name) != title_key and len(name.split()) >= 2:
            authors.append(name)

    return _deduplicate_names(authors)[:12], "regex_fallback"


def _deduplicate_names(names: list[str]) -> list[str]:
    unique = []
    seen = set()
    for name in names:
        key = normalize_name(name)
        if key not in seen:
            unique.append(name)
            seen.add(key)
    return unique


def extract_acronyms(extracted_text: str) -> dict[str, str]:
    """Resolve common long-form (ACRONYM) definitions using word initials."""
    aliases = {}
    stop_words = {"a", "an", "and", "for", "from", "in", "of", "on", "the", "to", "with"}
    pattern = re.compile(
        r"(?P<words>(?:[A-Za-z][A-Za-z0-9-]*\s+){2,13})"
        r"\((?P<short>[A-Z][A-Z0-9-]{1,9})\)"
    )
    for match in pattern.finditer(extracted_text):
        acronym = match.group("short")
        words = match.group("words").split()
        for start in range(len(words)):
            candidate = canonical_name(" ".join(words[start:]))
            initials = "".join(
                word[0].upper()
                for word in candidate.split()
                if word.lower() not in stop_words
            )
            if initials == acronym and len(normalize_name(candidate)) > len(normalize_name(acronym)):
                aliases[normalize_name(acronym)] = candidate
                break
    return aliases


class KnowledgeGraphBuilder:
    def __init__(self, db: Session, paper: Paper):
        self.db = db
        self.paper = paper
        self.analysis = analyze_paper(paper.extracted_text)
        self.acronyms = extract_acronyms(paper.extracted_text)
        self.touched_edge_ids = set()
        self.touched_node_ids = set()
        self.touched_evidence = set()

    def get_or_create_node(
        self,
        entity_type: str,
        name: str,
        properties: dict | None = None,
        aliases: list[str] | None = None,
        identity: str | None = None,
    ) -> GraphNode:
        name = canonical_name(name)
        if not name:
            raise ValueError("Entity name cannot be empty")
        normalized = normalize_name(identity or name)
        alias_names = list(aliases or [])
        resolved = None

        if entity_type in {"Algorithm", "Dataset", "Metric", "Methodology"}:
            resolved = self.acronyms.get(normalize_name(name))
            if resolved:
                alias_names.append(name)
                name = resolved
                normalized = normalize_name(name)

        node = None
        if entity_type == "Paper" and properties and "paper_id" in properties:
            existing_papers = self.db.scalars(
                select(GraphNode).where(GraphNode.entity_type == "Paper")
            ).all()
            node = next(
                (
                    candidate for candidate in existing_papers
                    if candidate.tenant_id == self.paper.tenant_id
                    and (candidate.properties or {}).get("paper_id") == properties["paper_id"]
                ),
                None,
            )
            if node:
                node.normalized_name = normalized
                node.properties = {**(node.properties or {}), **properties}
        if not node:
            node = self.db.scalar(
                select(GraphNode).where(
                    GraphNode.tenant_id == self.paper.tenant_id,
                    GraphNode.entity_type == entity_type,
                    GraphNode.normalized_name == normalized,
                )
            )
        if not node:
            for alias_name in dict.fromkeys(alias_names):
                alias = self.db.scalar(
                    select(GraphAlias).where(
                        GraphAlias.tenant_id == self.paper.tenant_id,
                        GraphAlias.entity_type == entity_type,
                        GraphAlias.normalized_alias == normalize_name(alias_name),
                    )
                )
                if alias:
                    if (
                        resolved
                        and alias.node.normalized_name != normalized
                    ):
                        continue
                    node = alias.node
                    break
        if not node:
            node = GraphNode(
                tenant_id=self.paper.tenant_id,
                entity_type=entity_type,
                canonical_name=name,
                normalized_name=normalized,
                properties=properties or {},
            )
            self.db.add(node)
            self.db.flush()
        elif properties and entity_type == "Paper":
            node.properties = {**(node.properties or {}), **properties}

        processed_aliases = set()
        for alias_name in alias_names:
            alias_name = canonical_name(alias_name)
            normalized_alias = normalize_name(alias_name)
            if (
                not normalized_alias
                or normalized_alias == node.normalized_name
                or normalized_alias in processed_aliases
            ):
                continue
            processed_aliases.add(normalized_alias)
            existing_alias = self.db.scalar(
                select(GraphAlias).where(
                    GraphAlias.tenant_id == self.paper.tenant_id,
                    GraphAlias.entity_type == entity_type,
                    GraphAlias.normalized_alias == normalized_alias,
                )
            )
            if not existing_alias:
                self.db.add(GraphAlias(
                    tenant_id=self.paper.tenant_id,
                    entity_type=entity_type,
                    node_id=node.id,
                    alias=alias_name,
                    normalized_alias=normalized_alias,
                ))
        return node

    def connect(
        self,
        source: GraphNode,
        relation_type: str,
        target: GraphNode,
        evidence: dict | None = None,
    ) -> GraphEdge:
        edge = self.db.scalar(
            select(GraphEdge).where(
                GraphEdge.source_id == source.id,
                GraphEdge.target_id == target.id,
                GraphEdge.relation_type == relation_type,
            )
        )
        if not edge:
            edge = GraphEdge(
                source_id=source.id,
                target_id=target.id,
                relation_type=relation_type,
                properties={},
            )
            self.db.add(edge)
            self.db.flush()
        self.touched_edge_ids.add(edge.id)
        self.touched_node_ids.update((source.id, target.id))

        evidence = normalize_evidence(evidence)
        if evidence:
            self.touched_evidence.add((
                "edge", edge.id, evidence["page"], evidence["text"]
            ))
            existing = self.db.scalar(
                select(GraphEvidence).where(
                    GraphEvidence.paper_id == self.paper.id,
                    GraphEvidence.edge_id == edge.id,
                    GraphEvidence.page == evidence["page"],
                    GraphEvidence.text == evidence["text"],
                )
            )
            if not existing:
                self.db.add(GraphEvidence(
                    paper_id=self.paper.id,
                    edge_id=edge.id,
                    page=evidence["page"],
                    text=evidence["text"],
                ))
        return edge

    def add_evidence(self, node: GraphNode, evidence: dict) -> None:
        evidence = normalize_evidence(evidence)
        if not evidence:
            return
        self.touched_node_ids.add(node.id)
        self.touched_evidence.add((
            "node", node.id, evidence["page"], evidence["text"]
        ))
        existing = self.db.scalar(
            select(GraphEvidence).where(
                GraphEvidence.paper_id == self.paper.id,
                GraphEvidence.node_id == node.id,
                GraphEvidence.page == evidence["page"],
                GraphEvidence.text == evidence["text"],
            )
        )
        if not existing:
            self.db.add(GraphEvidence(
                paper_id=self.paper.id,
                node_id=node.id,
                page=evidence["page"],
                text=evidence["text"],
            ))

    def build(self) -> dict:
        candidate_node_ids = _previous_paper_graph_node_ids(self.db, self.paper.id)
        author_evidence, author_method = extract_author_evidence(
            self.paper.extracted_text,
            self.paper.title,
        )
        paper_node = self.get_or_create_node(
            "Paper",
            self.paper.title,
            {
                "paper_id": self.paper.id,
                "filename": self.paper.filename,
                "sha256": self.paper.sha256,
                "extraction_metadata": {
                    "author_extraction": author_method,
                    "entity_resolution": "type-scoped normalized names and explicitly defined acronyms",
                },
            },
            identity=f"paper-{self.paper.id}",
        )

        for item in author_evidence:
            author = self.get_or_create_node("Author", item["name"])
            self.connect(
                author,
                "AUTHORS",
                paper_node,
                item,
            )

        findings = self.analysis["research_findings"]
        for item in findings:
            finding_name = item["text"]
            finding = self.get_or_create_node("Finding", finding_name[:500])
            self.add_evidence(finding, item)
            self.connect(paper_node, "HAS_FINDING", finding, item)

        methodology = self.analysis["methodology"]
        methodology_name = methodology["primary_methodology"]
        if methodology_name != "undetermined":
            node = self.get_or_create_node("Methodology", methodology_name)
            evidence = methodology["evidence"][0] if methodology["evidence"] else None
            self.connect(paper_node, "USES_METHODOLOGY", node, evidence)

        relation_groups = [
            ("research_objectives", "Objective", "HAS_OBJECTIVE"),
            ("research_problems", "Problem", "HAS_PROBLEM"),
            ("research_gaps", "ResearchGap", "HAS_RESEARCH_GAP"),
            ("limitations_and_future_work", "Limitation", "HAS_LIMITATION"),
            ("author_contributions", "Contribution", "HAS_CONTRIBUTION"),
        ]
        for field, entity_type, relation in relation_groups:
            for item in self.analysis[field]:
                node = self.get_or_create_node(entity_type, item["text"][:500])
                self.add_evidence(node, item)
                self.connect(paper_node, relation, node, item)

        for item in self.analysis["algorithms_and_methods"]:
            node = self.get_or_create_node(
                "Algorithm", item["name"], aliases=self._aliases_in(item)
            )
            self.add_evidence(node, item)
            self.connect(paper_node, "USES_ALGORITHM", node, item)

        for item in self.analysis["datasets"]:
            node = self.get_or_create_node(
                "Dataset", item["name"], aliases=self._aliases_in(item)
            )
            self.add_evidence(node, item)
            self.connect(paper_node, "USES_DATASET", node, item)

        for item in self.analysis["evaluation_metrics"]:
            node = self.get_or_create_node(
                "Metric", item["name"], aliases=self._aliases_in(item)
            )
            self.add_evidence(node, item)
            self.connect(paper_node, "USES_METRIC", node, item)

        _clean_rebuilt_paper_graph(
            self.db,
            self.paper.id,
            self.touched_edge_ids,
            self.touched_evidence,
            candidate_node_ids,
        )
        self.db.flush()
        graph = serialize_paper_graph(
            self.db,
            self.paper.id,
            tenant_id=self.paper.tenant_id,
        )
        return graph

    def _aliases_in(self, evidence: dict) -> list[str]:
        text = evidence.get("text") or evidence.get("evidence") or ""
        return [
            acronym
            for acronym in self.acronyms
            if re.search(
                rf"(?<!\w){re.escape(acronym)}(?!\w)",
                normalize_name(text),
            )
        ]


def serialize_paper_graph(
    db: Session,
    paper_id: int,
    tenant_id: int | None = None,
) -> dict:
    if tenant_id is None:
        paper = db.get(Paper, paper_id)
        if paper is not None:
            tenant_id = paper.tenant_id
    evidence_statement = select(GraphEvidence).where(GraphEvidence.paper_id == paper_id)
    if tenant_id is not None:
        evidence_statement = evidence_statement.join(
            Paper,
            Paper.id == GraphEvidence.paper_id,
        ).where(Paper.tenant_id == tenant_id)
    evidence_rows = db.scalars(
        evidence_statement
    ).all()

    node_ids = set()
    edge_ids = set()
    evidence_by_node = {}
    evidence_by_edge = {}

    for evidence in evidence_rows:
        item = {"page": evidence.page, "text": evidence.text}
        if evidence.node_id:
            node_ids.add(evidence.node_id)
            evidence_by_node.setdefault(evidence.node_id, []).append(item)
        if evidence.edge_id:
            edge_ids.add(evidence.edge_id)
            evidence_by_edge.setdefault(evidence.edge_id, []).append(item)

    paper_node = db.scalar(
        select(GraphNode).where(
            *([GraphNode.tenant_id == tenant_id] if tenant_id is not None else []),
            GraphNode.entity_type == "Paper",
            GraphNode.normalized_name == normalize_name(f"paper-{paper_id}"),
        )
    )
    if paper_node:
        paper_edges = db.scalars(
            select(GraphEdge).where(
                or_(
                    GraphEdge.source_id == paper_node.id,
                    GraphEdge.target_id == paper_node.id,
                )
            )
        ).all()
        for edge in paper_edges:
            edge_ids.add(edge.id)
            node_ids.add(edge.source_id)
            node_ids.add(edge.target_id)

    edge_rows = db.scalars(
        select(GraphEdge)
        .where(GraphEdge.id.in_(edge_ids))
        .order_by(GraphEdge.id)
    ).all() if edge_ids else []
    for edge in edge_rows:
        node_ids.update((edge.source_id, edge.target_id))

    node_statement = select(GraphNode).where(GraphNode.id.in_(node_ids))
    if tenant_id is not None:
        node_statement = node_statement.where(GraphNode.tenant_id == tenant_id)
    node_rows = db.scalars(node_statement.order_by(GraphNode.id)).all() if node_ids else []
    nodes_by_id = {node.id: node for node in node_rows}

    alias_statement = select(GraphAlias).where(
        GraphAlias.node_id.in_(nodes_by_id.keys())
    )
    if tenant_id is not None:
        alias_statement = alias_statement.where(GraphAlias.tenant_id == tenant_id)
    aliases_by_node: dict[int, list[str]] = {}
    if nodes_by_id:
        for alias in db.scalars(alias_statement.order_by(GraphAlias.id)).all():
            aliases_by_node.setdefault(alias.node_id, []).append(alias.alias)

    nodes = [
        {
            "id": node.id,
            "type": node.entity_type,
            "name": node.canonical_name,
            "normalized_name": node.normalized_name,
            "properties": node.properties,
            "aliases": aliases_by_node.get(node.id, []),
            "evidence": evidence_by_node.get(node.id, []),
        }
        for node in node_rows
    ]
    edges = [
        {
            "id": edge.id,
            "source": edge.source_id,
            "target": edge.target_id,
            "type": edge.relation_type,
            "evidence": evidence_by_edge.get(edge.id, []),
        }
        for edge in edge_rows
        if edge.source_id in nodes_by_id and edge.target_id in nodes_by_id
    ]

    result = {
        "paper_id": paper_id,
        "tenant_id": tenant_id,
        "node_count": len(nodes),
        "edge_count": len(edges),
        "nodes": nodes,
        "edges": edges,
    }
    if paper_node and paper_node.properties.get("extraction_metadata"):
        result["extraction_metadata"] = paper_node.properties["extraction_metadata"]
    return result


def _author_source_passage(extracted_text: str, author_name: str) -> str:
    page_match = re.search(
        r"\[PAGE\s+1\](.*?)(?=\[PAGE\s+\d+\]|\Z)",
        extracted_text,
        re.IGNORECASE | re.DOTALL,
    )
    first_page = page_match.group(1) if page_match else extracted_text[:3000]
    match = re.search(re.escape(author_name), first_page, re.IGNORECASE)
    if not match:
        return author_name
    start = max(0, match.start() - 100)
    end = min(len(first_page), match.end() + 100)
    return " ".join(first_page[start:end].split())


def extract_author_evidence(
    extracted_text: str,
    paper_title: str,
) -> tuple[list[dict[str, Any]], str]:
    names, method = _extract_author_candidates(extracted_text, paper_title)
    return [
        {
            "name": name,
            "page": 1,
            "evidence": _author_source_passage(extracted_text, name),
        }
        for name in names
    ], method


def _find_paper_node(db: Session, paper_id: int) -> GraphNode | None:
    paper = db.get(Paper, paper_id)
    if paper is None:
        return None
    paper_nodes = db.scalars(
        select(GraphNode).where(
            GraphNode.entity_type == "Paper",
            GraphNode.tenant_id == paper.tenant_id,
        )
    ).all()
    return next(
        (
            node for node in paper_nodes
            if (node.properties or {}).get("paper_id") == paper_id
        ),
        None,
    )


def _previous_paper_graph_node_ids(db: Session, paper_id: int) -> set[int]:
    paper_node = _find_paper_node(db, paper_id)
    candidate_ids = set()
    if paper_node:
        edges = db.scalars(
            select(GraphEdge).where(
                or_(
                    GraphEdge.source_id == paper_node.id,
                    GraphEdge.target_id == paper_node.id,
                )
            )
        ).all()
        for edge in edges:
            candidate_ids.update((edge.source_id, edge.target_id))

    evidence_rows = db.scalars(
        select(GraphEvidence).where(GraphEvidence.paper_id == paper_id)
    ).all()
    candidate_ids.update(
        evidence.node_id for evidence in evidence_rows if evidence.node_id
    )
    return candidate_ids


def _clean_rebuilt_paper_graph(
    db: Session,
    paper_id: int,
    touched_edge_ids: set[int],
    touched_evidence: set[tuple[str, int, int, str]],
    candidate_node_ids: set[int],
) -> None:
    paper_node = _find_paper_node(db, paper_id)
    if paper_node:
        edges = db.scalars(
            select(GraphEdge).where(
                or_(
                    GraphEdge.source_id == paper_node.id,
                    GraphEdge.target_id == paper_node.id,
                )
            )
        ).all()
        for edge in edges:
            if edge.id not in touched_edge_ids:
                candidate_node_ids.update((edge.source_id, edge.target_id))
                db.delete(edge)

    evidence_rows = db.scalars(
        select(GraphEvidence).where(GraphEvidence.paper_id == paper_id)
    ).all()
    for item in evidence_rows:
        if item.node_id:
            evidence_key = ("node", item.node_id, item.page, item.text)
        elif item.edge_id:
            evidence_key = ("edge", item.edge_id, item.page, item.text)
        else:
            evidence_key = ("", 0, item.page, item.text)
        if evidence_key not in touched_evidence:
            db.delete(item)
    db.flush()

    removable_types = {
        "Author", "Finding", "Objective", "Problem",
        "ResearchGap", "Limitation", "Contribution",
    }
    for node_id in candidate_node_ids:
        if paper_node and node_id == paper_node.id:
            continue
        node = db.get(GraphNode, node_id)
        if not node or node.entity_type not in removable_types:
            continue
        has_edges = db.scalar(
            select(GraphEdge.id).where(
                or_(
                    GraphEdge.source_id == node.id,
                    GraphEdge.target_id == node.id,
                )
            ).limit(1)
        )
        has_evidence = db.scalar(
            select(GraphEvidence.id).where(GraphEvidence.node_id == node.id).limit(1)
        )
        if not has_edges and not has_evidence:
            db.delete(node)
    db.flush()


def serialize_corpus_graph(
    db: Session,
    limit: int = 500,
    tenant_id: int | None = None,
) -> dict:
    evidence_statement = select(GraphEvidence)
    if tenant_id is not None:
        evidence_statement = evidence_statement.join(
            Paper,
            Paper.id == GraphEvidence.paper_id,
        ).where(Paper.tenant_id == tenant_id)
    evidence_rows = db.scalars(
        evidence_statement.order_by(GraphEvidence.id).limit(5000)
    ).all()
    relevant_node_ids = {
        item.node_id for item in evidence_rows if item.node_id is not None
    }
    relevant_edge_ids = {
        item.edge_id for item in evidence_rows if item.edge_id is not None
    }
    edge_rows = db.scalars(
        select(GraphEdge)
        .where(GraphEdge.id.in_(relevant_edge_ids))
        .order_by(GraphEdge.id)
        .limit(2000)
    ).all() if relevant_edge_ids else []
    for edge in edge_rows:
        relevant_node_ids.update((edge.source_id, edge.target_id))

    node_statement = select(GraphNode).where(GraphNode.id.in_(relevant_node_ids))
    if tenant_id is not None:
        node_statement = node_statement.where(GraphNode.tenant_id == tenant_id)
    node_rows = db.scalars(
        node_statement.order_by(GraphNode.id).limit(limit)
    ).all() if relevant_node_ids else []
    node_map = {node.id: node for node in node_rows}
    node_ids = set(node_map)
    edge_rows = [
        edge for edge in edge_rows
        if edge.source_id in node_ids and edge.target_id in node_ids
    ]
    edge_ids = {edge.id for edge in edge_rows}
    evidence_rows = [
        item for item in evidence_rows
        if item.edge_id in edge_ids or item.node_id in node_ids
    ]
    evidence_by_node = {}
    evidence_by_edge = {}
    for item in evidence_rows:
        evidence = {"page": item.page, "text": item.text, "paper_id": item.paper_id}
        if item.node_id:
            evidence_by_node.setdefault(item.node_id, []).append(evidence)
        if item.edge_id:
            evidence_by_edge.setdefault(item.edge_id, []).append(evidence)

    aliases_statement = select(GraphAlias).where(GraphAlias.node_id.in_(node_map))
    if tenant_id is not None:
        aliases_statement = aliases_statement.where(GraphAlias.tenant_id == tenant_id)
    aliases = db.scalars(aliases_statement).all() if node_map else []
    aliases_by_node = {}
    for alias in aliases:
        aliases_by_node.setdefault(alias.node_id, []).append(alias.alias)

    nodes = [{
        "id": node.id,
        "type": node.entity_type,
        "name": node.canonical_name,
        "normalized_name": node.normalized_name,
        "properties": node.properties,
        "aliases": aliases_by_node.get(node.id, []),
        "evidence": evidence_by_node.get(node.id, []),
        "paper_count": len({
            item["paper_id"] for item in evidence_by_node.get(node.id, [])
        }),
    } for node in node_map.values() if node]
    if tenant_id is not None:
        metadata_rows = db.execute(
            select(Paper.id, Paper.title, Paper.publication_year, Paper.topics)
            .where(Paper.tenant_id == tenant_id)
            .order_by(Paper.created_at.desc())
            .limit(500)
        ).all()
        metadata_topics: dict[str, dict] = {}
        existing_topics = {
            node["name"].casefold()
            for node in nodes
            if node["type"] == "Topic"
        }
        for paper_id, title, year, paper_topics in metadata_rows:
            for topic in paper_topics or []:
                if not isinstance(topic, str) or not topic.strip():
                    continue
                normalized_topic = normalize_name(topic)
                if not normalized_topic or normalized_topic in existing_topics:
                    continue
                item = metadata_topics.setdefault(
                    normalized_topic,
                    {"name": topic.strip(), "papers": {}},
                )
                item["papers"].setdefault(paper_id, (paper_id, title, year))
        ranked_topics = sorted(
            metadata_topics.values(),
            key=lambda item: (-len(item["papers"]), item["name"].casefold()),
        )[:50]
        for index, topic in enumerate(ranked_topics, start=1):
            nodes.append({
                "id": -index,
                "type": "Topic",
                "name": topic["name"],
                "normalized_name": normalize_name(topic["name"]),
                "properties": {"source": "paper metadata"},
                "aliases": [],
                "evidence": [
                    {
                        "page": None,
                        "text": f"{title} ({year or 'year unavailable'})",
                        "paper_id": paper_id,
                    }
                    for paper_id, title, year in list(topic["papers"].values())[:15]
                ],
                "paper_count": len(topic["papers"]),
            })
    edges = [{
        "id": edge.id,
        "source": edge.source_id,
        "target": edge.target_id,
        "type": edge.relation_type,
        "evidence": evidence_by_edge.get(edge.id, []),
    } for edge in edge_rows]
    return {
        "node_count": len(nodes),
        "edge_count": len(edges),
        "nodes": nodes,
        "edges": edges,
    }


def serialize_citation_network(
    db: Session,
    tenant_id: int,
    limit: int = 500,
) -> dict:
    papers = db.scalars(
        select(Paper)
        .where(
            Paper.tenant_id == tenant_id,
            Paper.source == "openalex",
            Paper.source_id.is_not(None),
        )
        .order_by(Paper.cited_by_count.desc(), Paper.id)
        .limit(min(limit, 500))
    ).all()
    paper_by_source_id = {
        paper.source_id.upper(): paper
        for paper in papers
        if paper.source_id
    }
    nodes = [{
        "id": f"paper-{paper.id}",
        "paper_id": paper.id,
        "title": paper.title,
        "year": paper.publication_year,
        "citation_count": paper.cited_by_count,
        "url": paper.landing_url or f"https://openalex.org/{paper.source_id}",
    } for paper in papers]
    edges = []
    for paper in papers:
        for reference in paper.referenced_works or []:
            if not isinstance(reference, str):
                continue
            referenced_id = reference.rstrip("/").rsplit("/", 1)[-1].upper()
            target = paper_by_source_id.get(referenced_id)
            if target is None or target.id == paper.id:
                continue
            edges.append({
                "id": f"citation-{paper.id}-{target.id}",
                "source": f"paper-{paper.id}",
                "target": f"paper-{target.id}",
                "type": "CITES",
            })
            if len(edges) >= 2000:
                break
        if len(edges) >= 2000:
            break
    return {
        "node_count": len(nodes),
        "edge_count": len(edges),
        "nodes": nodes,
        "edges": edges,
    }
