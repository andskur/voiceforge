"""Evaluation on the held-out records.

For every held-out message the model writes the same message again from a brief:
once with no voice material (the default arm) and once per compiled target. Each
draft and the real message are then measured the same way, so every number has
two anchors: the author's own text and the model's default.

Arms: real, default, then generic | grok-bot | claude | installed.
"installed" sends no skill text and asks the model to use the voice skill it
already has. It is the way to test a Grok Bot or any assistant with no API.
"""
from __future__ import annotations

import json
import sys
import re
from collections import Counter
from datetime import date
from pathlib import Path

from . import check as checker, embed, learn, llm, markers
from .compile import LANG, REGISTER, load_pack, render, skill_name, system_text
from .contrast import NOUN, _fence, brief_prompt, briefs, draft_prompt, load_briefs
from .records import hash_id, wc
from .style import Scorer

TARGETS = ("generic", "grok-bot", "claude", "chatgpt", "card", "api", "installed")
LABEL = {"real": "real text", "default": "default, no voice material", "installed": "installed skill"}


def judge_prompt(refs: list[str], a: str, b: str, register: str) -> str:
    noun = NOUN.get(register, "message")
    shown = "\n\n".join(f"[{i}]\n{_fence(t)}" for i, t in enumerate(refs, 1))
    return (
        f"Here are {len(refs)} {noun}s written by one person:\n\n{shown}\n\n"
        "Below are two more texts, A and B. They say the same thing. One was written by the same person. "
        "The other was written by an AI assistant from a brief.\n\n"
        f"A:\n{_fence(a)}\n\nB:\n{_fence(b)}\n\n"
        "Which one was written by the person? Answer with a single letter, A or B.\n")


def pick(answer: str) -> str | None:
    """The letter a judge chose, or None when the answer does not commit to one. Tolerates a sentence around the letter."""
    text = (answer or "").strip()
    bare = text.strip("*`'\"().: \n")
    if bare in ("A", "B"):
        return bare
    m = re.search(r"(?:answer|choice|pick|written by the person)\W{0,12}(?:is|was|:)?\W{0,6}\b([AB])\b", text, re.I) or re.match(r"^\W*([AB])\b(?!\s+(?:is|was|sounds|reads|has|uses|and)\b)", text)
    return m.group(1).upper() if m else None


def _draft_first(arm: str, item_id: str) -> bool:
    return int(hash_id("order", arm, item_id), 16) % 2 == 0


def _items(pack: dict, limit: int) -> list[dict]:
    out = []
    for reg in pack["registers"]:
        for ex in [e for e in reg["heldout"] if e["text"].strip()][:limit]:
            out.append({"id": ex["id"], "register": reg["register"], "lang": reg["lang"], "group": f"{reg['register']}.{reg['lang']}", "ex": ex, "reg": reg})
    return out


def _leaks(pack: dict, items: list[dict], rendered: dict) -> list[str]:
    texts = [t for files in rendered.values() for t in files.values()]
    return [it["id"] for it in items if wc(it["ex"]["text"]) >= 8 and any(it["ex"]["text"].strip() in t for t in texts)]


