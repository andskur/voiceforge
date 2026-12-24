"""The record shape every adapter emits, JSONL io and small text helpers."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

REGISTERS = ("email", "dm", "comment", "post", "chat", "xpost", "xreply", "dev")


@dataclass
class Record:
    id: str
    source: str            # gmail, claude, chatgpt, linkedin, telegram, x, github, text
    register: str          # one of REGISTERS
    ts: str                # ISO 8601 date and time
    text: str              # what the person typed, cleaned
    lang: str = ""
    reply_to: str = ""     # short excerpt of the message being answered
    to: str = ""           # hashed recipient, conversation or chat
    to_kind: str = ""      # mail domain or chat type
    subject: str = ""
    words: int = 0
    flags: list = field(default_factory=list)
    keep: bool | None = None   # manual override set in review


def wc(text: str) -> int:
    return len((text or "").split())


def hash_id(*parts: str) -> str:
    return hashlib.sha1("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:12]


def detect_lang(text: str) -> str:
    s = (text or "").lower()
    cyr = len(re.findall(r"[а-яё]", s))
    lat = len(re.findall(r"[a-z]", s))
    if cyr > 3 and cyr > lat * 0.6:
        return "ru"
    hit = lambda pat: len(re.findall(pat, s))
    nl = hit(r"\b(het|een|ik|je|niet|voor|met|dat|van|zijn|wij|bedankt|groet|groeten|graag|maar|ook|naar|kunnen|hebben|uw|mijn|dank|beste|hoi|alvast|nog|wel|deze)\b")
    en = hit(r"\b(the|and|you|for|with|that|this|is|are|we|thanks|have|will|to|of|it|my|your|can|please|hi|hello)\b")
    de = hit(r"\b(der|die|das|und|ich|nicht|mit|für|ist|sie|wir|danke|bitte|eine|einen|sehr|grüße)\b")
    if nl > en and nl >= de and nl >= 2:
        return "nl"
    if de > en and de > nl and de >= 2:
        return "de"
    return "en"


def read_jsonl(path) -> list[Record]:
    p = Path(path)
    if not p.exists():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(Record(**json.loads(line)))
    return out


def write_jsonl(path, records) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(asdict(r) if isinstance(r, Record) else r, ensure_ascii=False) + "\n")
