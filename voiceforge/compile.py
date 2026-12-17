"""Compile a voice pack into targets: a Claude skill folder, a single-file skill for
Grok Bot, and a plain system prompt for anything else."""
from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path

from . import markers
from .records import read_jsonl  # noqa: F401  (kept for symmetry with pack io)

REGISTER = {
    "email": "Email", "dm": "Direct messages (LinkedIn, Telegram, Slack and similar)", "comment": "Comments on posts",
    "post": "Posts", "chat": "Chat messages and quick notes to assistants or teammates",
}
LANG = {"en": "English", "ru": "Russian", "nl": "Dutch", "de": "German"}


def load_pack(pack_dir) -> dict:
    root = Path(pack_dir)
    pack = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    for reg in pack["registers"]:
        d = root / "registers" / f"{reg['register']}.{reg['lang']}"
        reg["stats"] = json.loads((d / "stats.json").read_text(encoding="utf-8"))
        reg["profile"] = (d / "profile.md").read_text(encoding="utf-8").strip()
        reg["examples"] = [json.loads(x) for x in (d / "examples.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    return pack


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "voice"


def _example(ex: dict, i: int) -> str:
    head = f"### Example {i} ({ex.get('date', '')}, {ex['words']} words)\n\n"
    ctx = ("In reply to:\n\n~~~text\n" + ex["reply_to"].strip() + "\n~~~\n\n") if ex.get("reply_to") else ""
    return head + ctx + "The author wrote:\n\n~~~text\n" + ex["text"].strip() + "\n~~~\n"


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


def _register_block(reg: dict, limit: int | None) -> str:
    title = f"{REGISTER.get(reg['register'], reg['register'])}, {LANG.get(reg['lang'], reg['lang'])}"
    examples = reg["examples"] if limit is None else reg["examples"][:limit]
    return "\n".join([
        f"## {title}", "", "Measured profile:", "", reg["profile"], "",
        "AI markers, judged against the author's own writing:", "", _marker_lines(reg), "",
        f"Real messages ({len(examples)}). Imitate how they are written, never what they say.", "",
        "\n".join(_example(e, i) for i, e in enumerate(examples, 1)),
    ])


def _core(pack: dict, where: str) -> str:
    owner = pack["owner"]
    first = owner.split()[0]
    return f"""# Writing as {owner}

This skill makes short text read as {first} typed it: email, direct messages, comments, posts and chat. It works from {first}'s real messages and from numbers measured on them. It is not a style guide to interpret. Imitate the examples.

## Pick the mode

- **Draft**: {first} asks for a reply, a message, a comment or a post.
- **Correct**: {first} gives text written by hand and asks to fix or clean it.
- **Check**: {first} asks whether a text sounds right, or asks what reads as AI.

If it is unclear which one is wanted, ask one short question.

## Draft

1. Pick the register (email, direct message, comment, post, chat) and the language. The language is the language of the message being answered, or the one {first} asks for.
2. {where}
3. Write the text the way the real messages in that register are written. Match length, greeting, sign-off, line breaks, rhythm, punctuation and word choice. Reuse the repeated phrases where they fit.
4. Keep the texture. Small non-native habits visible in the examples (a dropped article, short plain sentences, the author's own word order, a lowercase "i") are features. Do not polish them away.
5. Take facts, names, dates, numbers and commitments only from the thread and from what {first} said in this conversation. Never from the examples. Do not invent availability, prices, decisions or promises. If the reply needs a decision only {first} can make, ask one question first.
6. Stay inside the length range of the measured profile. If unsure, go shorter. No preamble, no recap of the other person's message, no offer of further help unless the examples do it.
7. Plain text only. No markdown, no bullet lists and no headings unless the examples in that register use them.
8. Before showing the draft, run the Check list on it and fix what fails.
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

## What this skill does not decide

Whether a message is sent, posted or left as a draft is outside this skill. It only governs how the text is written.
"""


def _frontmatter(pack: dict) -> str:
    owner, name = pack["owner"], "voice-" + _slug(pack["name"])
    desc = (f"Write, correct or check short text in {owner}'s own voice: email, direct messages, comments, posts and chat. "
            f"Built from {owner.split()[0]}'s real messages and measured habits. Use whenever drafting, replying, rewriting or "
            f"reviewing anything {owner.split()[0]} will send or post under that name, in any language the registers cover.")
    return f"---\nname: {name}\ndescription: {desc}\n---\n\n"


def _inline(pack: dict, where: str) -> str:
    settings = pack.get("settings", {})
    limit, budget = int(settings.get("inline_examples", 10)), int(settings.get("inline_budget", 30000))
    core = _core(pack, where)
    while True:
        blocks = "\n\n".join(_register_block(r, limit) for r in pack["registers"])
        if len(core) + len(blocks) <= budget or limit <= 2:
            break
        limit -= 1
    return core + "\n# Registers\n\n" + blocks + "\n"


def compile_pack(pack_dir, out_dir) -> dict:
    pack, out = load_pack(pack_dir), Path(out_dir)
    name = "voice-" + _slug(pack["name"])
    written = {}

    # Claude: a skill folder with one reference file per register
    folder = out / "claude" / name
    (folder / "references").mkdir(parents=True, exist_ok=True)
    table = ["| Register | Language | File |", "| --- | --- | --- |"]
    for reg in pack["registers"]:
        fname = f"{reg['register']}.{reg['lang']}.md"
        (folder / "references" / fname).write_text(_register_block(reg, None) + "\n", encoding="utf-8")
        table.append(f"| {REGISTER.get(reg['register'], reg['register'])} | {LANG.get(reg['lang'], reg['lang'])} | references/{fname} |")
    where = "Read the reference file for that register and language from the table under Registers, in full, before writing."
    (folder / "SKILL.md").write_text(_frontmatter(pack) + _core(pack, where) + "\n## Registers\n\n" + "\n".join(table) + "\n", encoding="utf-8")
    archive = out / "claude" / f"{name}.skill"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(folder.rglob("*")):
            if f.is_file():
                z.write(f, f"{name}/{f.relative_to(folder)}")
    written["claude"] = [str(folder), str(archive)]

    # Grok Bot and anything else that takes one file
    where = "Find the section for that register and language under Registers below and read it in full before writing."
    inline = _inline(pack, where)
    for target, text in (("grok-bot/SKILL.md", _frontmatter(pack) + inline), ("generic/system-prompt.md", inline)):
        p = out / target
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        written[target.split("/")[0]] = [str(p)]
    (out / "grok-bot" / "INSTALL.md").write_text(
        "# Installing on a Grok Bot\n\n1. Open a one-to-one chat with the Bot.\n2. Paste the whole content of SKILL.md, including the header between the --- lines.\n"
        "3. Ask the Bot to save it as a private skill.\n4. Enable the skill for that Bot under Private skills.\n\n"
        "If the Bot says the text is too long, lower `inline_examples` or `inline_budget` in voiceforge.toml, then run pack and compile again.\n", encoding="utf-8")
    return written
