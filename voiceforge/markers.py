"""The marker base: what is known about AI tells and human tells, with evidence.

A marker is never an absolute ban. Rates are measured on the person's own text and a
draft is compared against that baseline. Only markers with "filter": true are used to
set text aside while building the corpus.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

_FLAGS = {"i": re.I, "m": re.M, "s": re.S}


REQUIRED = ("id", "kind", "level", "lang", "evidence", "source", "note", "last_verified")
KINDS, LEVELS = ("ai", "human"), ("lexical", "structural", "discourse", "formatting", "register")
EVIDENCE = ("corpus", "reader study", "vendor", "anecdote")
_path: str | None = None


def use(path: str | None) -> None:
    """Read the marker base from another file, for example a checkout of the standalone marker repository."""
    global _path
    _path = path or None
    load.cache_clear()


@lru_cache(maxsize=1)
def load() -> dict:
    import os
    path = _path or os.environ.get("VOICEFORGE_MARKERS")
    raw = Path(path or Path(__file__).parent / "data" / "markers.json").read_text(encoding="utf-8")
    data = json.loads(raw)
    for m in data["markers"]:
        if m.get("pattern"):
            flags = 0
            for ch in m.get("flags", ""):
                flags |= _FLAGS.get(ch, 0)
            try:
                m["_re"] = re.compile(m["pattern"], flags)
            except re.error:
                pass                                   # validate() reports it; a broken entry must not stop everything else
    return data


def validate(data: dict | None = None) -> list[str]:
    """Problems in a marker base, as plain sentences. Empty means valid."""
    data, out, seen = data or load(), [], set()
    for key in ("version", "updated", "markers"):
        if key not in data:
            out.append(f"top level: '{key}' is missing")
    for i, m in enumerate(data.get("markers", [])):
        name = m.get("id", f"entry {i}")
        out += [f"{name}: '{k}' is missing" for k in REQUIRED if not m.get(k)]
        if name in seen:
            out.append(f"{name}: id is used twice")
        seen.add(name)
        if m.get("kind") not in KINDS:
            out.append(f"{name}: kind must be one of {', '.join(KINDS)}")
        if m.get("level") not in LEVELS:
            out.append(f"{name}: level must be one of {', '.join(LEVELS)}")
        if m.get("evidence") not in EVIDENCE:
            out.append(f"{name}: evidence must be one of {', '.join(EVIDENCE)}")
        if not m.get("pattern") and not m.get("metric"):
            out.append(f"{name}: needs a pattern or a metric")
        if m.get("pattern"):
            try:
                re.compile(m["pattern"])
            except re.error as e:
                out.append(f"{name}: pattern does not compile ({e})")
        if m.get("filter") and m.get("kind") != "ai":
            out.append(f"{name}: only AI markers can be used as a filter")
    for d in data.get("dropped", []):
        if not (d.get("id") and d.get("dropped_in") and d.get("reason")):
            out.append(f"dropped entry {d.get('id', '?')}: needs id, dropped_in and reason")
    return out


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
