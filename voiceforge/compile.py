"""Compile a voice pack into targets.

claude        skill folder with reference files and helper scripts, plus the zip
grok-bot      one SKILL.md with everything inline
generic       the same text as a plain system prompt
chatgpt       custom instructions, project instructions and a knowledge file
card          a compact card for character-limited instruction fields
instructions  short blocks for AGENTS.md, CLAUDE.md, GEMINI.md, Cursor rules and Copilot instructions
api           a system prompt plus few-shot message arrays
"""
from __future__ import annotations

import copy
import json
import re
import zipfile
from pathlib import Path

from . import __version__, markers, profile

REGISTER = {
    "email": "Email", "dm": "Direct messages (LinkedIn, Telegram, Slack and similar)", "comment": "Comments on posts",
    "post": "Posts", "chat": "Chat messages and quick notes to assistants or teammates",
    "xpost": "X posts", "xreply": "X replies", "dev": "Commit messages, pull request descriptions, review comments and issues",
}
SHORT = {"email": "Email", "dm": "DM", "comment": "Comment", "post": "Post", "chat": "Chat", "xpost": "X post", "xreply": "X reply", "dev": "Dev"}
LANG = {"en": "English", "ru": "Russian", "nl": "Dutch", "de": "German"}


def _rows(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()] if path.exists() else []


NOTES: list[str] = []      # things the person compiling should know, printed by the command line


def load_pack(pack_dir) -> dict:
    root = Path(pack_dir)
    if not (root / "manifest.json").exists():
        raise SystemExit(f"no voice pack at {root}: manifest.json is missing. Run `voiceforge pack` first, or check the path.")
    pack = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    learned = json.loads((root / "learned.json").read_text(encoding="utf-8")) if (root / "learned.json").exists() else {}
    for reg in pack["registers"]:
        group = f"{reg['register']}.{reg['lang']}"
        d = root / "registers" / group
        reg["stats"] = json.loads((d / "stats.json").read_text(encoding="utf-8"))
        reg["profile"] = (d / "profile.md").read_text(encoding="utf-8").strip()
        reg["examples"] = _rows(d / "examples.jsonl")
        reg["heldout"] = _rows(d / "heldout.jsonl")
        ids = {e["id"] for e in reg["examples"]}
        reg["contrast"] = [t for t in _rows(d / "contrast.jsonl") if t["id"] in ids]   # a re-pack can move a record out of the bank
        reg["corrections"] = _rows(d / "corrections.jsonl")
        reg["learned"] = learned.get(group, {})
        reg["moves"] = (d / "moves.md").read_text(encoding="utf-8").strip() if (d / "moves.md").exists() else ""
        reg["recipients"] = json.loads((d / "recipients.json").read_text(encoding="utf-8")) if (d / "recipients.json").exists() else {}
    return pack


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "voice"


def skill_name(pack: dict) -> str:
    return "voice-" + _slug(pack["name"])


# ---------------------------------------------------------------- scrubbing for the portable build and the card

_CAL = set("monday tuesday wednesday thursday friday saturday sunday january february march april may june july august september "
           "october november december i i'm i'll i've i'd".split())


def scrub(text: str) -> str:
    """Remove what identifies other people: addresses, links, numbers, names. A heuristic, not a guarantee."""
    t = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", "{email}", text or "")
    t = re.sub(r"https?://\S+|www\.\S+", "{link}", t)
    t = re.sub(r"\+?\d[\d\s().-]{6,}\d", "{number}", t)
    t = re.sub(r"\b\d{3,}\b", "{number}", t)
    lines, form = t.split("\n"), profile.opener(t)
    if form != profile.NO_GREETING and "{name}" in form:      # the greeting line: keep the greeting, drop the name
        first = next(i for i, ln in enumerate(lines) if ln.strip())
        lines[first] = form
    t = "\n".join(lines)
    return re.sub(r"(?<=[a-zа-яё,;:]\s)([A-ZА-ЯЁ][\w'’-]+)", lambda m: m.group(1) if m.group(1).lower() in _CAL else "{name}", t)


def portable(pack: dict) -> dict:
    """A copy of the pack that can leave the machine: examples scrubbed, other people's text removed."""
    out = copy.deepcopy(pack)
    owner = out["owner"]
    keep = lambda s: scrub(s.replace(owner, "\x00")).replace("\x00", owner)
    for reg in out["registers"]:
        for e in reg["examples"]:
            e["text"], e["reply_to"] = keep(e["text"]), ""
        for t in reg["contrast"] + reg["corrections"]:
            t["real"], t["default"], t["reply_to"] = keep(t["real"]), keep(t["default"]), ""
    return out


