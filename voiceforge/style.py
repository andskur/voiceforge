"""A style score with no model behind it.

Each text becomes a stream of tokens where the author's most frequent words and
all punctuation are kept as typed, and every other word is replaced by its shape
(capital or not, has a digit, short, medium or long). What the text is about
mostly disappears; function words, punctuation, casing, line breaks and rhythm
stay. The score of a text is how close it is to the nearest real messages of the
author, from 0 to 1.

It is a rough instrument. It is only meaningful next to its two anchors: the
score of the author's own held-out messages and the score of default drafts.
"""
from __future__ import annotations

import math
import re
from collections import Counter

TOK = re.compile(r"\n+|https?:\S+|[^\W_]+(?:['’][^\W_]+)*|[^\w\s]")


def vocab(texts: list[str], k: int = 150) -> set[str]:
    c = Counter(t.lower() for text in texts for t in TOK.findall(text) if t[0].isalnum() and not t.startswith("http"))
    return {w for w, n in c.most_common(k) if n >= 2}


def _shape(w: str) -> str:
    size = "1" if len(w) <= 3 else "2" if len(w) <= 6 else "3"
    return ("A" if w[0].isupper() else "a") + ("9" if any(ch.isdigit() for ch in w) else "") + size


def stream(text: str, keep: set[str]) -> list[str]:
    out = ["<s>"]
    for t in TOK.findall((text or "").strip()):
        if t[0] == "\n":
            out.append("<p>" if len(t) > 1 else "<n>")
        elif t.startswith("http"):
            out.append("<url>")
        elif t[0].isalnum():
            out.append(t if t.lower() in keep else _shape(t))
        else:
            out.append(t)
    return out + ["</s>"]


def vector(text: str, keep: set[str]) -> dict[str, float]:
    s = stream(text, keep)
    c = Counter(s[1:-1])
    c.update(a + " " + b for a, b in zip(s, s[1:]))
    v = {k: math.sqrt(n) for k, n in c.items()}
    norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
    return {k: x / norm for k, x in v.items()}


def cosine(a: dict, b: dict) -> float:
    if len(a) > len(b):
        a, b = b, a
    return sum(x * b.get(k, 0.0) for k, x in a.items())


class Scorer:
    """Built once per register and language from the author's bank of real messages."""

    def __init__(self, texts: list[str], nearest: int = 3):
        self.keep = vocab(texts)
        self.bank = [vector(t, self.keep) for t in texts if t.strip()]
        self.nearest = nearest

    def score(self, text: str) -> float:
        if not self.bank or not (text or "").strip():
            return 0.0
        v = vector(text, self.keep)
        sims = sorted((cosine(v, b) for b in self.bank), reverse=True)[: self.nearest]
        return round(sum(sims) / len(sims), 4)

    def against(self, text: str, others: list[str]) -> float | None:
        """The same score, measured against another set of texts with this scorer's vocabulary."""
        vs = [vector(o, self.keep) for o in others if o.strip()]
        if not vs or not (text or "").strip():
            return None
        v = vector(text, self.keep)
        sims = sorted((cosine(v, b) for b in vs), reverse=True)[: self.nearest]
        return round(sum(sims) / len(sims), 4)