def _agg(rows: list[dict]) -> dict:
    n = len(rows)
    if not n:
        return {"n": 0}
    ratios = sorted(r["ratio"] for r in rows)
    return {
        "n": n,
        "hard_share": round(100 * sum(1 for r in rows if r["hard"]) / n),
        "soft_mean": round(sum(len(r["soft"]) for r in rows) / n, 2),
        "length_ratio": ratios[n // 2],
        "style": round(sum(r["style"] for r in rows) / n, 3),
        "same_words": round(100 * sum(r["same"] for r in rows) / n),
        "classed_real": (lambda c: round(100 * sum(c) / len(c)) if c else None)([r["classed"] for r in rows if r["classed"] is not None]),
        "embedding": (lambda e: round(sum(e) / len(e), 3) if e else None)([r["embed"] for r in rows if r.get("embed") is not None]),
    }


def _gap(rows: dict[str, dict[str, dict]], arm: str, key: str = "style") -> int | None:
    """Share of the distance from default to real that the arm covers, on the records all three have."""
    ids = set(rows.get(arm, {})) & set(rows.get("default", {})) & set(rows.get("real", {}))
    ids = {i for i in ids if all(rows[a][i].get(key) is not None for a in (arm, "default", "real"))}
    if not ids:
        return None
    mean = lambda a: sum(rows[a][i][key] for i in ids) / len(ids)
    real, base = mean("real"), mean("default")
    if real - base < 0.02:
        return None
    return round(100 * (mean(arm) - base) / (real - base))


def _table(header: list[str], lines: list[list]) -> str:
    out = ["| " + " | ".join(header) + " |", "| " + " | ".join("---" for _ in header) + " |"]
    return "\n".join(out + ["| " + " | ".join("" if c is None else str(c) for c in ln) + " |" for ln in lines])


def run(pack_dir, cfg: dict, model_name: str, targets: list[str], judge_name: str | None = None, run_name: str | None = None,
        limit: int = 10, baseline_from: str | None = None, baseline: bool = True, dry_run: bool = False) -> dict:
    pack, m = load_pack(pack_dir), llm.model(cfg, model_name)
    for t in targets:
        if t not in TARGETS:
            raise SystemExit(f"unknown target {t!r} (use {', '.join(TARGETS)})")
    judge = llm.model(cfg, judge_name) if judge_name else None
    root = Path(pack_dir)
    run_name = run_name or f"{date.today():%Y%m%d}-{m['name']}"
    work = root / "eval" / run_name
    items = _items(pack, limit)
    if not items:
        raise SystemExit("the pack has no held-out records; packs need at least 10 kept records in a register to hold one out")
    rendered, owner = render(pack), pack["owner"]
    leaked = _leaks(pack, items, rendered)
    if leaked:
        # A held-out message that can be read in the skill would be copied, not written. It is left out of this run.
        print(f"{len(leaked)} held-out messages are left out of this run, because their text can also be read in the compiled skill "
              f"(ids: {', '.join(leaked[:8])}{'...' if len(leaked) > 8 else ''}). Run pack and compile again to hold out others.", file=sys.stderr)
        items = [it for it in items if it["id"] not in set(leaked)]
        if not items:
            raise SystemExit("no held-out message is left to evaluate. Run pack and compile again, then eval.")
    arms = (["default"] if baseline and not baseline_from else []) + list(targets)

    def system(arm: str, it: dict) -> str:
        return "" if arm in ("default", "installed") else system_text(pack, arm, it["register"], it["lang"], rendered)

    def draft_jobs(brief: dict[str, str]) -> list[dict]:
        prefix = f"Use your voice skill {skill_name(pack)} for this.\n\n"
        return [llm.job(f"{arm}|{it['id']}", draft_prompt(it["ex"], it["register"], it["lang"], brief[it["id"]], owner, prefix if arm == "installed" else ""),
                        system(arm, it), arm=arm) for arm in arms for it in items]

    if dry_run:
        have = load_briefs(pack_dir)
        todo = [llm.job(it["id"], brief_prompt(it["ex"], it["register"], it["lang"])) for it in items if it["id"] not in have]
        d = draft_jobs({it["id"]: have.get(it["id"], "x" * 200) for it in items})
        (bn, bc), (dn, dc) = llm.size(todo), llm.size(d)
        jn = (len(targets) + (1 if baseline or baseline_from else 0)) * len(items) if judge else 0
        return {"dry_run": True, "items": len(items), "arms": arms, "calls": {"brief": bn, "draft": dn, "judge": jn},
                "characters_sent": {"brief": bc, "draft": dc}, "run": str(work)}

    brief = briefs(pack_dir, items, m, work)
    out = llm.run(draft_jobs(brief), m, work, "draft")
    drafts: dict[str, dict[str, str]] = {"real": {it["id"]: it["ex"]["text"] for it in items}}
    for arm in arms:
        drafts[arm] = {it["id"]: out[f"{arm}|{it['id']}"] for it in items}
    if baseline_from:
        prev = llm._load(root / "eval" / baseline_from / "drafts.jsonl")
        drafts["default"] = {r["id"]: r["text"] for r in prev if r["arm"] == "default" and r["id"] in drafts["real"]}
        if not drafts["default"]:
            raise SystemExit(f"eval/{baseline_from}/drafts.jsonl has no default drafts for these records")
    order = ["real"] + (["default"] if "default" in drafts else []) + list(targets)
    by_id = {it["id"]: it for it in items}
    llm.write_jsonl(work / "drafts.jsonl", [{"arm": arm, "id": i, "group": by_id[i]["group"], "text": t} for arm in order for i, t in drafts[arm].items()])

    scorers = {f"{r['register']}.{r['lang']}": Scorer([e["text"] for e in r["examples"]]) for r in pack["registers"]}
    emb_name, embedders, notes = (cfg.get("eval") or {}).get("embedding"), {}, []
    if emb_name:
        encode = embed.encoder(emb_name)
        if encode:
            embedders = {f"{r['register']}.{r['lang']}": embed.Scorer(encode, [e["text"] for e in r["examples"]]) for r in pack["registers"]}
        else:
            notes.append("The embedding score was asked for but the sentence-transformers library is not installed, so the column is missing.")
    rows: dict[str, dict[str, dict]] = {}
    for arm in order:
        rows[arm] = {}
        for i, text in drafts[arm].items():
            it = by_id[i]
            g, res = it["group"], checker.check(text, it["reg"]["stats"], it["reg"]["examples"])
            near_real = scorers[g].score(text)
            others = [t for j, t in drafts.get("default", {}).items() if j != i and by_id[j]["group"] == g]
            near_default = scorers[g].against(text, others)
            rows[arm][i] = {"group": g, "words": wc(text), "ratio": round(wc(text) / max(1, it["ex"]["words"]), 2),
                            "hard": res["hard"], "soft": res["soft"], "style": near_real,
                            "same": round(1 - learn.edit_share(text, it["ex"]["text"]), 3),
                            "classed": None if near_default is None else near_real > near_default,
                            "embed": embedders[g].score(text) if embedders else None}

    def marker_distance(arm: str, group: str | None) -> float | None:
        """How far the arm's marker rates sit from the author's own, summed over AI markers, per 1,000 words."""
        total, weight = 0.0, 0
        for reg in pack["registers"]:
            g = f"{reg['register']}.{reg['lang']}"
            texts = [t for i, t in drafts[arm].items() if by_id[i]["group"] == g]
            if (group and g != group) or sum(wc(x) for x in texts) < 60:       # rates per 1,000 words mean nothing on a few words
                continue
            base, mine = reg["stats"].get("marker_rates", {}), markers.rates(texts, reg["lang"])
            ai = [m["id"] for m in markers.load()["markers"] if m["kind"] == "ai" and m["id"] in mine]
            total += len(texts) * sum(abs(mine[k] - base.get(k, 0)) for k in ai)
            weight += len(texts)
        return round(total / weight, 1) if weight else None

    picks: dict[str, dict[str, bool | None]] = {}
    if judge:
        jobs = []
        for arm in order[1:]:
            for i, text in drafts[arm].items():
                it = by_id[i]
                refs = [e["text"] for e in sorted(it["reg"]["examples"], key=lambda e: hash_id(i, e["id"])) if e["words"] >= 3][:3]
                a, b = (text, it["ex"]["text"]) if _draft_first(arm, i) else (it["ex"]["text"], text)
                jobs.append(llm.job(f"judge|{arm}|{i}", judge_prompt(refs, a, b, it["register"]), arm=arm))
        answers = llm.run(jobs, judge, work, "judge")
        for arm in order[1:]:
            picks[arm] = {}
            for i in drafts[arm]:
                letter = pick(answers.get(f"judge|{arm}|{i}", ""))
                picks[arm][i] = None if not letter else (letter == "A") == _draft_first(arm, i)

    def summary(arm: str, group: str | None = None) -> dict:
        sel = {i: r for i, r in rows[arm].items() if group is None or r["group"] == group}
        s = _agg(list(sel.values()))
        s["marker_distance"] = marker_distance(arm, group)
        if arm not in ("real", "default") and "default" in rows:
            scoped = {a: {i: r for i, r in rows[a].items() if group is None or r["group"] == group} for a in rows}
            s["gap_closed"] = _gap(scoped, arm)
            s["embedding_gap"] = _gap(scoped, arm, "embed") if embedders else None
        if arm in picks:
            decided = [v for i, v in picks[arm].items() if i in sel and v is not None]
            s["judged"] = len(decided)
            s["taken_for_author"] = round(100 * sum(decided) / len(decided)) if decided else None
        return s

    groups = sorted({it["group"] for it in items})
    result = {
        "pack": pack["name"], "pack_created": pack.get("created"), "voiceforge": pack.get("voiceforge"), "run": run_name,
        "model": m.get("model", m["name"]), "judge": (judge.get("model", judge["name"]) if judge else None), "date": date.today().isoformat(),
        "records": len(items), "embedding": emb_name if embedders else None, "notes": notes, "arms": {arm: summary(arm) for arm in order},
        "groups": {g: {arm: summary(arm, g) for arm in order} for g in groups},
        "failures": {arm: Counter(re.split(r"[:(]", h)[0].strip() if not h.startswith("AI marker") else h.split(": ")[1].split(" (")[0]
                                  for r in rows[arm].values() for h in r["hard"]).most_common(5) for arm in order},
    }
    (work / "results.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    (work / "results.md").write_text(_report(result, order, bool(judge)), encoding="utf-8")
    (work / "rows.jsonl").write_text("".join(json.dumps({"arm": a, "id": i, **r}, ensure_ascii=False) + "\n" for a in order for i, r in rows[a].items()), encoding="utf-8")
    shown = next((a for a in targets), None)
    if shown:
        _blind(work, shown, items, drafts)
    result["path"] = str(work)
    return result


def _cells(arm: str, s: dict, judged: bool, embedded: bool = False) -> list:
    name, extra = LABEL.get(arm, arm), int(judged) + int(embedded)
    if not s.get("n"):
        return [name, 0] + [None] * (9 + extra)
    pct = lambda v: "n/a" if v is None else f"{v}%"
    gap = "100%" if arm == "real" else "0%" if arm == "default" else pct(s.get("gap_closed"))
    cells = [name, s["n"], f"{s['hard_share']}%", s["soft_mean"], f"{s['length_ratio']}x", f"{s['same_words']}%",
             "n/a" if s.get("marker_distance") is None else s["marker_distance"], s["style"], gap, pct(s.get("classed_real"))]
    if embedded:
        egap = "" if arm in ("real", "default") else f" ({pct(s.get('embedding_gap'))})"
        cells.append("n/a" if s.get("embedding") is None else f"{s['embedding']}{egap}")
    if judged:
        cells.append("" if arm == "real" else "n/a" if s.get("taken_for_author") is None else f"{s['taken_for_author']}% of {s['judged']}")
    return cells


def gate(new: dict, old: dict) -> list[str]:
    """What got worse since an earlier run, as plain sentences. Empty means no regression."""
    out = []
    for arm, s in new["arms"].items():
        o = old.get("arms", {}).get(arm)
        if arm in ("real", "default") or not o or not s.get("n") or not o.get("n"):
            continue
        if s["hard_share"] > o["hard_share"] + 5:
            out.append(f"{arm}: hard fails went from {o['hard_share']}% to {s['hard_share']}%")
        for key, label, slack in (("gap_closed", "gap closed", 10), ("classed_real", "classed as real", 10), ("taken_for_author", "taken for the author", 10)):
            a, b = s.get(key), o.get(key)
            if a is not None and b is not None and a < b - slack:
                out.append(f"{arm}: {label} went from {b}% to {a}%")
        if s.get("marker_distance") is not None and o.get("marker_distance") is not None and s["marker_distance"] > o["marker_distance"] * 1.25 + 2:
            out.append(f"{arm}: marker distance went from {o['marker_distance']} to {s['marker_distance']}")
    return out


def _report(res: dict, order: list[str], judged: bool) -> str:
    embedded = bool(res.get("embedding"))
    head = ["Arm", "Drafts", "Hard fails", "Soft flags per draft", "Length against real", "Same words as real", "Marker distance", "Style score", "Gap closed",
            "Classed as real"] + (["Embedding score (gap closed)"] if embedded else []) + (["Taken for the author"] if judged else [])
    out = [
        f"# Evaluation of {res['pack']}, {res['date']}", "",
        f"- Model: {res['model']}" + (f". Judge: {res['judge']}" if res["judge"] else ". No judge."),
        f"- Pack built {res['pack_created']} with voiceforge {res['voiceforge']}. Run: {res['run']}.",
        f"- {res['records']} held-out messages. None of them is in the skill.", "",
        _table(head, [_cells(arm, res["arms"][arm], judged, embedded) for arm in order]), "",
        "# By register", "",
    ]
    for g, arms in res["groups"].items():
        reg, lang = g.split(".")
        out += [f"## {REGISTER.get(reg, reg)}, {LANG.get(lang, lang)}", "", _table(head, [_cells(arm, arms[arm], judged, embedded) for arm in order]), ""]
    out += ["# Most common hard fails", ""]
    for arm in order:
        if res["failures"][arm]:
            out.append(f"- {LABEL.get(arm, arm)}: " + ", ".join(f"{k.replace('_', ' ')} ({n})" for k, n in res["failures"][arm]))
    if not any(res["failures"].values()):
        out.append("None.")
    notes = [
        "Hard fails: share of drafts with at least one hard problem from `voiceforge check` (an AI marker the author never uses, too long, wrong language, a sentence copied from an example). The real text row shows how often the check is wrong about the author's own writing.",
        "Length against real: median of draft words divided by the words of the real message.",
        "Same words as real: how much of the draft's wording matches the real message, word for word. The content comes from the same brief, so this is about phrasing. It should rise with a skill, and nobody reaches 100%.",
        "Marker distance: how far the AI marker rates of the drafts sit from the author's own rates, per 1,000 words. Lower is closer.",
        "Style score: closeness to the nearest real messages in the bank, 0 to 1, with topic words masked. Read it only against the real text and default rows.",
        "Gap closed: how far the arm moved the style score from the default row to the real text row. \"n/a\" means the score did not separate real text from default drafts here, so it says nothing for this row.",
        "Classed as real: share of drafts that sit closer to the author's real messages than to the default drafts of other messages in the same register. The real text row should be near 100% and the default row near 0%.",
    ]
    if embedded:
        notes.append(f"Embedding score: the same closeness measure computed with the style embedding model {res['embedding']}, with the share of the default-to-real gap in brackets.")
    notes += res.get("notes", [])
    if judged:
        notes.append("Taken for the author: how often the judge model, shown three real messages and a pair, picked the draft over the real message. 50% means it could not tell. The default row shows whether the judge can tell at all; if that row is near 50%, ignore the column.")
    small = [g for g, arms in res["groups"].items() if arms["real"]["n"] < 8]
    if small:
        notes.append("Small samples: " + ", ".join(small) + " have fewer than 8 held-out messages. Treat their rows as a hint.")
    return "\n".join(out + ["", "# How to read this", ""] + [f"- {n}" for n in notes]) + "\n"


def _blind(work: Path, arm: str, items: list[dict], drafts: dict) -> None:
    """A sheet for a person who knows the author: which of the two is real?"""
    lines = [f"# Blind test, {LABEL.get(arm, arm)}", "",
             "Each pair says the same thing. One was written by the author, the other by a model. Mark the one you think is real, "
             "then compare with blind-key.json.", ""]
    key = {}
    for n, it in enumerate(items, 1):
        draft, real = drafts[arm][it["id"]], it["ex"]["text"]
        first = _draft_first("blind", it["id"])
        a, b = (draft, real) if first else (real, draft)
        ctx = f"In reply to:\n\n{_fence(it['ex']['reply_to'])}\n\n" if it["ex"].get("reply_to") else ""
        lines += [f"## Pair {n}", "", f"{ctx}A:\n\n{_fence(a)}\n\nB:\n\n{_fence(b)}", ""]
        key[str(n)] = {"real": "B" if first else "A", "id": it["id"], "group": it["group"]}
    (work / "blind.md").write_text("\n".join(lines), encoding="utf-8")
    (work / "blind-key.json").write_text(json.dumps(key, indent=1), encoding="utf-8")