# ---------------------------------------------------------------- blocks

def _example(ex: dict, i: int) -> str:
    head = f"### Example {i} ({ex.get('date', '')}, {ex['words']} words)\n\n"
    ctx = ("In reply to:\n\n~~~text\n" + ex["reply_to"].strip() + "\n~~~\n\n") if ex.get("reply_to") else ""
    return head + ctx + "The author wrote:\n\n~~~text\n" + ex["text"].strip() + "\n~~~\n"


def _never(reg: dict) -> list[str]:
    rates = reg["stats"].get("marker_rates", {})
    return [m["id"].replace("_", " ") for m in markers.load()["markers"]
            if m["kind"] == "ai" and m.get("filter") and m.get("pattern") and rates.get(m["id"], 1) == 0 and m["id"] != "pasted_subject_line"]


def _marker_lines(reg: dict) -> str:
    rates, out = reg["stats"].get("marker_rates", {}), []
    for m in markers.load()["markers"]:
        if m["kind"] != "ai" or m["id"] not in rates or "pattern" not in m or m["id"] == "pasted_subject_line":
            continue
        rate, label = rates[m["id"]], m["id"].replace("_", " ")
        if rate == 0:
            rule = "never appears in the author's writing, so never use it" if m.get("filter") else "absent from the author's writing, avoid it"
        else:
            rule = f"the author's own rate is {rate} per 1,000 words, stay at or under it"
        out.append(f"- {label}: {rule}. {m['note']}")
    return "\n".join(out)


def _marker_short(reg: dict) -> str:
    """The same judgement in three lines, for targets with a character budget. The notes are given once in the glossary."""
    rates, never, avoid, own = reg["stats"].get("marker_rates", {}), [], [], []
    for m in markers.load()["markers"]:
        if m["kind"] != "ai" or m["id"] not in rates or "pattern" not in m or m["id"] == "pasted_subject_line":
            continue
        label = m["id"].replace("_", " ")
        if rates[m["id"]] == 0:
            (never if m.get("filter") else avoid).append(label)
        else:
            own.append(f"{label} {rates[m['id']]}")
    out = (["- Never, absent from the author's writing: " + ", ".join(never) + "."] if never else []) + \
          (["- Avoid, absent from the author's writing: " + ", ".join(avoid) + "."] if avoid else []) + \
          (["- Stay at or under the author's own rate per 1,000 words: " + ", ".join(own) + "."] if own else [])
    return "\n".join(out)


def _glossary(pack: dict) -> str:
    used = {k for r in pack["registers"] for k in r["stats"].get("marker_rates", {})}
    lines = [f"- {m['id'].replace('_', ' ')}: {m['note']}" for m in markers.load()["markers"]
             if m["kind"] == "ai" and m["id"] in used and "pattern" in m and m["id"] != "pasted_subject_line"]
    return "# AI markers\n\nWhat each marker named in the registers means.\n\n" + "\n".join(lines) + "\n\n"


def recipient_note(recipients: dict, recipient: str) -> str:
    """One line on how the author writes to this recipient, or an empty string. `recipient` is an email address."""
    from .records import hash_id
    addr = (recipient or "").strip().lower()
    if not addr or not recipients:
        return ""
    form = lambda f: f"opens with \"{f['opener']}\" and closes with \"{f['signoff']}\""
    hit = recipients.get("people", {}).get(hash_id(addr))
    if hit:
        return f"To this recipient ({hit['n']} earlier messages) the author {form(hit)}. Use those forms."
    kind = recipients.get("kinds", {}).get(addr.split("@")[-1])
    if kind:
        return f"To addresses at {addr.split('@')[-1]} ({kind['n']} earlier messages) the author {form(kind)}. Use those forms."
    return ""


FAMILY = {"claude": "claude", "grok-bot": "grok"}


def _contrast(reg: dict, family: str | None, limit: int | None) -> list[dict]:
    """One pair per record: the one made by the model family the target runs on when there is one, else any."""
    best: dict[str, tuple] = {}
    for t in reg.get("contrast", []):
        own = bool(family) and str(t.get("family", "")).startswith(family)
        if t["id"] not in best or (own and not best[t["id"]][0]):
            best[t["id"]] = (own, t)
    out = [t for _, t in sorted(best.values(), key=lambda x: (not x[0], -x[1].get("strength", 0)))]
    return out if limit is None else out[:limit]


