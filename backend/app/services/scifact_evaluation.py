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
    / "scifact"
)
CUTOFFS = (1, 5, 10)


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


def _metric_values(
    ranked_ids: list[str],
    relevant_ids: set[str],
) -> dict[str, float]:
    ranks = [
        index
        for index, doc_id in enumerate(ranked_ids, start=1)
        if doc_id in relevant_ids
    ]
    return {
        **{
            f"recall_at_{cutoff}": round(
                len(set(ranked_ids[:cutoff]) & relevant_ids) / len(relevant_ids),
                4,
            )
            for cutoff in CUTOFFS
        },
        **{
            f"precision_at_{cutoff}": round(
                len(set(ranked_ids[:cutoff]) & relevant_ids) / cutoff,
                4,
            )
            for cutoff in CUTOFFS
        },
        "reciprocal_rank_at_10": round(
            1 / ranks[0] if ranks and ranks[0] <= 10 else 0.0,
            4,
        ),
    }


def evaluate_scifact(
    corpus_records: list[dict[str, Any]],
    claims: list[dict[str, Any]],
) -> dict[str, Any]:
    if not corpus_records:
        raise ValueError("The SciFact abstract corpus is empty.")
    if not claims:
        raise ValueError("The SciFact claims split is empty.")

    tokenized_corpus: dict[str, list[str]] = {}
    for row in corpus_records:
        doc_id = str(row.get("doc_id", ""))
        title = row.get("title")
        abstract = row.get("abstract")
        if not doc_id or not isinstance(title, str) or not isinstance(abstract, list):
            raise ValueError("SciFact corpus rows must include doc_id, title, and abstract.")
        if doc_id in tokenized_corpus:
            raise ValueError(f"SciFact corpus contains duplicate document ID {doc_id}.")
        abstract_text = " ".join(item for item in abstract if isinstance(item, str))
        tokenized_corpus[doc_id] = tokenize(f"{title} {abstract_text}")

    total_metrics = Counter()
    label_metrics: dict[str, Counter] = {
        "SUPPORT": Counter(),
        "CONTRADICT": Counter(),
    }
    claims_with_evidence = 0
    claims_without_evidence = 0
    evidence_document_counts: Counter[str] = Counter()
    for claim in claims:
        query = claim.get("claim")
        evidence = claim.get("evidence")
        if not isinstance(query, str) or not isinstance(evidence, dict):
            raise ValueError("SciFact claims must include claim text and an evidence object.")
        relevant_by_label: dict[str, set[str]] = {
            "SUPPORT": set(),
            "CONTRADICT": set(),
        }
        for doc_id, rationales in evidence.items():
            normalized_id = str(doc_id)
            if normalized_id not in tokenized_corpus:
                raise ValueError(
                    f"SciFact claim {claim.get('id')} references missing document {normalized_id}."
                )
            if not isinstance(rationales, list):
                raise ValueError("SciFact evidence rationales must be lists.")
            for rationale in rationales:
                if not isinstance(rationale, dict):
                    raise ValueError("SciFact evidence rationale must be a JSON object.")
                label = rationale.get("label")
                if label not in relevant_by_label:
                    raise ValueError(f"Unknown SciFact evidence label: {label!r}.")
                relevant_by_label[label].add(normalized_id)

        relevant_ids = relevant_by_label["SUPPORT"] | relevant_by_label["CONTRADICT"]
        if not relevant_ids:
            claims_without_evidence += 1
            continue
        claims_with_evidence += 1
        for label, doc_ids in relevant_by_label.items():
            evidence_document_counts[label] += len(doc_ids)

        scores = bm25_scores_from_tokens(tokenized_corpus, query)
        ranked_ids = [
            doc_id
            for doc_id, _ in sorted(scores.items(), key=lambda item: (-item[1], item[0]))
        ]
        metrics = _metric_values(ranked_ids, relevant_ids)
        total_metrics.update(metrics)
        for label, doc_ids in relevant_by_label.items():
            if doc_ids:
                label_metrics[label].update(_metric_values(ranked_ids, doc_ids))
                label_metrics[label]["queries"] += 1

    if not claims_with_evidence:
        raise ValueError("The SciFact claims split contains no evidence-bearing claims.")

    metric_names = [
        *(f"recall_at_{cutoff}" for cutoff in CUTOFFS),
        *(f"precision_at_{cutoff}" for cutoff in CUTOFFS),
        "reciprocal_rank_at_10",
    ]

    def average_metrics(counts: Counter, query_count: int) -> dict[str, float]:
        return {
            name: round(counts[name] / query_count, 4)
            for name in metric_names
        }

    return {
        "dataset": "SciFact",
        "split": "dev",
        "corpus_documents": len(corpus_records),
        "claims_total": len(claims),
        "claims_with_evidence": claims_with_evidence,
        "claims_without_evidence": claims_without_evidence,
        "evidence_documents_by_label": dict(evidence_document_counts),
        "retrieval": {
            "method": "application BM25 keyword scorer",
            "query_count": claims_with_evidence,
            **average_metrics(total_metrics, claims_with_evidence),
        },
        "evidence_recall_at_10_by_label": {
            label: round(
                label_metrics[label]["recall_at_10"] / label_metrics[label]["queries"],
                4,
            )
            if label_metrics[label]["queries"]
            else 0.0
            for label in ("SUPPORT", "CONTRADICT")
        },
        "quality_note": (
            "This benchmark measures the application's lexical BM25 evidence retrieval "
            "on SciFact abstracts only. It does not measure full-text extraction, "
            "embedding/graph ranking, generated-answer quality, or broad scientific accuracy."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate lexical retrieval on SciFact.")
    parser.add_argument(
        "--dataset-dir",
        type=Path,
        default=DEFAULT_DATASET_DIR,
        help="Directory containing corpus.jsonl and claims_dev.jsonl.",
    )
    args = parser.parse_args()
    report = evaluate_scifact(
        _read_jsonl(args.dataset_dir / "corpus.jsonl"),
        _read_jsonl(args.dataset_dir / "claims_dev.jsonl"),
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
