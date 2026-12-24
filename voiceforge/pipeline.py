"""Filter, review and pack building."""
from __future__ import annotations

import csv
import json
import re
import tomllib
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from . import __version__, markers, profile
from .records import Record, detect_lang, hash_id, lang_score, wc, write_jsonl

DEFAULTS = {
    "owner": "the author", "own_emails": [], "own_names": [],
    "cutoff": {"email": "", "dm": "", "comment": "", "post": "", "chat": "", "short_words": 40},
    "pack": {"name": "voice", "min_records": 8, "bank_size": 60, "inline_examples": 10, "inline_contrast": 2,
             "contrast_per_group": 4, "inline_budget": 30000, "card_budget": 1500, "heldout_share": 0.1},
    "models": {}, "rules": {"always": [], "never": [], "keep": []}, "markers_path": "", "desk": {"mailboxes": {}}, "eval": {},
}
LONG = {"post": 600, "dev": 400, "xpost": 300, "xreply": 120}
ADAPTER_FLAGS = ("pasted", "ai:coauthored")


def load_config(path, required: bool = False) -> dict:
    cfg = json.loads(json.dumps(DEFAULTS))
    if required and not (path and Path(path).exists()):
        raise SystemExit(f"no {path} in this folder. Run the command inside your workspace folder (`voiceforge init <folder>` makes one), or give the file with --config.")
    if path and Path(path).exists():
        user = tomllib.loads(Path(path).read_text(encoding="utf-8"))
        for k, v in user.items():
            if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                cfg[k].update(v)
            else:
                cfg[k] = v
    if cfg.get("markers_path"):
        markers.use(str(Path(path).parent / cfg["markers_path"]))
    return cfg


def annotate(records: list[Record], cfg: dict) -> list[Record]:
    """Set language, word count and flags. Flags decide what is set aside by default."""
    seen, short = set(), int(cfg["cutoff"].get("short_words", 40))
    # A short message says too little about its language. It takes the language most of its own conversation is in,
    # and failing that, the language most of that source and register is in.
    scored = [lang_score(r.text) for r in records]
    by_chat, by_source = defaultdict(Counter), defaultdict(Counter)
    for r, (lang, sure) in zip(records, scored):
        if sure:
            by_chat[(r.source, r.to)][lang] += 1
            by_source[(r.source, r.register)][lang] += 1
    for r, (lang, sure) in zip(records, scored):
        if not sure:
            votes = (by_chat.get((r.source, r.to)) if r.to else None) or (by_source.get((r.source, r.register)) if wc(r.text) <= 3 else None)
            if votes:
                top = votes.most_common(1)[0][0]
                latin = len(re.findall(r"[a-zA-Z]{3,}", r.text)) >= 2
                if not (top == "ru" and latin):          # words in Latin letters are not Russian, whatever the rest of the chat is
                    lang = top
        r.lang = lang
    for r in records:
        r.words = wc(r.text)
        flags = [f for f in r.flags if f in ADAPTER_FLAGS]
        # markdown belongs in pull requests and issues, so it says nothing about who wrote them
        flags += ["ai:" + m for m in markers.hits(r.text, r.lang, "ai", filter_only=True) if not (r.register == "dev" and m == "markdown_in_message")]
        if r.words > LONG.get(r.register, 250):
            flags.append("long")
        if r.register == "email" and r.words < 2:
            flags.append("tiny")
        cut = cfg["cutoff"].get(r.register, "")
        if cut and r.ts[:10] > cut and r.words > short:
            flags.append("after_cutoff")
        key = (r.register, " ".join(r.text.lower().split())[:160])
        if key in seen:
            flags.append("duplicate")
        seen.add(key)
        r.flags = flags
    return records


def kept(r: Record) -> bool:
    return r.keep if r.keep is not None else not r.flags


