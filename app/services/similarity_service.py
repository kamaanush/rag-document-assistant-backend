import numpy as np


def cosine_similarity(vec1, vec2):
    v1 = np.array(vec1)
    v2 = np.array(vec2)

    denominator = np.linalg.norm(v1) * np.linalg.norm(v2)

    if denominator == 0:
        return 0.0

    return float(np.dot(v1, v2) / denominator)


def get_top_k_chunks(query_embedding, chunks, top_k=3):
    scored_chunks = []

    for chunk in chunks:
        if chunk.embedding:
            score = cosine_similarity(query_embedding, chunk.embedding)
            scored_chunks.append({
                "id": chunk.id,
                "document_id": chunk.document_id,
                "chunk_text": chunk.chunk_text,
                "chunk_index": chunk.chunk_index,
                "score": score
            })

    scored_chunks.sort(key=lambda x: x["score"], reverse=True)
    return scored_chunks[:top_k]