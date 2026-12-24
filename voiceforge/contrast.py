"""Contrast examples: a model's default draft next to what the author really wrote.

Three model steps per example, each with a fresh context:
  brief    reads the real message and states what it says, with none of its wording
  draft    writes the message from the brief alone, with no voice material
  explain  sees both and says in two sentences what the author does differently

The triples go into every compiled target. They are drawn from the bank only,
never from the held-out records, so the evaluation stays clean.
"""
from __future__ import annotations

import math
from pathlib import Path

from . import llm, markers
from .compile import LANG, load_pack
from .records import hash_id, wc

NOUN = {"email": "email", "dm": "direct message", "comment": "comment on a post", "post": "post", "chat": "chat message",
        "xpost": "post on X", "xreply": "reply on X", "dev": "commit message, pull request description or review comment"}


def a(noun: str) -> str:
    return ("an " if noun[:1] in "aeiou" else "a ") + noun


def _fence(text: str) -> str:
    return "~~~text\n" + (text or "").strip() + "\n~~~"


def brief_prompt(ex: dict, register: str, lang: str) -> str:
    noun = NOUN.get(register, "message")
    answered = f"The message it answers:\n\n{_fence(ex['reply_to'])}\n\n" if ex.get("reply_to") else ""
    return (
        f"You will see {a(noun)} written in {LANG.get(lang, lang)}" + (", and the message it answers" if answered else "") + ". "
        f"Write a brief that lets someone else write the same {noun} without seeing it.\n\n"
        "Rules:\n"
        "- Say what the message has to do and list every fact it carries: names, dates, numbers, decisions, asks, commitments.\n"
        "- Say who it is addressed to if the message shows it. A first name is enough.\n"
        "- Plain notes in English, third person (\"the author confirms ...\"), five short lines at most.\n"
        "- Do not reuse the message's wording, greeting, sign-off, punctuation or order of phrases.\n"
        "- Do not describe its tone, length or style.\n"
        "- Output only the brief.\n\n"
        f"{answered}The {noun}:\n\n{_fence(ex['text'])}\n")


def draft_prompt(ex: dict, register: str, lang: str, brief: str, owner: str, prefix: str = "") -> str:
    noun = NOUN.get(register, "message")
    answered = f"The message being answered:\n\n{_fence(ex['reply_to'])}\n\n" if ex.get("reply_to") else ""
    return (
        f"{prefix}Write the {noun} described in the brief below. It is sent by {owner}. Language: {LANG.get(lang, lang)}. "
        f"Output only the text of the {noun}, with nothing before or after it.\n\n"
        f"{answered}Brief:\n\n{brief.strip()}\n")


def explain_prompt(t: dict, register: str) -> str:
    noun = NOUN.get(register, "message")
    seen = ""
    if t["default_markers"]:
        seen = " DEFAULT contains: " + ", ".join(m.replace("_", " ") for m in t["default_markers"]) + "."
    return (
        f"Two versions of the same {noun} follow. DEFAULT was written by an AI assistant from a brief. REAL is what the author sent.\n\n"
        f"Measured: DEFAULT has {t['default_words']} words, REAL has {t['real_words']}.{seen}\n\n"
        "In two short sentences, 40 words at most, say what the author does differently from the default. Name only what can be "
        "seen in the text: length, opening, closing, directness, what is left out, word choice, punctuation, line breaks. "
        "Write \"the author\", present tense. No praise and no judgement words. Do not quote more than three words in a row "
        "from either text. Output only the two sentences, in English.\n\n"
        f"DEFAULT:\n\n{_fence(t['default'])}\n\nREAL:\n\n{_fence(t['real'])}\n")


def measured_why(t: dict) -> str:
    """The explanation used when no model wrote one."""
    parts = [f"The author uses {t['real_words']} words where the default uses {t['default_words']}."]
    if t["default_markers"]:
        parts.append("The default adds " + ", ".join(m.replace("_", " ") for m in t["default_markers"]) + ", which the author does not use.")
    return " ".join(parts)