def provenance(r: Record) -> str:
    """typed, AI-drafted or unknown. Text the author corrected after a model wrote it lives in the feedback inbox, never here."""
    if any(f.startswith("ai:") for f in r.flags):
        return "AI-drafted"
    if any(f in ("after_cutoff", "pasted") for f in r.flags):
        return "unknown"
    return "typed"


def summary(records: list[Record]) -> str:
    groups: dict = defaultdict(lambda: [0, 0, Counter()])
    for r in records:
        g = groups[(r.register, r.lang)]
        g[0] += 1
        if kept(r):
            g[1] += 1
        else:
            g[2].update(r.flags or ["manual"])
    rows = ["register  lang  total  kept  set aside for"]
    for (reg, lang), (total, k, why) in sorted(groups.items()):
        rows.append(f"{reg:<9} {lang:<5} {total:>5} {k:>5}  " + ", ".join(f"{w} {c}" for w, c in why.most_common()))
    return "\n".join(rows)


def write_review(records: list[Record], path) -> None:
    """A tab-separated list to read and edit. Put y or n in the first column to override."""
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, delimiter="\t")
        w.writerow(["keep", "id", "auto", "flags", "provenance", "register", "lang", "date", "words", "text", "source", "conversation"])
        for r in sorted(records, key=lambda r: (r.register, r.lang, r.ts)):
            w.writerow(["" if r.keep is None else ("y" if r.keep else "n"), r.id, "keep" if not r.flags else "set aside",
                        ",".join(r.flags), provenance(r), r.register, r.lang, r.ts[:10], r.words, " / ".join(r.text.split("\n"))[:220], r.source, r.to])


YES, NO = ("y", "yes", "j", "ja", "д", "да", "1", "keep"), ("n", "no", "nee", "nein", "н", "нет", "0", "drop")
IGNORED: list[str] = []     # values in the keep column of the last applied review list that were not understood


def apply_review(records: list[Record], path) -> int:
    by_id, n = {r.id: r for r in records}, 0
    IGNORED.clear()
    with open(path, encoding="utf-8-sig", newline="") as fh:
        for line, row in enumerate(csv.DictReader(fh, delimiter="\t"), 2):
            v = (row.get("keep") or "").strip().lower()
            if v in YES + NO and row.get("id") in by_id:
                by_id[row["id"]].keep = v in YES
                n += 1
            elif v:
                IGNORED.append(f"line {line}: {v!r}")
    return n


def _token_set(text: str) -> set:
    return {t for t in profile.tokens(text) if len(t) > 2 and t not in profile.STOP}


def _bank(records: list[Record], st: dict, size: int) -> list[Record]:
    lo, hi = st["words"]["p10"], st["words"]["p90"]
    def score(r):
        return (2 if r.reply_to else 0) + (2 if lo <= r.words <= hi else 0) + (1 if r.words >= 4 else 0)
    out, sets = [], []
    for r in sorted(records, key=lambda r: (-score(r), r.ts), reverse=False):
        ts = _token_set(r.text)
        if ts and any(len(ts & s) / len(ts | s) > 0.7 for s in sets):
            continue
        out.append(r)
        sets.append(ts)
        if len(out) >= size:
            break
    return out


def _example(r: Record) -> dict:
    return {"id": r.id, "date": r.ts[:7], "source": r.source, "words": r.words, "reply_to": r.reply_to, "text": r.text}


WEBMAIL = {"gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com", "yahoo.com", "icloud.com", "me.com", "proton.me", "protonmail.com",
           "gmx.de", "gmx.net", "web.de", "mail.ru", "yandex.ru", "ya.ru", "bk.ru", "list.ru", "inbox.ru", "aol.com", "t-online.de", "hey.com", "fastmail.com"}


def _forms(recs: list[Record], learned: dict | None = None) -> dict:
    """The most used greeting and sign-off of these messages, each with how many of the messages use it."""
    o = Counter(profile.opener(r.text, learned) for r in recs).most_common(1)[0]
    s = Counter(profile.signoff(r.text, learned) for r in recs).most_common(1)[0]
    return {"n": len(recs), "opener": o[0], "opener_n": o[1], "signoff": s[0], "signoff_n": s[1]}


