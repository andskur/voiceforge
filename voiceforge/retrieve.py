"""Pick the real messages closest to a situation, with no model.

Words are weighted by how rare they are in the bank, and compared with both what
the author wrote and what the author was answering. A little of the score is
kept for variety, so five near-identical messages do not fill the answer.
"""
from __future__ import annotations

import math
from collections import Counter

from .profile import STOP, tokens


def _bag(text: str) -> Counter:
    return Counter(t for t in tokens(text) if len(t) > 2 and t not in STOP)


class Bank:
    def __init__(self, examples: list[dict]):
        self.examples = examples
        self.bags = [(_bag(e.get("reply_to", "")), _bag(e["text"])) for e in examples]
        df = Counter(w for a, b in self.bags for w in set(a) | set(b))
        n = max(1, len(examples))
        self.idf = {w: math.log(1 + n / c) for w, c in df.items()}

    def _sim(self, q: Counter, bag: Counter) -> float:
        if not q or not bag:
            return 0.0
        dot = sum(self.idf.get(w, 0.0) ** 2 * min(c, bag[w]) for w, c in q.items() if w in bag)
        norm = math.sqrt(sum(self.idf.get(w, 1.0) ** 2 for w in q)) * math.sqrt(sum(self.idf.get(w, 1.0) ** 2 for w in bag))
        return dot / norm if norm else 0.0

    def nearest(self, situation: str, k: int = 5) -> list[dict]:
        """The k closest examples. With an empty situation, the first k of the bank."""
        q = _bag(situation)
        if not q:
            return self.examples[:k]
        scored = sorted(((max(self._sim(q, a), 0.8 * self._sim(q, b)), i) for i, (a, b) in enumerate(self.bags)), reverse=True)
        picked: list[int] = []
        for score, i in scored:
            if len(picked) >= k:
                break
            text = self.bags[i][1]
            if any(text and sum((text & self.bags[j][1]).values()) / max(1, sum((text | self.bags[j][1]).values())) > 0.8 for j in picked):
                continue
            picked.append(i)
        rest = [i for _, i in scored if i not in picked]
        return [self.examples[i] for i in (picked + rest)[:k]]
