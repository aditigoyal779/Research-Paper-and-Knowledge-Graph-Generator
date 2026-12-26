# Evaluation Plan (to be finalized after pilot annotation)

| Component | Baselines | Metrics |
|---|---|---|
| Entity extraction | SciBERT / rules / LLM-assisted | Precision, recall, F1 |
| Relation extraction | rules vs schema-constrained LLM | Precision, recall, F1 |
| Entity resolution | string baseline vs embedding-assisted | Pairwise F1, duplicate rate |
| Retrieval | BM25 vs vector vs hybrid | Recall@K, MRR, nDCG |
| QA | vector RAG vs GraphRAG | Faithfulness, relevance, citation precision |
| Gap hypotheses | retrieval-only baseline vs graph-assisted | Expert-rated usefulness and novelty |

Targets are provisional engineering goals, not achieved results. Create a manually reviewed evaluation set and publish its annotation protocol before reporting performance.
