
import os
import faiss
import numpy as np


def create_faiss_index(
    embeddings: np.ndarray,
    vector_ids: list[int],
    output_path: str
):
    if len(embeddings) == 0:
        raise ValueError("No embeddings provided.")

    if len(embeddings) != len(vector_ids):
        raise ValueError(
            "Embedding count and vector ID count do not match."
        )

    vectors = np.asarray(embeddings, dtype=np.float32)
    ids = np.asarray(vector_ids, dtype=np.int64)

    if vectors.ndim != 2:
        raise ValueError("Embeddings must be a 2D array.")

    index = faiss.IndexIDMap2(
        faiss.IndexFlatIP(vectors.shape[1])
    )

    index.add_with_ids(vectors, ids)

    directory = os.path.dirname(output_path)

    if directory:
        os.makedirs(directory, exist_ok=True)

    faiss.write_index(index, output_path)


def load_faiss_index(index_path: str):
    if not os.path.exists(index_path):
        raise FileNotFoundError(
            f"FAISS index not found: {index_path}"
        )

    return faiss.read_index(index_path)
