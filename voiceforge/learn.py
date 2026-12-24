"""Learning from edits.

A pair is a draft the skill produced and the text the author kept. Pairs arrive
in a feedback inbox (one JSON line each), written by the MCP server, by the
script inside the skill folder, or by hand. `learn` turns them into two things
the next compile carries: corrected drafts shown as pairs, and rules counted
across pairs. An edited text never enters the example bank, because part of it
was written by a model.
"""
from __future__ import annotations

import json
import os
from collections import Counter
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path

from . import markers, profile
from .records import hash_id, wc


def inbox_path(pack_name: str) -> Path:
    """Where a new pair is written: the folder in VOICEFORGE_INBOX, or ~/.voiceforge/inbox."""
    return Path(os.environ.get("VOICEFORGE_INBOX", "~/.voiceforge/inbox")).expanduser() / f"{pack_name}.jsonl"


def inbox_paths(pack_name: str) -> list[Path]:
    """Every place a pair for this pack may have been written: the default inbox in the home folder, the folder in
    VOICEFORGE_INBOX, and the `inbox` folder of the workspace the command runs in. Learn reads them all."""
    found = [Path("~/.voiceforge/inbox").expanduser() / f"{pack_name}.jsonl", inbox_path(pack_name), Path("inbox") / f"{pack_name}.jsonl"]
    out = []
    for p in found:
        if p.resolve() not in [q.resolve() for q in out]:
            out.append(p)
    return out


def log(path, draft: str, final: str, register: str, lang: str, reply_to: str = "", note: str = "") -> dict:
    row = {"id": hash_id("edit", register, lang, draft, final), "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"),
           "register": register, "lang": lang, "draft": draft.strip(), "final": final.strip(), "reply_to": reply_to.strip()[:300], "note": note.strip()}
    if not row["draft"] or not row["final"]:
        raise ValueError("both the draft and the kept text are needed")
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with open(os.open(p, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600), "a", encoding="utf-8") as fh:      # drafts and sent text: the owner's eyes only
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    return row


def edit_share(draft: str, final: str) -> float:
    """0 when nothing changed, 1 when nothing survived."""
    return round(1 - SequenceMatcher(None, profile.tokens(draft), profile.tokens(final), autojunk=False).ratio(), 3)


def changes(draft: str, final: str, lang: str) -> list[str]:
    out, dw, fw = [], wc(draft), wc(final)
    if fw < 0.7 * dw:
        out.append("shortened")
    elif fw > 1.3 * dw:
        out.append("lengthened")
    do, fo = profile.opener(draft), profile.opener(final)
    if do != fo:
        out.append(f"greeting: {do} -> {fo}")
    ds, fs = profile.signoff(draft).split(" / ")[0], profile.signoff(final).split(" / ")[0]
    if ds.lower() != fs.lower():
        out.append(f"sign-off: {ds} -> {fs}")
    kept = set(markers.hits(final, lang, "ai"))
    out += [f"removed: {m}" for m in markers.hits(draft, lang, "ai") if m not in kept]
    if "!" in draft and "!" not in final:
        out.append("removed exclamation marks")
    bullet = lambda t: any(ln.lstrip()[:2] in ("- ", "* ", "• ") or ln.lstrip()[:2].rstrip(".)").isdigit() for ln in t.split("\n") if ln.strip())
    if bullet(draft) and not bullet(final):
        out.append("removed list formatting")
    if draft[:1].isupper() and final[:1].islower():
        out.append("lower-case start")
    return out


SAY = {"shortened": "The author cuts drafts down. Write shorter than feels complete.", "lengthened": "The author adds to drafts. Do not strip detail the brief carries.",
       "removed exclamation marks": "The author removes exclamation marks.", "removed list formatting": "The author turns lists back into sentences.",
       "lower-case start": "The author starts in lower case."}


def say(rule: str) -> str:
    if rule in SAY:
        return SAY[rule]
    kind, _, rest = rule.partition(": ")
    if kind == "removed":
        return f"The author removes {rest.replace('_', ' ')}."
    a, _, b = rest.partition(" -> ")
    return f"The author changes the {kind} from \"{a}\" to \"{b}\"."


def _grams(text: str) -> set[str]:
    tk = profile.tokens(profile.body_only(text))
    return {" ".join(tk[i:i + n]) for n in (2, 3, 4) for i in range(len(tk) - n + 1) if any(x not in profile.STOP for x in tk[i:i + n])}