def load_briefs(pack_dir) -> dict[str, str]:
    p = Path(pack_dir) / "briefs.jsonl"
    return {r["id"]: r["brief"] for r in llm._load(p)}


def briefs(pack_dir, items: list[dict], m: dict, workdir) -> dict[str, str]:
    """items: [{id, register, lang, ex}]. Cached per pack, so a record is briefed once."""
    have = load_briefs(pack_dir)
    todo = [it for it in items if it["id"] not in have]
    if todo:
        jobs = [llm.job(it["id"], brief_prompt(it["ex"], it["register"], it["lang"])) for it in todo]
        out = llm.run(jobs, m, workdir, "brief")
        have.update(out)
        llm.write_jsonl(Path(pack_dir) / "briefs.jsonl", [{"id": k, "brief": v} for k, v in sorted(have.items())])
    return {it["id"]: have[it["id"]] for it in items}


def select(reg: dict, n: int) -> list[dict]:
    """Bank examples that make a clear situation: a reply first, of ordinary length."""
    top = max(120, reg["stats"]["words"]["p90"])
    cand = [e for e in reg["examples"] if 6 <= e["words"] <= top] or [e for e in reg["examples"] if e["words"] >= 3]
    cand.sort(key=lambda e: (0 if e.get("reply_to") else 1, hash_id(e["id"])))
    return cand[:n]


def strength(t: dict) -> float:
    ratio = max(t["default_words"], 1) / max(t["real_words"], 1)
    return round(2 * len(t["default_markers"]) + abs(math.log(ratio)), 3)


def build(pack_dir, cfg: dict, model_name: str, per_group: int | None = None) -> dict:
    pack, m = load_pack(pack_dir), llm.model(cfg, model_name)
    n = int(per_group or pack.get("settings", {}).get("contrast_per_group", 4))
    work = Path(pack_dir) / "work" / "contrast" / m["name"]
    owner = pack["owner"]
    items = [{"id": e["id"], "register": r["register"], "lang": r["lang"], "ex": e, "reg": r} for r in pack["registers"] for e in select(r, n)]
    if not items:
        raise SystemExit("the pack has no examples to build contrast from")
    brief = briefs(pack_dir, items, m, work)
    drafts = llm.run([llm.job(it["id"], draft_prompt(it["ex"], it["register"], it["lang"], brief[it["id"]], owner)) for it in items], m, work, "draft")
    triples = {}
    for it in items:
        real, default = it["ex"]["text"], drafts[it["id"]]
        base = it["reg"]["stats"].get("marker_rates", {})
        triples[it["id"]] = {
            "id": it["id"], "family": m["family"], "model": m.get("model", m["name"]), "reply_to": it["ex"].get("reply_to", ""),
            "brief": brief[it["id"]], "default": default, "real": real, "default_words": wc(default), "real_words": wc(real),
            "default_markers": [x for x in markers.hits(default, it["lang"], "ai", filter_only=True) if base.get(x, 0) == 0],
        }
    why = llm.run([llm.job(it["id"], explain_prompt(triples[it["id"]], it["register"])) for it in items], m, work, "explain")
    counts = {}
    for r in pack["registers"]:
        group = f"{r['register']}.{r['lang']}"
        path = Path(pack_dir) / "registers" / group / "contrast.jsonl"
        mine = [triples[it["id"]] for it in items if it["reg"] is r]
        for t in mine:
            t["why"] = " ".join(why.get(t["id"], "").split()) or measured_why(t)
            t["strength"] = strength(t)
        other = [t for t in llm._load(path) if t.get("family") != m["family"]]
        if mine or other:
            llm.write_jsonl(path, other + sorted(mine, key=lambda t: -t["strength"]))
        counts[group] = len(mine)
    return {"model": m["name"], "family": m["family"], "groups": counts}