def _triple(t: dict, i: int, corrected: bool = False) -> str:
    ctx = ("In reply to:\n\n~~~text\n" + t["reply_to"].strip() + "\n~~~\n\n") if t.get("reply_to") else ""
    first, second = ("Earlier draft from this skill:", "The author changed it to:") if corrected else ("Default draft. Do not write like this:", "The author wrote:")
    return (f"### {'Correction' if corrected else 'Contrast'} {i}\n\n" + ctx + first + "\n\n~~~text\n" + t["default"].strip() + "\n~~~\n\n"
            + second + "\n\n~~~text\n" + t["real"].strip() + "\n~~~\n\n" + "Difference: " + t["why"].strip() + "\n")


def _learned(reg: dict) -> list[str]:
    L = reg.get("learned") or {}
    if not L.get("changed"):
        return []
    out = [f"Learned from the author's edits ({L['pairs']} drafts logged, {L['changed']} changed):", ""]
    out += [f"- {r['text']} ({r['count']} of {L['changed']} edited drafts)" for r in L.get("rules", [])]
    if L.get("cut"):
        out.append("- Cut from drafts more than once: " + ", ".join(f'"{c["phrase"]}"' for c in L["cut"]) + ".")
    if L.get("added"):
        out.append("- Added by the author more than once: " + ", ".join(f'"{c["phrase"]}"' for c in L["added"]) + ".")
    return out + [""] if len(out) > 2 else []


def _register_block(reg: dict, limit: int | None, family: str | None = None, pair_limit: int | None = None, examples: bool = True, compact: bool = False) -> str:
    title = f"{REGISTER.get(reg['register'], reg['register'])}, {LANG.get(reg['lang'], reg['lang'])}"
    fixes = list(reversed(reg.get("corrections", [])))                      # newest first
    fixes = fixes if pair_limit is None else fixes[:pair_limit]
    triples = _contrast(reg, family, None if pair_limit is None else max(0, pair_limit - len(fixes)))
    shown = {t["id"] for t in triples}
    bank = [e for e in reg["examples"] if e["id"] not in shown]
    bank = bank if limit is None else bank[:limit]
    out = [f"## {title}", "", "Measured profile:", "", reg["profile"], ""]
    if reg.get("moves"):
        out += ["How the author makes common moves:", "", reg["moves"], ""]
    out += ["AI markers, judged against the author's own writing:", "", _marker_short(reg) if compact else _marker_lines(reg), ""] + _learned(reg)
    if fixes:
        out += [f"Corrected drafts ({len(fixes)}). Each pair is a draft this skill produced and what the author changed it to. Write like the second.", "",
                "\n".join(_triple(t, i, True) for i, t in enumerate(fixes, 1))]
    if triples:
        out += [f"Default against real ({len(triples)}). Each pair is the same message twice: first what an assistant writes by default, "
                "then what the author sent. Write like the second.", "", "\n".join(_triple(t, i) for i, t in enumerate(triples, 1))]
    if examples:
        out += [f"Real messages ({len(bank)}). Imitate how they are written, never what they say.", "",
                "\n".join(_example(e, i) for i, e in enumerate(bank, 1))]
    return "\n".join(out)


def _house(pack: dict) -> str:
    rules = pack.get("rules") or {}
    lines = [f"- Always: {x}" for x in rules.get("always", [])] + [f"- Never: {x}" for x in rules.get("never", [])]
    if rules.get("keep"):
        lines.append("- Keep as typed, never correct or replace: " + ", ".join(f'"{x}"' for x in rules["keep"]) + ".")
    return ("## House rules\n\nSet by the author. They win over everything measured below.\n\n" + "\n".join(lines) + "\n\n") if lines else ""


LEARN_SCRIPT = ("If you can run scripts, save the draft and the kept text to two files and run `python scripts/voice.py log --register <register> "
                "--lang <language> --draft-file <file> --final-file <file>`. If you cannot, print the JSON line described next.")
LEARN_JSON = ('Print one line of JSON and nothing else: {"register": "...", "lang": "...", "draft": "...", "final": "...", "reply_to": "..."}. '
              "It goes into the feedback inbox of the voice pack.")
CHECK_SCRIPT = " If you can run scripts, also run `python scripts/voice.py check --register <register> --lang <language> <file>` on the draft and fix hard findings once."