def recipients(recs: list[Record], min_messages: int = 3, learned: dict | None = None) -> dict:
    """Greeting and sign-off per recipient, and per mail domain where the author writes to several people there in a way
    of its own. Recipients stay hashed. A host that knows the address can look the hash up; nothing here names anyone."""
    by_to, by_kind = defaultdict(list), defaultdict(list)
    for r in recs:
        if r.to:
            by_to[r.to].append(r)
        if r.to_kind and "." in r.to_kind and r.to_kind.lower() not in WEBMAIL:
            by_kind[r.to_kind].append(r)
    usual = _forms(recs, learned) if recs else {"opener": "", "signoff": ""}
    same = lambda f: (f["opener"], f["signoff"]) == (usual["opener"], usual["signoff"])
    people = {h: _forms(v, learned) for h, v in by_to.items() if len(v) >= min_messages}
    kinds = {k: _forms(v, learned) for k, v in by_kind.items()
             if len(v) >= max(5, min_messages) and len({r.to for r in v}) >= 2 and not same(_forms(v, learned))}
    return {"usual": {"opener": usual["opener"], "signoff": usual["signoff"]}, "people": people, "kinds": kinds}


def build_pack(records: list[Record], cfg: dict, out_dir) -> dict:
    out, p = Path(out_dir), cfg["pack"]
    groups: dict = defaultdict(list)
    for r in records:
        if kept(r):
            groups[(r.register, r.lang)].append(r)
    registers, skipped = [], []
    for (reg, lang), recs in sorted(groups.items()):
        if len(recs) < int(p["min_records"]):
            skipped.append({"register": reg, "lang": lang, "records": len(recs)})
            continue
        recs.sort(key=lambda r: hash_id(r.id))
        n_held = min(20, int(len(recs) * float(p["heldout_share"])))
        # A held-out message must not be readable in the skill, so one that is part of a longer kept message stays in the bank side.
        whole = [" ".join(r.text.split()) for r in recs]
        inside = lambda r: wc(r.text) >= 8 and sum(1 for w in whole if " ".join(r.text.split()) in w) > 1
        order = [r for r in recs if not inside(r)] + [r for r in recs if inside(r)]
        n_held = min(n_held, sum(1 for r in recs if not inside(r)))
        held, rest = order[:n_held], order[n_held:]
        st = profile.stats([r.text for r in rest], lang, reg)
        bank = _bank(rest, st, int(p["bank_size"]))
        d = out / "registers" / f"{reg}.{lang}"
        d.mkdir(parents=True, exist_ok=True)
        (d / "stats.json").write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
        (d / "profile.md").write_text(profile.render(st, reg) + "\n", encoding="utf-8")
        write_jsonl(d / "examples.jsonl", [_example(r) for r in bank])
        write_jsonl(d / "heldout.jsonl", [_example(r) for r in held])
        (d / "recipients.json").write_text(json.dumps(recipients(rest, learned=st.get("learned")), ensure_ascii=False, indent=1), encoding="utf-8")
        registers.append({"register": reg, "lang": lang, "records": len(rest), "bank": len(bank), "heldout": len(held)})
    aside = Counter(f for r in records if not kept(r) for f in (r.flags or ["manual"]))
    manifest = {
        "name": p["name"], "owner": cfg["owner"], "created": date.today().isoformat(), "voiceforge": __version__,
        "marker_base": markers.load()["version"], "registers": registers, "skipped": skipped,
        "sources": dict(Counter(r.source for r in records if kept(r))), "set_aside": dict(aside), "cutoff": cfg["cutoff"],
        "settings": dict(p), "rules": {k: [str(x) for x in cfg.get("rules", {}).get(k, [])] for k in ("always", "never", "keep")},
    }
    out.mkdir(parents=True, exist_ok=True)
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    return manifest
