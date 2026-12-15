
from functools import lru_cache

import numpy as np
from sentence_transformers import SentenceTransformer


MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"


@lru_cache(maxsize=1)
def get_embedding_model():
    print("Loading Sentence Transformer model...")
    return SentenceTransformer(MODEL_NAME)


def generate_embeddings(texts: list[str]) -> np.ndarray:
    if not texts:
        return np.empty((0, 384), dtype=np.float32)

    model = get_embedding_model()

    embeddings = model.encode(
        texts,
        convert_to_numpy=True,
        normalize_embeddings=True,
        show_progress_bar=False
    )

    return np.asarray(embeddings, dtype=np.float32)


def calculate_similarity(
    chunk_embeddings: np.ndarray,
    topic_embeddings: np.ndarray
) -> np.ndarray:

    if len(chunk_embeddings) == 0 or len(topic_embeddings) == 0:
        return np.empty(
            (len(chunk_embeddings), len(topic_embeddings)),
            dtype=np.float32
        )

    return np.matmul(
        chunk_embeddings,
        topic_embeddings.T
    )