def _core(pack: dict, where: str, scripts: bool = False) -> str:
    owner = pack["owner"]
    first = owner.split()[0]
    house, check_more = _house(pack), (CHECK_SCRIPT if scripts else "")
    learn_how = (LEARN_SCRIPT + " " + LEARN_JSON) if scripts else LEARN_JSON
    return f"""# Writing as {owner}

This skill makes short text read as {first} typed it: email, direct messages, comments, posts and chat. It works from {first}'s real messages and from numbers measured on them. It is not a style guide to interpret. Imitate the examples.

## Pick the mode

- **Draft**: {first} asks for a reply, a message, a comment or a post.
- **Correct**: {first} gives text written by hand and asks to fix or clean it.
- **Check**: {first} asks whether a text sounds right, or asks what reads as AI.
- **Learn**: {first} shows the version that was really sent after a draft from this skill.

If it is unclear which one is wanted, ask one short question.

## Draft

1. Pick the register (email, direct message, comment, post, chat) and the language. The language is the language of the message being answered, or the one {first} asks for.
2. {where}
3. Write the text the way the real messages in that register are written. Match length, greeting, sign-off, line breaks, rhythm, punctuation and word choice. Reuse the repeated phrases where they fit.
4. Keep the texture. Small non-native habits visible in the examples (a dropped article, short plain sentences, the author's own word order, a lowercase "i") are features. Do not polish them away.
5. Take facts, names, dates, numbers and commitments only from the thread and from what {first} said in this conversation. Never from the examples. Do not invent availability, prices, decisions or promises. If the reply needs a decision only {first} can make, ask one question first.
6. Stay inside the length range of the measured profile. If unsure, go shorter. No preamble, no recap of the other person's message, no offer of further help unless the examples do it.
7. Plain text only. No markdown, no bullet lists and no headings unless the examples in that register use them.
8. Before showing the draft, run the Check list on it and fix what fails.{check_more}
9. Once {first} has edited a draft, do not rewrite it. From then on only Correct mode applies, and only if asked.

If there is no register section for the language or kind of text asked for, say so, then write from the closest register and keep the measured length range.

## Correct

{first} wrote the text. Fix spelling, typos and clear grammar errors, and nothing else.

- Do not rephrase, reorder, shorten, lengthen or change word choice.
- Do not fix the habits listed in the measured profile or visible across the examples. They are the author's own.
- Do not add a greeting, a sign-off or punctuation the author did not type, beyond what an error fix needs.
- Return the corrected text, then one line listing each change.

## Check

Compare the text with the measured profile of its register and report, as a short list:

- length against the usual range
- greeting and sign-off against the forms the author uses
- sentence length against the author's median, and whether short sentences are missing
- every AI marker from the register's marker list that appears, quoted
- anything a reader who knows {first} would not expect, with the reason

Report only. Do not rewrite unless asked.

## Learn

Record the pair so the next build of this skill learns from it. {learn_how}

Do not comment on the edit and do not rewrite the kept text.

{house}## What this skill does not decide

Whether a message is sent, posted or left as a draft is outside this skill. It only governs how the text is written.
"""


def _frontmatter(pack: dict) -> str:
    owner, name = pack["owner"], "voice-" + _slug(pack["name"])
    desc = (f"Write, correct or check short text in {owner}'s own voice: email, direct messages, comments, posts and chat. "
            f"Built from {owner.split()[0]}'s real messages and measured habits. Use whenever drafting, replying, rewriting or "
            f"reviewing anything {owner.split()[0]} will send or post under that name, in any language the registers cover.")
    return f"---\nname: {name}\ndescription: {json.dumps(desc, ensure_ascii=False)}\n---\n\n"      # quoted: the text has colons


