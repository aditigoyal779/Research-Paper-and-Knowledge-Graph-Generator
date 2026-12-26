from functools import lru_cache

from fastembed import TextEmbedding

from app.core.config import settings

QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


@lru_cache(maxsize=1)
def _embedding_model() -> TextEmbedding:
    return TextEmbedding(
        model_name=settings.EMBEDDING_MODEL,
        cache_dir=str(settings.embedding_cache_path),
    )


def embed_texts(texts: list[str], *, query: bool = False) -> list[list[float]]:
    if not texts:
        return []
    inputs = [
        f"{QUERY_PREFIX}{text}" if query else text
        for text in texts
    ]
    vectors = [
        [float(value) for value in vector.tolist()]
        for vector in _embedding_model().embed(inputs, batch_size=32)
    ]
    if any(len(vector) != settings.EMBEDDING_DIMENSIONS for vector in vectors):
        raise ValueError(
            f"Embedding model must produce {settings.EMBEDDING_DIMENSIONS}-dimensional vectors."
        )
    if len(vectors) != len(texts):
        raise RuntimeError("Embedding model returned an unexpected number of vectors.")
    return vectors
