"""Compile a voice pack into targets: a Claude skill folder, a single-file skill for
Grok Bot, and a plain system prompt for anything else."""
from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path

from . import markers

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
        reg["examples"] = _rows(d / "examples.jsonl")
        reg["heldout"] = _rows(d / "heldout.jsonl")
        ids = {e["id"] for e in reg["examples"]}
        reg["contrast"] = [t for t in _rows(d / "contrast.jsonl") if t["id"] in ids]   # a re-pack can move a record out of the bank
    return pack


def _rows(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()] if path.exists() else []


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


FAMILY = {"claude": "claude", "grok-bot": "grok"}


def _contrast(reg: dict, family: str | None, limit: int | None) -> list[dict]:
    """One pair per record: the one made by the model family the target runs on when there is one, else any."""
    best: dict[str, dict] = {}
    for t in reg.get("contrast", []):
        own = bool(family) and str(t.get("family", "")).startswith(family)
        if t["id"] not in best or (own and not best[t["id"]][0]):
            best[t["id"]] = (own, t)
    out = [t for _, t in sorted(best.values(), key=lambda x: (not x[0], -x[1].get("strength", 0)))]
    return out if limit is None else out[:limit]


def _triple(t: dict, i: int) -> str:
    ctx = ("In reply to:\n\n~~~text\n" + t["reply_to"].strip() + "\n~~~\n\n") if t.get("reply_to") else ""
    return (f"### Contrast {i}\n\n" + ctx + "Default draft. Do not write like this:\n\n~~~text\n" + t["default"].strip() + "\n~~~\n\n"
            "The author wrote:\n\n~~~text\n" + t["real"].strip() + "\n~~~\n\n" + "Difference: " + t["why"].strip() + "\n")


def _register_block(reg: dict, limit: int | None, family: str | None = None, contrast_limit: int | None = None) -> str:
    title = f"{REGISTER.get(reg['register'], reg['register'])}, {LANG.get(reg['lang'], reg['lang'])}"
    triples = _contrast(reg, family, contrast_limit)
    shown = {t["id"] for t in triples}
    examples = [e for e in reg["examples"] if e["id"] not in shown]
    examples = examples if limit is None else examples[:limit]
    out = [
        f"## {title}", "", "Measured profile:", "", reg["profile"], "",
        "AI markers, judged against the author's own writing:", "", _marker_lines(reg), "",
    ]
    if triples:
        out += [f"Default against real ({len(triples)}). Each pair is the same message twice: first what an assistant writes by default, "
                "then what the author sent. Write like the second.", "", "\n".join(_triple(t, i) for i, t in enumerate(triples, 1))]
    out += [f"Real messages ({len(examples)}). Imitate how they are written, never what they say.", "",
            "\n".join(_example(e, i) for i, e in enumerate(examples, 1))]
    return "\n".join(out)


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


def _inline(pack: dict, where: str, family: str | None) -> str:
    """One file with everything. Shrinks to the character budget: plain examples go first,
    contrast pairs last, because a pair teaches more per character."""
    settings = pack.get("settings", {})
    limit, pairs = int(settings.get("inline_examples", 10)), int(settings.get("inline_contrast", 2))
    budget, core = int(settings.get("inline_budget", 30000)), _core(pack, where)
    while True:
        blocks = "\n\n".join(_register_block(r, limit, family, pairs) for r in pack["registers"])
        if len(core) + len(blocks) <= budget:
            break
        if limit > 4:
            limit -= 1
        elif pairs > 1:
            pairs -= 1
        elif limit > 2:
            limit -= 1
        elif pairs > 0:
            pairs -= 1
        else:
            break
    return core + "\n# Registers\n\n" + blocks + "\n"


WHERE_FOLDER = "Read the reference file for that register and language from the table under Registers, in full, before writing."
WHERE_INLINE = "Find the section for that register and language under Registers below and read it in full before writing."
INSTALL = (
    "# Installing on a Grok Bot\n\n1. Open a one-to-one chat with the Bot.\n2. Paste the whole content of SKILL.md, including the header between the --- lines.\n"
    "3. Ask the Bot to save it as a private skill.\n4. Enable the skill for that Bot under Private skills.\n\n"
    "If the Bot says the text is too long, lower `inline_examples` or `inline_budget` in voiceforge.toml, then run pack and compile again.\n")


def skill_name(pack: dict) -> str:
    return "voice-" + _slug(pack["name"])


def render(pack: dict) -> dict[str, dict[str, str]]:
    """Every target as {relative path: text}. Nothing is written."""
    name, table, refs = skill_name(pack), ["| Register | Language | File |", "| --- | --- | --- |"], {}
    for reg in pack["registers"]:
        fname = f"{reg['register']}.{reg['lang']}.md"
        refs[f"references/{fname}"] = _register_block(reg, None, FAMILY["claude"], None) + "\n"
        table.append(f"| {REGISTER.get(reg['register'], reg['register'])} | {LANG.get(reg['lang'], reg['lang'])} | references/{fname} |")
    skill = _frontmatter(pack) + _core(pack, WHERE_FOLDER) + "\n## Registers\n\n" + "\n".join(table) + "\n"
    return {
        "claude": {f"{name}/SKILL.md": skill, **{f"{name}/{k}": v for k, v in refs.items()}},
        "grok-bot": {"SKILL.md": _frontmatter(pack) + _inline(pack, WHERE_INLINE, FAMILY["grok-bot"]), "INSTALL.md": INSTALL},
        "generic": {"system-prompt.md": _inline(pack, WHERE_INLINE, None)},
    }


def system_text(pack: dict, target: str, register: str, lang: str, rendered: dict | None = None) -> str:
    """What a model has in front of it when it drafts with a target. For the Claude
    folder that is the skill plus the one reference file it is told to read."""
    files = (rendered or render(pack))[target]
    if target == "claude":
        name = skill_name(pack)
        return files[f"{name}/SKILL.md"] + "\n\n" + files.get(f"{name}/references/{register}.{lang}.md", "")
    return files["SKILL.md" if target == "grok-bot" else "system-prompt.md"]


def compile_pack(pack_dir, out_dir) -> dict:
    pack, out = load_pack(pack_dir), Path(out_dir)
    name, written, rendered = skill_name(pack), {}, render(pack)
    for target, files in rendered.items():
        for rel, text in files.items():
            p = out / target / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
        written[target] = [str(out / target / rel) for rel in files if not rel.endswith("INSTALL.md") and "/references/" not in rel]
    folder, archive = out / "claude" / name, out / "claude" / f"{name}.skill"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for rel, text in sorted(rendered["claude"].items()):
            z.writestr(rel, text)
    written["claude"] = [str(folder), str(archive)]
    return written