def _inline(pack: dict, where: str, family: str | None, budget: int | None = None, overhead: int = 0) -> str:
    """One file with everything, filled up to the character budget register by register.
    Every register starts with one real message. Then, as long as the budget holds: one pair each
    (a corrected draft before a default-against-real pair), more real messages, more pairs, the rest."""
    settings = pack.get("settings", {})
    limit, pairs = max(1, int(settings.get("inline_examples", 10))), int(settings.get("inline_contrast", 2))
    budget, core, glossary = int(budget or settings.get("inline_budget", 30000)), _core(pack, where), _glossary(pack)
    regs, left_out = list(pack["registers"]), []
    fixed = overhead + len(core) + 1 + len(glossary) + len("# Registers\n\n")
    size = lambda rs: fixed + sum(len(_register_block(r, 1, family, 0, compact=True)) + 2 for r in rs)
    while len(regs) > 1 and size(regs) + (120 if left_out else 0) > budget:
        # Too many registers for the budget even at one example each: the smallest register goes, and the file says so.
        smallest = min(regs, key=lambda r: r.get("stats", {}).get("n", 0))
        regs.remove(smallest)
        left_out.append(f"{smallest['register']}.{smallest['lang']}")
    tail = ""
    if left_out:
        tail = "\nRegisters left out of this file to fit its size limit: " + ", ".join(sorted(left_out)) + ". For those, write the way the closest register above does.\n"
        note = f"{len(left_out)} of {len(pack['registers'])} registers do not fit a single file of {budget:,} characters and were left out: {', '.join(sorted(left_out))}. Raise inline_budget in voiceforge.toml and pack again, or use the skill folder, which holds them all"
        if note not in NOTES:
            NOTES.append(note)
    fixed += len(tail)
    alloc = [[1, 0] for _ in regs]
    block = lambda i: _register_block(regs[i], alloc[i][0], family, alloc[i][1], compact=True)
    blocks = [block(i) for i in range(len(regs))]
    total = fixed + sum(len(x) + 2 for x in blocks)
    steps = [(1, 1)] + [(0, n) for n in range(2, min(4, limit) + 1)] + [(1, k) for k in range(2, pairs + 1)] + [(0, n) for n in range(5, limit + 1)]
    for dim, value in steps if pairs > 0 else [s for s in steps if s[0] == 0]:
        for i in range(len(regs)):
            if alloc[i][dim] != value - 1:                # an earlier step for this register did not fit
                continue
            alloc[i][dim] = value
            new = block(i)
            if total - len(blocks[i]) + len(new) <= budget:
                total, blocks[i] = total - len(blocks[i]) + len(new), new
            else:
                alloc[i][dim] = value - 1
    return core + "\n" + glossary + "# Registers\n\n" + "\n\n".join(blocks) + "\n" + tail


WHERE_FOLDER = ("Read the reference file for that register and language from the table under Registers, in full, before writing. Then, if you can run "
                "scripts, run `python scripts/voice.py examples --register <register> --lang <language> --situation \"<the message being answered>\"` "
                "(for email, add `--recipient <address>` to get the greeting and sign-off the author uses with that person) "
                "and weigh the messages it prints most: they are the author's real messages closest to this one.")
WHERE_INLINE = "Find the section for that register and language under Registers below and read it in full before writing."
INSTALL_GROK = (
    "# Installing on a Grok Bot\n\n1. Open a one-to-one chat with the Bot.\n2. Paste the whole content of SKILL.md, including the header between the --- lines.\n"
    "3. Ask the Bot to save it as a private skill.\n4. Enable the skill for that Bot under Private skills.\n\n"
    "If the Bot says the text is too long, lower `inline_examples` or `inline_budget` in voiceforge.toml, then run pack and compile again.\n")
INSTALL_CHATGPT = (
    "# Using the voice in ChatGPT\n\nThree ways, from lightest to fullest.\n\n"
    "1. Custom instructions: paste `custom-instructions.md` into the field that asks how ChatGPT should respond. It fits the 1,500 character limit and carries no full examples.\n"
    "2. A project or a custom GPT: paste `project-instructions.md` as the instructions and upload `knowledge/` as a file. The instructions tell the model to read the file before drafting.\n"
    "3. If your plan has Skills, upload the `.skill` file from the `claude` folder. It is the same open format.\n\n"
    "The knowledge file holds your real messages. A custom GPT that is shared shares that file too, so keep it private or compile with --portable.\n")


def card(pack: dict, budget: int | None = None) -> str:
    """Hard rules, length, greeting and sign-off, then as many scrubbed examples as fit the budget."""
    budget = int(budget or pack.get("settings", {}).get("card_budget", 1500))
    owner, regs = pack["owner"], sorted(pack["registers"], key=lambda r: -r["records"])
    never = sorted({x for r in regs for x in _never(r)})
    lines = [f"Write as {owner}. Short and plain. Imitate the examples, do not polish.",
             "Never: " + "; ".join(never + ["a recap of the other person's message", "an offer of more help"]) + "."]
    rules = pack.get("rules") or {}
    lines += [f"Always: {x}" for x in rules.get("always", [])] + [f"Never: {x}" for x in rules.get("never", [])]
    for r in regs:
        st = r["stats"]
        line = f"{SHORT.get(r['register'], r['register'])} ({r['lang']}): {st['words']['p10']} to {st['words']['p90']} words"
        if st["openers"] and st["openers"][0]["share"] >= 30 and not st["openers"][0]["form"].startswith("("):
            line += f", opens \"{st['openers'][0]['form']}\""
        if st["signoffs"] and st["signoffs"][0]["share"] >= 30 and not st["signoffs"][0]["form"].startswith("("):
            line += f", closes \"{st['signoffs'][0]['form']}\""
        if len("\n".join(lines + [line + "."])) <= budget:
            lines.append(line + ".")
    text = "\n".join(lines)
    pool = sorted(((r, e) for r in regs for e in r["examples"][:6] if 4 <= e["words"] <= 40), key=lambda x: x[1]["words"])
    used: set = set()
    for r, e in pool:
        if r["register"] in used:
            continue
        add = f"\nExample, {SHORT.get(r['register'], r['register']).lower()}: " + " / ".join(x for x in scrub(e["text"]).split("\n") if x.strip())
        if len(text) + len(add) <= budget:
            text += add
            used.add(r["register"])
    return text[:budget] + "\n"