def _top(counter: Counter, need: int, limit: int = 8) -> list[dict]:
    out: list[dict] = []
    for phrase, c in sorted(counter.items(), key=lambda kv: (-kv[1], -len(kv[0]))):
        if c < need or len(out) >= limit:
            continue
        if any(phrase in o["phrase"] or o["phrase"] in phrase for o in out):
            continue
        out.append({"phrase": phrase, "count": c})
    return out


def _load(path: Path, bad: list | None = None) -> list[dict]:
    """Rows of a JSON-lines file. A line that is not a JSON object is skipped and counted, because an inbox is filled by hand and by paste."""
    out, lines = [], (path.read_text(encoding="utf-8-sig").splitlines() if path.exists() else [])
    i = 0
    while i < len(lines):
        line = lines[i].strip().replace("\u201c", '"').replace("\u201d", '"') if lines[i].strip()[:1] in ("{", "\u201c") or '\u201c' in lines[i][:3] else lines[i].strip()
        start = i
        i += 1
        if not line or line.startswith("```"):
            continue
        if "{" in line and not line.startswith("{"):
            line = line[line.index("{"):]             # "Here is the line: {...}"
        row = None
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            if line.startswith("{"):                  # an object pasted over several lines: read on to the brace that closes it
                buf = line
                for j in range(i, min(len(lines), i + 40)):
                    buf += "\n" + lines[j]
                    try:
                        row = json.loads(buf, strict=False)
                        i = j + 1
                        break
                    except json.JSONDecodeError:
                        continue
                if row is None:
                    try:
                        row = json.loads(line.replace("\u201c", '"').replace("\u201d", '"'), strict=False)
                    except json.JSONDecodeError:
                        row = None
        if isinstance(row, dict):
            out.append(row)
        elif bad is not None:
            bad.append(f"{path.name} line {start + 1}: {lines[start].strip()[:60]}")
    return out


def learn(pack_dir, inboxes: list, explain=None, min_support: int = 2, keep: int = 20) -> dict:
    """explain(pair) -> two sentences, or None to use the measured changes as the explanation."""
    root = Path(pack_dir)
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    groups = {f"{r['register']}.{r['lang']}" for r in manifest["registers"]}
    edits = {e["id"]: e for e in _load(root / "edits.jsonl")}
    new, bad = 0, []
    for path in inboxes:
        for e in _load(Path(path), bad):
            if not (e.get("draft") and e.get("final") and e.get("register") and e.get("lang")):
                continue
            e.setdefault("id", hash_id("edit", e["register"], e["lang"], e["draft"], e["final"]))
            e.setdefault("ts", "")
            if e["id"] not in edits:
                new += 1
                edits[e["id"]] = e
    rows = sorted(edits.values(), key=lambda e: e["ts"])
    (root / "edits.jsonl").write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in rows), encoding="utf-8")
    learned, skipped = {}, Counter()
    for group in sorted({f"{e['register']}.{e['lang']}" for e in rows}):
        if group not in groups:
            skipped[group] += sum(1 for e in rows if f"{e['register']}.{e['lang']}" == group)
            continue
        lang = group.split(".")[1]
        mine = [e for e in rows if f"{e['register']}.{e['lang']}" == group]
        changed = [e for e in mine if e["draft"].strip() != e["final"].strip()]
        rules, cut, added, corrections = Counter(), Counter(), Counter(), []
        for e in changed:
            labels = changes(e["draft"], e["final"], lang)
            rules.update(labels)
            dg, fg = _grams(e["draft"]), _grams(e["final"])
            cut.update(dg - fg)
            added.update(fg - dg)
            why = (explain(e) if explain else "") or (" ".join(say(x) for x in labels) or "The author rewords the draft.")
            corrections.append({"id": e["id"], "family": "edit", "ts": e["ts"], "reply_to": e.get("reply_to", ""), "default": e["draft"], "real": e["final"],
                                "why": " ".join(why.split()), "strength": edit_share(e["draft"], e["final"])})
        shares = sorted(c["strength"] for c in corrections)
        learned[group] = {
            "pairs": len(mine), "changed": len(changed), "edit_share": shares[len(shares) // 2] if shares else 0.0,
            "rules": [{"rule": r, "text": say(r), "count": c} for r, c in rules.most_common() if c >= min_support][:8],
            "cut": _top(cut, min_support), "added": _top(added, min_support),
        }
        d = root / "registers" / group
        (d / "corrections.jsonl").write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in corrections[-keep:]), encoding="utf-8")
    (root / "learned.json").write_text(json.dumps(learned, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"new": new, "total": len(rows), "groups": learned, "skipped": dict(skipped), "bad_lines": len(bad), "bad": bad}
