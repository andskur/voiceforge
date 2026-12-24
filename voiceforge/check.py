"""Check a draft against the person's measured baseline. Reports, never rewrites."""
from __future__ import annotations

import re

from . import markers, profile
from .records import detect_lang, wc


def _longest_run(a: list[str], b: list[str]) -> int:
    best, prev = 0, [0] * (len(b) + 1)
    for x in a:
        cur = [0] * (len(b) + 1)
        for j, y in enumerate(b, 1):
            if x == y:
                cur[j] = prev[j - 1] + 1
                best = max(best, cur[j])
        prev = cur
    return best


def check(text: str, st: dict, examples: list[dict] | None = None) -> dict:
    lang, hard, soft = st["lang"], [], []
    m, target, base = profile.text_metrics(text, st.get("learned")), profile.length_target(st), st.get("marker_rates", {})
    for mid in markers.hits(text, lang, "ai", filter_only=True):
        if base.get(mid, 0) == 0:
            hard.append(f"AI marker absent from the author's own writing: {mid} ({markers.by_id(mid)['note']})")
    if m["words"] > target["cap"]:
        hard.append(f"too long: {m['words']} words, the usual top is about {target['max']}")
    if m["words"] > 6 and detect_lang(text) != lang:
        hard.append(f"not in {lang}")
    body = profile.tokens(profile.body_only(text))
    for ex in examples or []:
        if _longest_run(body, profile.tokens(profile.body_only(ex["text"]))) >= 12:
            hard.append("copies a full sentence from one of the examples")
            break
    if m["words"] >= 40:
        draft_rates = markers.rates([text], lang)
        for mid in ("participial_tail", "nominalization", "worth_noting", "stock_closer"):
            if mid in draft_rates and draft_rates[mid] > 2 * base.get(mid, 0) + 15:
                soft.append(f"{mid}: {draft_rates[mid]} per 1,000 words against the author's {base.get(mid, 0)}")
    for name in st.get("never_typed", []):
        if re.search(profile.HABITS[name], text):
            soft.append(f"{name}: the author never types one in this register")
    if st["n"] >= 15:
        if m["opener"].lower() not in {o["form"].lower() for o in st["openers"]}:
            soft.append(f"greeting {m['opener']!r} is not a form the author uses")
        mine = {o["form"].split(" / ")[0].lower() for o in st["signoffs"]}
        if m["signoff"].split(" / ")[0].lower() not in mine:
            soft.append(f"sign-off {m['signoff']!r} is not a form the author uses")
    if m["sentence_len_p50"] > st["sentence_len"]["p90"] and wc(text) > 25:
        soft.append(f"sentences run long: median {m['sentence_len_p50']} words against the author's {st['sentence_len']['p50']}")
    return {"hard": hard, "soft": soft, "metrics": m}