def instruction_block(pack: dict) -> str:
    """A short block for instruction files. Covers the dev register and points to the skill for the rest."""
    owner, first, name = pack["owner"], pack["owner"].split()[0], skill_name(pack)
    by = {(r["register"], r["lang"]): r for r in pack["registers"]}
    reg = by.get(("dev", "en")) or by.get(("chat", "en")) or pack["registers"][0]
    what = "commit messages, pull request descriptions, review comments and issues" if reg["register"] == "dev" else "anything written in the author's name"
    keep = [ln for ln in reg["profile"].split("\n") if not ln.startswith(("- Greetings", "- Sign-offs", "- Measured on", "- Repeated phrases"))]
    never = _never(reg)
    out = [f"<!-- voiceforge:start {name} -->", f"## Writing as {owner}", "",
           f"When writing {what} for {first}, write the way {first} does. Measured on {reg['stats']['n']} real {SHORT.get(reg['register'], reg['register']).lower()} texts:", ""] + keep
    if never:
        out.append("- Never use: " + ", ".join(never) + ".")
    out += ["- No preamble, no summary of what was just done, no offer of more help.",
            f"- For email, messages, comments and posts, use the skill `{name}`.", "<!-- voiceforge:end -->"]
    return "\n".join(out) + "\n"


def _messages(pack: dict) -> dict:
    """Few-shot arrays for API use: what the author was answering as the user turn, what the author wrote as the assistant turn."""
    n, out = int(pack.get("settings", {}).get("inline_examples", 10)), {}
    for reg in pack["registers"]:
        kind, msgs = SHORT.get(reg["register"], reg["register"]).lower(), []
        for e in reg["examples"][:n]:
            ask = f"Reply to this {kind}:\n\n{e['reply_to'].strip()}" if e.get("reply_to") else f"Write {'an' if kind[:1] in 'aeiou' else 'a'} {kind}."
            msgs += [{"role": "user", "content": ask}, {"role": "assistant", "content": e["text"].strip()}]
        out[f"{reg['register']}.{reg['lang']}"] = msgs
    return out


VOICE_PY = '''#!/usr/bin/env python3
"""Helper for the voice skill: closest real messages, draft check, feedback log. Standard library only."""
import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from vf import check as checker, retrieve  # noqa: E402
from vf.records import hash_id  # noqa: E402


def recipient_note(recipients, recipient):
    addr = (recipient or "").strip().lower()
    if not addr or not recipients:
        return ""
    form = lambda f: 'opens with "%s" and closes with "%s"' % (f["opener"], f["signoff"])
    hit = recipients.get("people", {}).get(hash_id(addr))
    if hit:
        return "To this recipient (%d earlier messages) the author %s. Use those forms." % (hit["n"], form(hit))
    kind = recipients.get("kinds", {}).get(addr.split("@")[-1])
    if kind:
        return "To addresses at %s (%d earlier messages) the author %s. Use those forms." % (addr.split("@")[-1], kind["n"], form(kind))
    return ""


def group(a):
    path = HERE / "data" / f"{a.register}.{a.lang}.json"
    if not path.exists():
        have = ", ".join(sorted(p.stem for p in (HERE / "data").glob("*.json") if p.stem != "pack"))
        sys.exit(f"no data for {a.register}.{a.lang}; available: {have}")
    return json.loads(path.read_text(encoding="utf-8"))


def read(path):
    return sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("examples", "check", "log"):
        s = sub.add_parser(name)
        s.add_argument("--register", required=True)
        s.add_argument("--lang", default="en")
        if name == "examples":
            s.add_argument("--situation", default="")
            s.add_argument("--recipient", default="", help="email address of the person being written to")
            s.add_argument("-k", type=int, default=5)
        elif name == "check":
            s.add_argument("file", help="text file, or - for standard input")
        else:
            s.add_argument("--draft-file", required=True)
            s.add_argument("--final-file", required=True)
            s.add_argument("--reply-to", default="")
    a = p.parse_args()
    if a.cmd == "examples":
        g = group(a)
        note = recipient_note(g.get("recipients") or {}, a.recipient)
        if note:
            print(note + "\\n")
        for i, e in enumerate(retrieve.Bank(g["examples"]).nearest(a.situation, a.k), 1):
            ctx = ("In reply to:\\n" + e["reply_to"].strip() + "\\n\\n") if e.get("reply_to") else ""
            print(f"--- {i} ---\\n{ctx}The author wrote:\\n{e['text'].strip()}\\n")
    elif a.cmd == "check":
        g = group(a)
        res = checker.check(read(a.file), g["stats"], g["examples"])
        print(json.dumps({"hard": res["hard"], "soft": res["soft"]}, ensure_ascii=False, indent=1))
        sys.exit(1 if res["hard"] else 0)
    else:
        pack = json.loads((HERE / "data" / "pack.json").read_text(encoding="utf-8"))
        draft, final = read(a.draft_file).strip(), read(a.final_file).strip()
        inbox = Path(os.environ.get("VOICEFORGE_INBOX", "~/.voiceforge/inbox")).expanduser() / (pack["name"] + ".jsonl")
        inbox.parent.mkdir(parents=True, exist_ok=True)
        row = {"id": hashlib.sha1((draft + "|" + final).encode("utf-8")).hexdigest()[:12], "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()),
               "register": a.register, "lang": a.lang, "draft": draft, "final": final, "reply_to": a.reply_to[:300]}
        with inbox.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\\n")
        print(f"logged to {inbox}")


if __name__ == "__main__":
    main()
'''
BUNDLED = ("records.py", "markers.py", "profile.py", "check.py", "retrieve.py")


