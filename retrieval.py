"""
Lightweight RAG over the FAQ corpus using TF-IDF + cosine similarity.

No external vector DB required. Works offline.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import List, Optional

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

_DATA_DIR = os.path.join(os.path.dirname(__file__), "data")
_FAQ_PATH = os.path.join(_DATA_DIR, "faq.txt")


@dataclass
class RetrievedChunk:
    text: str
    score: float
    section: str


def _load_faq(path: str = _FAQ_PATH) -> List[RetrievedChunk]:
    """Split faq.txt into Q/A chunks, tagged by their '# Section' header."""
    if not os.path.exists(path):
        return []

    with open(path, "r", encoding="utf-8") as f:
        raw = f.read()

    chunks: List[RetrievedChunk] = []
    current_section = "General"
    # Split by blank lines to keep Q+A together
    blocks = re.split(r"\n\s*\n", raw.strip())
    for block in blocks:
        block = block.strip()
        if not block:
            continue
        if block.startswith("#"):
            current_section = block.lstrip("# ").strip() or current_section
            # A section header may be followed by QA in the same block after a newline
            lines = block.split("\n", 1)
            if len(lines) == 2 and lines[1].strip():
                chunks.append(RetrievedChunk(text=lines[1].strip(), score=0.0, section=current_section))
            continue
        chunks.append(RetrievedChunk(text=block, score=0.0, section=current_section))
    return chunks


class FAQRetriever:
    """TF-IDF retriever over FAQ chunks."""

    def __init__(self, faq_path: str = _FAQ_PATH) -> None:
        self.faq_path = faq_path
        self.chunks: List[RetrievedChunk] = _load_faq(faq_path)
        self._vectorizer: Optional[TfidfVectorizer] = None
        self._matrix = None
        self._fit()

    def _fit(self) -> None:
        if not self.chunks:
            return
        self._vectorizer = TfidfVectorizer(
            lowercase=True,
            ngram_range=(1, 2),
            stop_words="english",
            min_df=1,
        )
        self._matrix = self._vectorizer.fit_transform([c.text for c in self.chunks])

    def search(self, query: str, k: int = 3, min_score: float = 0.05) -> List[RetrievedChunk]:
        if not self.chunks or not self._vectorizer or not query.strip():
            return []
        q_vec = self._vectorizer.transform([query])
        sims = cosine_similarity(q_vec, self._matrix).ravel()
        order = sims.argsort()[::-1][:k]
        results: List[RetrievedChunk] = []
        for i in order:
            if sims[i] < min_score:
                continue
            c = self.chunks[i]
            results.append(RetrievedChunk(text=c.text, score=float(sims[i]), section=c.section))
        return results

    def context_block(self, query: str, k: int = 3) -> str:
        hits = self.search(query, k=k)
        if not hits:
            return ""
        lines = []
        for i, h in enumerate(hits, 1):
            lines.append(f"[{i}] ({h.section}, score={h.score:.2f})\n{h.text}")
        return "\n\n".join(lines)


if __name__ == "__main__":
    r = FAQRetriever()
    for q in ["How long does shipping take?", "refund timeline", "reset password"]:
        print(f"\nQ: {q}")
        for hit in r.search(q):
            print(f"  - [{hit.section}] score={hit.score:.2f} :: {hit.text[:80]}...")
