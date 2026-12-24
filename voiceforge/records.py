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
    origin: str = ""           # which export file gave this record, hashed, so a second ingest can drop what the file no longer gives


def wc(text: str) -> int:
    return len((text or "").split())


def hash_id(*parts: str) -> str:
    return hashlib.sha1("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:12]


def lang_score(text: str) -> tuple[str, bool]:
    """The language of a text and whether the text gave enough to be sure. A one-word message or a bare "ok" gives too little:
    the caller then goes by the language of the conversation it sits in."""
    s = re.sub(r"https?://\S+|www\.\S+|@\w+", " ", (text or "").lower())
    cyr = len(re.findall(r"[а-яё]", s))
    lat = len(re.findall(r"[a-z]", s))
    if cyr and cyr >= lat * 0.6:
        return "ru", True
    hit = lambda pat: len(re.findall(pat, s))
    nl = hit(r"\b(het|een|ik|je|niet|voor|met|dat|van|zijn|wij|bedankt|groet|groeten|graag|maar|ook|naar|kunnen|hebben|uw|mijn|dank|beste|hoi|alvast|nog|wel|deze)\b")
    en = hit(r"\b(the|and|you|for|with|that|this|is|are|we|thanks|have|will|to|of|it|my|your|can|please|hi|hello|not|but|yes|no|what|how|i|me|do|on|at|be|was|here|there|just|one)\b")
    de = hit(r"\b(der|das|und|ich|nicht|mit|für|ist|sie|wir|danke|bitte|eine|einen|sehr|grüße|du|dir|dich|mir|mich|es|ja|nein|auch|aber|oder|wenn|dann|heute|morgen|gleich|schon|noch|kein|keine|"
             r"den|dem|ein|zu|auf|aus|bei|nach|von|vor|über|wer|wie|wo|alles|klar|gern|gerne|lieber|leider|passt|genau|dabei|bis|habe|hast|hat|kann|kannst|muss|schau|schick|wollen|machen|"
             r"später|heute|abend|kurze|frage|danach|vielen|dank|herzlichen|glückwunsch|stimme|sehe|anders|beitrag|fürs|teilen)\b") + 2 * hit(r"[äöüß]")
    best = max(en, de, nl)
    if nl > en and nl >= de and nl >= 2:
        return "nl", True
    if de > en and de > nl and de >= 2:
        return "de", True
    if de > en and de >= 1:
        return "de", False
    return "en", en >= 2 and en > max(de, nl)


def detect_lang(text: str) -> str:
    return lang_score(text)[0]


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