def _scripts(pack: dict) -> dict[str, str]:
    """A self-contained copy of the checker and the retrieval, so the skill folder works with no install."""
    here = Path(__file__).parent
    files = {"scripts/voice.py": VOICE_PY, "scripts/vf/__init__.py": f'__version__ = "{__version__}"\n'}
    for name in BUNDLED:
        files[f"scripts/vf/{name}"] = (here / name).read_text(encoding="utf-8")
    data = markers.load()
    files["scripts/vf/data/markers.json"] = json.dumps({k: ([{a: b for a, b in m.items() if a != "_re"} for m in v] if k == "markers" else v)
                                                       for k, v in data.items()}, ensure_ascii=False, indent=1) + "\n"
    files["scripts/data/pack.json"] = json.dumps({"name": pack["name"], "owner": pack["owner"]}, ensure_ascii=False) + "\n"
    for reg in pack["registers"]:
        files[f"scripts/data/{reg['register']}.{reg['lang']}.json"] = json.dumps({"stats": reg["stats"], "examples": reg["examples"], "recipients": reg.get("recipients", {})}, ensure_ascii=False) + "\n"
    return files


def render(pack: dict) -> dict[str, dict[str, str]]:
    """Every target as {relative path: text}. Nothing is written."""
    name, table, refs = skill_name(pack), ["| Register | Language | File |", "| --- | --- | --- |"], {}
    for reg in pack["registers"]:
        fname = f"{reg['register']}.{reg['lang']}.md"
        refs[f"references/{fname}"] = _register_block(reg, None, FAMILY["claude"], None) + "\n"
        table.append(f"| {REGISTER.get(reg['register'], reg['register'])} | {LANG.get(reg['lang'], reg['lang'])} | references/{fname} |")
    skill = _frontmatter(pack) + _core(pack, WHERE_FOLDER, scripts=True) + "\n## Registers\n\n" + "\n".join(table) + "\n"
    folder = {"SKILL.md": skill, **refs, **_scripts(pack)}
    full = "# " + pack["owner"] + ", voice reference\n\n" + "\n\n".join(_register_block(r, None, None, None) for r in pack["registers"]) + "\n"
    project = _core(pack, f"Open the uploaded file {name}.md, find the section for that register and language, and read it in full before writing.") + \
        "\n" + _glossary(pack) + "# Registers\n\n" + "\n\n".join(_register_block(r, 0, None, 1, examples=False, compact=True) for r in pack["registers"]) + "\n"
    system = _core(pack, "The measured profile for each register is under Registers below. Real messages by the author come as earlier turns of this conversation.") + \
        "\n" + _glossary(pack) + "# Registers\n\n" + "\n\n".join(_register_block(r, 0, None, 2, examples=False, compact=True) for r in pack["registers"]) + "\n"
    return {
        "claude": {f"{name}/{k}": v for k, v in folder.items()},
        "grok-bot": {"SKILL.md": _frontmatter(pack) + _inline(pack, WHERE_INLINE, FAMILY["grok-bot"], overhead=len(_frontmatter(pack))), "INSTALL.md": INSTALL_GROK},
        "generic": {"system-prompt.md": _inline(pack, WHERE_INLINE, None)},
        "chatgpt": {"custom-instructions.md": card(pack), "project-instructions.md": project, f"knowledge/{name}.md": full, "INSTALL.md": INSTALL_CHATGPT},
        "card": {"card.md": card(pack)},
        "instructions": {k: instruction_block(pack) for k in ("AGENTS.md", "CLAUDE.md", "GEMINI.md", "copilot-instructions.md")}
        | {"cursor-rule.mdc": "---\ndescription: " + json.dumps("Write as " + pack["owner"], ensure_ascii=False) + "\nalwaysApply: true\n---\n\n" + instruction_block(pack)},
        "api": {"system.md": system, "messages.json": json.dumps(_messages(pack), ensure_ascii=False, indent=1) + "\n"},
    }


