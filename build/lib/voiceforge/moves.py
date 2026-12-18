"""A short profile of moves: how the author asks, agrees, declines, follows up and closes.

One model step per register and language. The model sees numbered bank messages
and must cite at least three of them for every line. Lines that cite fewer, or
cite numbers that do not exist, are dropped.
"""
from __future__ import annotations

import re
from pathlib import Path

from . import llm
from .compile import LANG, load_pack
from .contrast import NOUN, _fence
from .records import hash_id

LINE = re.compile(r"^\s*[-*]\s*(.+?)\s*\[([\d,\s]+)\]\s*\.?\s*$")


def prompt(reg: dict, sample: list[dict]) -> str:
    noun = NOUN.get(reg["register"], "message")
    shown = "\n\n".join(f"[{i}]\n{_fence(e['text'])}" for i, e in enumerate(sample, 1))
    return (
        f"Below are {len(sample)} {noun}s written by one person in {LANG.get(reg['lang'], reg['lang'])}, numbered.\n\n{shown}\n\n"
        "Describe how this author makes common moves: asking for something, agreeing, declining or pushing back, apologising, "
        "following up, giving bad news, closing. Write one line per move that at least three of the messages show:\n\n"
        "- <move>: <what the author does, in one plain sentence> [numbers of the messages that show it]\n\n"
        "Rules: only what can be seen in the messages. No praise and no adjectives about the author. Do not quote more than "
        "three words in a row. Skip any move that fewer than three messages show. Eight lines at most, in English. Output only the lines.\n")


def parse(text: str, n: int) -> list[str]:
    out = []
    for raw in (text or "").splitlines():
        m = LINE.match(raw)
        if not m:
            continue
        cited = {int(x) for x in re.findall(r"\d+", m.group(2))}
        if len(cited) >= 3 and all(1 <= c <= n for c in cited):
            out.append(f"- {m.group(1).rstrip('.')}. (seen in {len(cited)} messages)")
    return out[:8]


def build(pack_dir, cfg: dict, model_name: str, sample_size: int = 30) -> dict:
    pack, m = load_pack(pack_dir), llm.model(cfg, model_name)
    work = Path(pack_dir) / "work" / "moves" / m["name"]
    jobs, samples = [], {}
    for reg in pack["registers"]:
        group = f"{reg['register']}.{reg['lang']}"
        sample = sorted((e for e in reg["examples"] if e["words"] >= 4), key=lambda e: hash_id("moves", e["id"]))[:sample_size]
        if len(sample) >= 6:
            samples[group] = sample
            jobs.append(llm.job(group, prompt(reg, sample)))
    if not jobs:
        raise SystemExit("no register has six bank messages to read moves from")
    out, counts = llm.run(jobs, m, work, "moves"), {}
    for group, sample in samples.items():
        lines = parse(out.get(group, ""), len(sample))
        path = Path(pack_dir) / "registers" / group / "moves.md"
        if lines:
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        elif path.exists():
            path.unlink()
        counts[group] = len(lines)
    return {"model": m["name"], "groups": counts}
