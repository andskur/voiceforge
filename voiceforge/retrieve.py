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


def recipient_note(recipients: dict, recipient: str) -> str:
    """One line on how the author writes to this recipient, or an empty string. `recipient` is an email address,
    bare or as `Name <address>`. The line gives counts, so thin evidence reads as thin."""
    import hashlib
    import re
    found = re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", recipient or "")
    addr = found.group(0).lower() if found else ""
    if not addr or not recipients:
        return ""

    def form(f: dict) -> str:
        n = f.get("n", 0)
        o = "with no greeting" if f["opener"].startswith("(") else f'with "{f["opener"]}"'
        s = "with no sign-off" if f["signoff"].startswith("(") else f'with "{f["signoff"]}" (a slash is a line break)'
        return f"most often opens {o} ({f.get('opener_n', n)} of {n}) and closes {s} ({f.get('signoff_n', n)} of {n})"

    def advice(f: dict) -> str:
        n = max(1, f.get("n", 1))
        settled = min(f.get("opener_n", n), f.get("signoff_n", n)) * 2 >= n
        return "Prefer those forms unless the message calls for another." if settled else "No form is settled with them, so go by the register's usual forms and the message itself."

    hit = recipients.get("people", {}).get(hashlib.sha1(addr.encode("utf-8")).hexdigest()[:12])
    if hit:
        return f"To this recipient ({hit['n']} earlier messages) the author {form(hit)}. {advice(hit)}"
    kind = recipients.get("kinds", {}).get(addr.split("@")[-1])
    if kind:
        return f"To people at {addr.split('@')[-1]} ({kind['n']} earlier messages) the author {form(kind)}. {advice(kind)}"
    return ""