def system_text(pack: dict, target: str, register: str, lang: str, rendered: dict | None = None) -> str:
    """What a model has in front of it when it drafts with a target. For the Claude
    folder that is the skill plus the one reference file it is told to read."""
    files = (rendered or render(pack))[target]
    if target == "claude":
        name = skill_name(pack)
        return files[f"{name}/SKILL.md"] + "\n\n" + files.get(f"{name}/references/{register}.{lang}.md", "")
    if target == "chatgpt":                                   # the instructions plus the knowledge file they point to
        return files["project-instructions.md"] + "\n\n" + files[f"knowledge/{skill_name(pack)}.md"]
    if target == "api":                                       # the system prompt plus the few-shot turns of that register
        turns = json.loads(files["messages.json"]).get(f"{register}.{lang}", [])
        return files["system.md"] + "\n# Earlier turns\n\n" + "\n\n".join(f"{m['role'].capitalize()}:\n{m['content']}" for m in turns) + "\n"
    return files[{"grok-bot": "SKILL.md", "generic": "system-prompt.md", "card": "card.md"}[target]]


def compile_pack(pack_dir, out_dir, portable_build: bool = False) -> dict:
    pack, out = load_pack(pack_dir), Path(out_dir)
    if portable_build:
        pack = portable(pack)
    name, written, rendered = skill_name(pack), {}, render(pack)
    for target, files in rendered.items():
        for rel, text in files.items():
            p = out / target / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
        written[target] = [str(out / target)]
    archive = out / "claude" / f"{name}.skill"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for rel, text in sorted(rendered["claude"].items()):
            z.writestr(rel, text)
    written["claude"] = [str(out / "claude" / name), str(archive)]
    return written


# ---------------------------------------------------------------- install

HOSTS = {
    "claude-code": ("~/.claude/skills", ".claude/skills"), "agents": ("~/.agents/skills", ".agents/skills"),
    "codex": ("~/.codex/skills", ".agents/skills"), "cursor": ("~/.cursor/skills", ".cursor/skills"),
    "copilot": ("~/.copilot/skills", ".github/skills"), "gemini": ("~/.gemini/skills", ".gemini/skills"),
    "grok-build": ("~/.grok/skills", ".grok/skills"),
}


def install(pack_dir, host: str, project: str | None = None, portable_build: bool = False) -> Path:
    """Write the skill folder where a host looks for skills: the user folder, or the project folder when one is given."""
    if host not in HOSTS:
        raise SystemExit(f"unknown host {host!r} (use {', '.join(HOSTS)})")
    pack = load_pack(pack_dir)
    if portable_build:
        pack = portable(pack)
    user, proj = HOSTS[host]
    base = (Path(project) / proj) if project else Path(user).expanduser()
    for rel, text in render(pack)["claude"].items():
        p = base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return base / skill_name(pack)


def install_block(pack_dir, path) -> str:
    """Put the instruction block into an instruction file, replacing an earlier block for the same pack."""
    pack, p = load_pack(pack_dir), Path(path)
    block, name = instruction_block(pack), skill_name(pack)
    old = p.read_text(encoding="utf-8") if p.exists() else ""
    pat = re.compile(rf"<!-- voiceforge:start {re.escape(name)} -->.*?<!-- voiceforge:end -->\n?", re.S)
    new = pat.sub(lambda _: block, old) if pat.search(old) else (old.rstrip("\n") + "\n\n" if old.strip() else "") + block
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(new, encoding="utf-8")
    return "updated" if pat.search(old) else "added"
