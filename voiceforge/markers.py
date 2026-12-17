"""The marker base: what is known about AI tells and human tells, with evidence.

A marker is never an absolute ban. Rates are measured on the person's own text and a
draft is compared against that baseline. Only markers with "filter": true are used to
set text aside while building the corpus.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from importlib import resources

_FLAGS = {"i": re.I, "m": re.M, "s": re.S}


@lru_cache(maxsize=1)
def load() -> dict:
    data = json.loads(resources.files("voiceforge").joinpath("data/markers.json").read_text(encoding="utf-8"))
    for m in data["markers"]:
        if m.get("pattern"):
            flags = 0
            for ch in m.get("flags", ""):
                flags |= _FLAGS.get(ch, 0)
            m["_re"] = re.compile(m["pattern"], flags)
    return data


def applies(marker: dict, lang: str) -> bool:
    return marker["lang"] in ("any", lang)


def hits(text: str, lang: str, kind: str = "ai", filter_only: bool = False) -> list[str]:
    """Ids of pattern markers of this kind found in the text."""
    out = []
    for m in load()["markers"]:
        if m["kind"] != kind or "_re" not in m or not applies(m, lang):
            continue
        if filter_only and not m.get("filter"):
            continue
        if m["_re"].search(text or ""):
            out.append(m["id"])
    return out


def rates(texts: list[str], lang: str) -> dict[str, float]:
    """Occurrences per 1,000 words for every pattern marker that applies to the language."""
    words = sum(len(t.split()) for t in texts) or 1
    out = {}
    for m in load()["markers"]:
        if "_re" in m and applies(m, lang):
            n = sum(len(m["_re"].findall(t)) for t in texts)
            out[m["id"]] = round(1000 * n / words, 2)
    return out


def by_id(marker_id: str) -> dict:
    return next(m for m in load()["markers"] if m["id"] == marker_id)
