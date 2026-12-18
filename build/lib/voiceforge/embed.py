"""Optional authorship-embedding score. Needs `pip install sentence-transformers` and a style model.

Set in voiceforge.toml:

    [eval]
    embedding = "AnnaWegmann/Style-Embedding"

Voiceforge itself stays free of dependencies. If the library is missing, the
evaluation says so and carries on without the column.
"""
from __future__ import annotations

from functools import lru_cache


@lru_cache(maxsize=2)
def encoder(name: str):
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError:
        return None
    model = SentenceTransformer(name)
    return lambda texts: [list(map(float, v)) for v in model.encode(list(texts), normalize_embeddings=True)]


def _cos(a, b) -> float:
    return sum(x * y for x, y in zip(a, b))


class Scorer:
    """Mean similarity to the three nearest real messages, like the stdlib style score."""

    def __init__(self, encode, bank: list[str]):
        self.encode, self.bank = encode, encode([t for t in bank if t.strip()])

    def score(self, text: str) -> float:
        if not self.bank or not text.strip():
            return 0.0
        v = self.encode([text])[0]
        sims = sorted((_cos(v, b) for b in self.bank), reverse=True)[:3]
        return round(sum(sims) / len(sims), 4)
