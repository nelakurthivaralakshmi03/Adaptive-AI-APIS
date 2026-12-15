
import re


def split_into_chunks(
    extracted_pages: list,
    chunk_size: int = 700,
    overlap: int = 100
) -> list:

    if overlap >= chunk_size:
        raise ValueError("Overlap must be smaller than chunk_size.")

    chunks = []
    chunk_number = 1

    for page in extracted_pages:
        page_text = page.get("text", "").strip()

        if not page_text:
            continue

        words = re.findall(r"\S+", page_text)

        if not words:
            continue

        start = 0

        while start < len(words):
            end = min(start + chunk_size, len(words))

            chunk_text = " ".join(words[start:end]).strip()

            if len(chunk_text) >= 50:
                chunks.append({
                    "chunk_number": chunk_number,
                    "chunk_text": chunk_text,
                    "page_start": page["page_number"],
                    "page_end": page["page_number"]
                })

                chunk_number += 1

            if end >= len(words):
                break

            start = end - overlap

    return chunks
