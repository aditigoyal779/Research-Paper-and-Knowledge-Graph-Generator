import hashlib
import json
import re
from typing import Any

from neo4j import GraphDatabase

from app.core.config import settings
from app.services.graph_service import normalize_name


class Neo4jGraphStore:
    """Persist the graph in Neo4j while retaining SQL paper/provenance records."""

    def _driver(self):
        if not settings.NEO4J_PASSWORD:
            raise ValueError("NEO4J_PASSWORD must be configured when GRAPH_BACKEND=neo4j.")
        return GraphDatabase.driver(
            settings.NEO4J_URI,
            auth=(settings.NEO4J_USERNAME, settings.NEO4J_PASSWORD),
            connection_timeout=5,
        )

    def check_connectivity(self) -> None:
        with self._driver() as driver:
            driver.verify_connectivity()

    @staticmethod
    def _entity_id(node: dict[str, Any], tenant_id: int) -> str:
        if node["type"] == "Paper":
            return f"paper:{node['properties']['paper_id']}"
        key = (
            f"{tenant_id}:{node['type']}:"
            f"{node.get('normalized_name') or normalize_name(node['name'])}"
        )
        return hashlib.sha256(key.encode("utf-8")).hexdigest()

    def save_paper_graph(self, graph: dict[str, Any]) -> dict[str, Any]:
        tenant_id = int(graph.get("tenant_id", 0))
        node_ids = {
            node["id"]: self._entity_id(node, tenant_id)
            for node in graph["nodes"]
        }
        nodes = [{
            "entity_id": node_ids[node["id"]],
            "type": node["type"],
            "name": node["name"],
            "normalized_name": node.get("normalized_name") or normalize_name(node["name"]),
            "aliases": node.get("aliases") or [],
            "properties_json": json.dumps(node.get("properties") or {}, ensure_ascii=False),
        } for node in graph["nodes"]]
        edges = []
        for edge in graph["edges"]:
            source_id = node_ids[edge["source"]]
            target_id = node_ids[edge["target"]]
            relation_type = edge["type"]
            relation_id = hashlib.sha256(
                f"{source_id}:{relation_type}:{target_id}".encode("utf-8")
            ).hexdigest()
            evidence = [
                {
                    "id": hashlib.sha256(
                        f"{graph['paper_id']}:{item['page']}:{item['text']}".encode("utf-8")
                    ).hexdigest(),
                    "paper_id": graph["paper_id"],
                    "page": item["page"],
                    "text": item["text"],
                }
                for item in edge.get("evidence", [])
            ]
            edges.append({
                "relation_id": relation_id,
                "source_id": source_id,
                "target_id": target_id,
                "relation_type": relation_type,
                "evidence_json": json.dumps(evidence, ensure_ascii=False),
            })

        paper_entity_id = f"paper:{graph['paper_id']}"
        with self._driver() as driver:
            driver.verify_connectivity()
            driver.execute_query(
                "CREATE CONSTRAINT research_entity_id IF NOT EXISTS "
                "FOR (n:ResearchEntity) REQUIRE n.entity_id IS UNIQUE"
            )

            def write_transaction(tx):
                tx.run(
                    "MATCH (p:ResearchEntity {entity_id: $paper_id})-[r:RELATED]-() DELETE r",
                    paper_id=paper_entity_id,
                ).consume()
                tx.run(
                    """
                    UNWIND $nodes AS row
                    MERGE (n:ResearchEntity {entity_id: row.entity_id})
                    SET n.entity_type = row.type,
                        n.name = row.name,
                        n.normalized_name = row.normalized_name,
                        n.aliases = row.aliases,
                        n.properties_json = row.properties_json
                    """,
                    nodes=nodes,
                ).consume()
                tx.run(
                    """
                    UNWIND $edges AS row
                    MATCH (source:ResearchEntity {entity_id: row.source_id})
                    MATCH (target:ResearchEntity {entity_id: row.target_id})
                    MERGE (source)-[r:RELATED {relation_id: row.relation_id}]->(target)
                    SET r.type = row.relation_type
                    SET r.evidence_json = row.evidence_json
                    """,
                    edges=edges,
                ).consume()

            with driver.session() as session:
                session.execute_write(write_transaction)

        result = self.get_paper_graph(graph["paper_id"])
        if "extraction_metadata" in graph:
            result["extraction_metadata"] = graph["extraction_metadata"]
        return result

    def get_paper_graph(self, paper_id: int) -> dict[str, Any]:
        paper_entity_id = f"paper:{paper_id}"
        query = """
        MATCH (paper:ResearchEntity {entity_id: $paper_id})
        OPTIONAL MATCH (paper)-[outgoing:RELATED]->(target:ResearchEntity)
        WITH paper, collect(DISTINCT target) AS outgoing_nodes,
             collect(DISTINCT outgoing) AS outgoing_edges
        OPTIONAL MATCH (source:ResearchEntity)-[incoming:RELATED]->(paper)
        RETURN paper, outgoing_nodes, outgoing_edges,
               collect(DISTINCT source) AS incoming_nodes,
               collect(DISTINCT incoming) AS incoming_edges
        """
        with self._driver() as driver:
            driver.verify_connectivity()
            records, _, _ = driver.execute_query(query, paper_id=paper_entity_id)

        if not records:
            return {
                "paper_id": paper_id,
                "node_count": 0,
                "edge_count": 0,
                "nodes": [],
                "edges": [],
            }

        record = records[0]
        graph_nodes = [record["paper"]]
        graph_nodes.extend(node for node in record["outgoing_nodes"] if node)
        graph_nodes.extend(node for node in record["incoming_nodes"] if node)
        unique_nodes = {node["entity_id"]: node for node in graph_nodes}
        nodes = sorted([{
            "id": node["entity_id"],
            "type": node["entity_type"],
            "name": node["name"],
            "normalized_name": normalize_name(node["name"]),
            "aliases": node.get("aliases") or [],
            "properties": json.loads(node.get("properties_json") or "{}"),
            "evidence": [],
        } for node in unique_nodes.values()], key=lambda node: node["id"])

        graph_edges = [edge for edge in record["outgoing_edges"] if edge]
        graph_edges.extend(edge for edge in record["incoming_edges"] if edge)
        unique_edges = {edge["relation_id"]: edge for edge in graph_edges}
        edges = sorted([{
            "id": edge["relation_id"],
            "source": edge.start_node["entity_id"],
            "target": edge.end_node["entity_id"],
            "type": edge["type"],
            "evidence": [
                {"page": item["page"], "text": item["text"], "paper_id": item["paper_id"]}
                for item in json.loads(edge.get("evidence_json") or "[]")
            ],
        } for edge in unique_edges.values()], key=lambda edge: edge["id"])
        result = {
            "paper_id": paper_id,
            "node_count": len(nodes),
            "edge_count": len(edges),
            "nodes": nodes,
            "edges": edges,
        }
        paper_properties = json.loads(record["paper"].get("properties_json") or "{}")
        if paper_properties.get("extraction_metadata"):
            result["extraction_metadata"] = paper_properties["extraction_metadata"]
        return result

    def get_corpus_graph(
        self,
        limit: int = 500,
        paper_ids: list[int] | None = None,
    ) -> dict[str, Any]:
        if paper_ids is not None and not paper_ids:
            return {"node_count": 0, "edge_count": 0, "nodes": [], "edges": []}
        if paper_ids is not None:
            query = """
            MATCH (paper:ResearchEntity {entity_type: 'Paper'})
            WHERE paper.entity_id IN $paper_entity_ids
            WITH paper ORDER BY paper.entity_id LIMIT $limit
            OPTIONAL MATCH (paper)-[relation:RELATED]-(neighbor:ResearchEntity)
            WITH collect(DISTINCT paper) AS paper_nodes,
                 collect(DISTINCT neighbor) AS neighbors,
                 collect(DISTINCT relation) AS relationships
            RETURN (paper_nodes + neighbors)[..$limit] AS nodes,
                   relationships[..2000] AS relationships
            """
            parameters = {
                "paper_entity_ids": [f"paper:{paper_id}" for paper_id in paper_ids],
                "limit": limit,
            }
        else:
            query = """
        MATCH (node:ResearchEntity)
        WITH node ORDER BY node.entity_type, node.name LIMIT $limit
        WITH collect(node) AS selected_nodes
        CALL (selected_nodes) {
            UNWIND selected_nodes AS selected
            OPTIONAL MATCH (selected)-[relation:RELATED]-(neighbor:ResearchEntity)
            WITH relation, neighbor
            WHERE relation IS NOT NULL
            ORDER BY relation.relation_id
            LIMIT $edge_limit
            RETURN collect(DISTINCT relation) AS relationships,
                   collect(DISTINCT neighbor) AS neighbors
        }
        RETURN selected_nodes + neighbors AS nodes, relationships
        """
            parameters = {"limit": limit, "edge_limit": 2000}
        with self._driver() as driver:
            driver.verify_connectivity()
            records, _, _ = driver.execute_query(query, **parameters)

        if not records:
            return {"node_count": 0, "edge_count": 0, "nodes": [], "edges": []}

        record = records[0]
        unique_nodes = {
            node["entity_id"]: node
            for node in record["nodes"]
            if node is not None
        }
        nodes = sorted([{
            "id": node["entity_id"],
            "type": node["entity_type"],
            "name": node["name"],
            "normalized_name": normalize_name(node["name"]),
            "aliases": node.get("aliases") or [],
            "properties": json.loads(node.get("properties_json") or "{}"),
            "evidence": [],
        } for node in unique_nodes.values()], key=lambda node: node["id"])

        selected_node_ids = set(unique_nodes)
        edges = []
        for edge in record["relationships"]:
            if (
                edge is None
                or edge.start_node["entity_id"] not in selected_node_ids
                or edge.end_node["entity_id"] not in selected_node_ids
            ):
                continue
            edges.append({
                "id": edge["relation_id"],
                "source": edge.start_node["entity_id"],
                "target": edge.end_node["entity_id"],
                "type": edge["type"],
                "evidence": [
                    {"page": item["page"], "text": item["text"], "paper_id": item["paper_id"]}
                    for item in json.loads(edge.get("evidence_json") or "[]")
                ],
            })
        edges.sort(key=lambda edge: edge["id"])
        return {
            "node_count": len(nodes),
            "edge_count": len(edges),
            "nodes": nodes,
            "edges": edges,
        }

    def search_graph_entities(
        self,
        query: str,
        limit: int = 100,
        paper_ids: list[int] | None = None,
    ) -> list[dict[str, Any]]:
        terms = [
            term for term in re.findall(r"[\w]+", query.lower())
            if len(term) > 1
        ]
        if not terms:
            return []
        if paper_ids is not None and not paper_ids:
            return []
        cypher = """
        MATCH (entity:ResearchEntity)
        WHERE entity.entity_type <> 'Paper'
        WITH entity,
             [term IN $terms WHERE term IN split(entity.normalized_name, ' ')
              OR ANY(alias IN coalesce(entity.aliases, [])
                     WHERE term IN split(toLower(alias), ' '))] AS matched_terms
        WHERE size(matched_terms) > 0
        MATCH path=(entity)-[:RELATED*1..2]-(paper:ResearchEntity {entity_type: 'Paper'})
        WHERE $paper_entity_ids IS NULL OR paper.entity_id IN $paper_entity_ids
        RETURN paper.entity_id AS paper_entity_id,
               entity.name AS entity_name,
               size(matched_terms) AS matched_terms,
               [relation IN relationships(path) |
                    {type: relation.type, evidence: relation.evidence_json}] AS relations
        ORDER BY matched_terms DESC, paper_entity_id
        LIMIT $limit
        """
        with self._driver() as driver:
            driver.verify_connectivity()
            records, _, _ = driver.execute_query(
                cypher,
                terms=terms,
                limit=limit,
                paper_entity_ids=(
                    [f"paper:{paper_id}" for paper_id in paper_ids]
                    if paper_ids is not None
                    else None
                ),
            )
        matches = []
        for record in records:
            entity_id = record["paper_entity_id"]
            if not isinstance(entity_id, str) or not entity_id.startswith("paper:"):
                continue
            evidence = []
            for relation in record["relations"]:
                for item in json.loads(relation.get("evidence") or "[]"):
                    evidence.append({
                        "relation": relation.get("type"),
                        "page": item.get("page"),
                        "text": item.get("text"),
                    })
            matches.append({
                "paper_id": int(entity_id.split(":", 1)[1]),
                "entity": record["entity_name"],
                "matched_terms": record["matched_terms"],
                "evidence": evidence,
            })
        return matches
