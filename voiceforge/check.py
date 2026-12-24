"""Check a draft against the person's measured baseline. Reports, never rewrites."""
from __future__ import annotations

import re

from . import markers, profile
from .records import detect_lang, wc


def _run(a: list[str], b: list[str]) -> tuple[int, str]:
    """The longest stretch of words that a and b share, and the words themselves."""
    best, end, prev = 0, 0, [0] * (len(b) + 1)
    for i, x in enumerate(a, 1):
        cur = [0] * (len(b) + 1)
        for j, y in enumerate(b, 1):
            if x == y:
                cur[j] = prev[j - 1] + 1
                if cur[j] > best:
                    best, end = cur[j], i
        prev = cur
    return best, " ".join(a[end - best:end])


def _longest_run(a: list[str], b: list[str]) -> int:
    return _run(a, b)[0]


def check(text: str, st: dict, examples: list[dict] | None = None) -> dict:
    lang, hard, soft = st["lang"], [], []
    m, target, base = profile.text_metrics(text, st.get("learned")), profile.length_target(st), st.get("marker_rates", {})
    for mid in markers.hits(text, lang, "ai", filter_only=True):
        if base.get(mid, 0) == 0:
            hard.append(f"AI marker absent from the author's own writing: {mid} ({markers.by_id(mid)['note']})")
    if m["words"] > target["cap"]:
        hard.append(f"too long: {m['words']} words. The author's messages here usually end by {target['max']} words and the limit is {target['cap']}")
    if m["words"] > 6 and detect_lang(text) != lang:
        hard.append(f"not in the language of this register ({lang}): the draft reads as {detect_lang(text)}")
    body = profile.tokens(profile.body_only(text, st.get("learned")))
    runs = sorted((_run(body, profile.tokens(profile.body_only(ex["text"], st.get("learned")))) for ex in examples or []), reverse=True)
    copied = [r for r in runs if r[0] >= 12]
    # A sentence the author uses in several messages is the author's own stock wording. One long stretch from a single example is a copy.
    if len(copied) == 1 and (copied[0][0] >= 20 or copied[0][0] >= 0.8 * max(1, len(body))):
        hard.append(f"copies {copied[0][0]} words in a row from one of the examples: \"{copied[0][1][:90]}\"")
    elif len(copied) == 1:
        soft.append(f"shares {copied[0][0]} words in a row with one of the examples: \"{copied[0][1][:90]}\"")
    formal, informal = profile.address(text, lang)
    a = st.get("address") or {}
    if lang in profile.ADDRESS and a.get("formal", 0) + a.get("informal", 0) >= 5:
        f, i = profile.ADDRESS[lang][2:]
        if informal and not a["informal"]:
            hard.append(f"addresses the reader informally ({i}): the author only uses {f} in this register")
        if formal and not a["formal"]:
            hard.append(f"addresses the reader formally ({f}): the author only uses {i} in this register")
    if st["n"] >= 30 and m["words"] >= 4:
        first = re.search(r"[^\W\d_]", profile.body_only(text, st.get("learned")) or text)
        if first and st.get("starts_lowercase", 50) >= 85 and first.group(0).isupper():
            soft.append(f"starts with a capital letter: the author starts in lower case in {st['starts_lowercase']}% of messages")
        if first and st.get("starts_lowercase", 50) <= 3 and first.group(0).islower() and m["opener"] == profile.NO_GREETING:
            soft.append("starts in lower case: the author does not")
        if lang == "en" and st.get("lowercase_i", 0) >= 5 and not st.get("uppercase_i") and re.search(r"(?<![A-Za-z'])I(?=[\s,.'’!?]|$)", text):
            soft.append("a capital \"I\": the author types a lowercase \"i\"")
        if lang == "en" and st.get("contractions_per_100w", 0) >= 1.5 and m["words"] >= 15 and re.search(r"(?i)\b(cannot|do not|does not|did not|will not|I will|I am|I have|it is|that is|we will|we are)\b", text) and not re.search(r"[a-z]['’](s|re|ll|ve|d|t|m)\b", text, re.I):
            soft.append("no contractions: the author uses them")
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
