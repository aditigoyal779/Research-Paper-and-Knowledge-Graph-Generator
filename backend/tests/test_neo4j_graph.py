import json

from app.core.config import settings
from app.services.neo4j_graph import Neo4jGraphStore


class FakeResult:
    def consume(self):
        return None


class FakeTransaction:
    def __init__(self, calls):
        self.calls = calls

    def run(self, query, **parameters):
        self.calls.append((query, parameters))
        return FakeResult()


class FakeSession:
    def __init__(self, calls):
        self.calls = calls

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None

    def execute_write(self, callback):
        return callback(FakeTransaction(self.calls))


class FakeDriver:
    def __init__(self):
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None

    def verify_connectivity(self):
        return None

    def execute_query(self, query, **parameters):
        self.calls.append((query, parameters))
        return [], None, None

    def session(self):
        return FakeSession(self.calls)


def test_neo4j_graph_write_serializes_properties_and_evidence(monkeypatch):
    fake_driver = FakeDriver()
    monkeypatch.setattr(settings, "NEO4J_PASSWORD", "test-password")
    monkeypatch.setattr(
        "app.services.neo4j_graph.GraphDatabase.driver",
        lambda *args, **kwargs: fake_driver,
    )
    graph = {
        "paper_id": 17,
        "node_count": 2,
        "edge_count": 1,
        "nodes": [
            {
                "id": 1,
                "type": "Paper",
                "name": "Graph paper",
                "normalized_name": "paper 17",
                "aliases": [],
                "properties": {"paper_id": 17, "sha256": "abc"},
            },
            {
                "id": 2,
                "type": "Dataset",
                "name": "SQuAD",
                "normalized_name": "squad",
                "aliases": ["SQuAD Dataset"],
                "properties": {},
            },
        ],
        "edges": [{
            "id": 1,
            "source": 1,
            "target": 2,
            "type": "USES_DATASET",
            "evidence": [{"page": 3, "text": "We evaluate on SQuAD."}],
        }],
    }

    result = Neo4jGraphStore().save_paper_graph(graph)

    assert result["node_count"] == 0
    node_call = next(call for call in fake_driver.calls if "UNWIND $nodes" in call[0])
    node_row = node_call[1]["nodes"][0]
    assert json.loads(node_row["properties_json"])["paper_id"] == 17
    edge_call = next(call for call in fake_driver.calls if "UNWIND $edges" in call[0])
    evidence = json.loads(edge_call[1]["edges"][0]["evidence_json"])
    assert evidence[0]["page"] == 3
    assert evidence[0]["paper_id"] == 17


def test_neo4j_entity_ids_are_tenant_scoped():
    dataset = {
        "type": "Dataset",
        "name": "Shared Dataset",
        "normalized_name": "shared dataset",
    }
    assert Neo4jGraphStore._entity_id(dataset, tenant_id=1) != (
        Neo4jGraphStore._entity_id(dataset, tenant_id=2)
    )
