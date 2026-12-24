"""Filter, review and pack building."""
from __future__ import annotations

import csv
import json
import tomllib
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from . import __version__, markers, profile
from .records import Record, detect_lang, hash_id, wc, write_jsonl

DEFAULTS = {
    "owner": "the author", "own_emails": [], "own_names": [],
    "cutoff": {"email": "", "dm": "", "comment": "", "post": "", "chat": "", "short_words": 40},
    "pack": {"name": "voice", "min_records": 8, "bank_size": 60, "inline_examples": 10, "inline_contrast": 2,
             "contrast_per_group": 4, "inline_budget": 30000, "card_budget": 1500, "heldout_share": 0.1},
    "models": {}, "rules": {"always": [], "never": [], "keep": []}, "markers_path": "", "desk": {"mailboxes": {}}, "eval": {},
}
LONG = {"post": 600, "dev": 400, "xpost": 300, "xreply": 120}
ADAPTER_FLAGS = ("pasted", "ai:coauthored")


def load_config(path) -> dict:
    cfg = json.loads(json.dumps(DEFAULTS))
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
    for r in records:
        r.words = wc(r.text)
        r.lang = r.lang or detect_lang(r.text)
        flags = [f for f in r.flags if f in ADAPTER_FLAGS]
        flags += ["ai:" + m for m in markers.hits(r.text, r.lang, "ai", filter_only=True)]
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
        w.writerow(["keep", "id", "auto", "flags", "provenance", "register", "lang", "date", "words", "text"])
        for r in sorted(records, key=lambda r: (r.register, r.lang, r.ts)):
            w.writerow(["" if r.keep is None else ("y" if r.keep else "n"), r.id, "keep" if not r.flags else "set aside",
                        ",".join(r.flags), provenance(r), r.register, r.lang, r.ts[:10], r.words, " / ".join(r.text.split("\n"))[:220]])


def apply_review(records: list[Record], path) -> int:
    by_id, n = {r.id: r for r in records}, 0
    with open(path, encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh, delimiter="\t"):
            v = (row.get("keep") or "").strip().lower()
            if v in ("y", "n") and row.get("id") in by_id:
                by_id[row["id"]].keep = v == "y"
                n += 1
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


def _forms(recs: list[Record], learned: dict | None = None) -> tuple[str, str]:
    top = lambda values: Counter(values).most_common(1)[0][0]
    return top([profile.opener(r.text, learned) for r in recs]), top([profile.signoff(r.text, learned).split(" / ")[0] for r in recs])


def recipients(recs: list[Record], min_messages: int = 3, learned: dict | None = None) -> dict:
    """Greeting and sign-off per recipient and per kind of recipient, where the author wrote to them often enough.
    Recipients stay hashed. A host that knows the address can look the hash up; nothing here names anyone."""
    by_to, by_kind = defaultdict(list), defaultdict(list)
    for r in recs:
        if r.to:
            by_to[r.to].append(r)
        if r.to_kind:
            by_kind[r.to_kind].append(r)
    usual = _forms(recs, learned) if recs else ("", "")
    people = {h: {"n": len(v), "opener": _forms(v, learned)[0], "signoff": _forms(v, learned)[1]} for h, v in by_to.items() if len(v) >= min_messages}
    kinds = {k: {"n": len(v), "opener": _forms(v, learned)[0], "signoff": _forms(v, learned)[1]} for k, v in by_kind.items()
             if len(v) >= max(5, min_messages) and _forms(v, learned) != usual}
    return {"usual": {"opener": usual[0], "signoff": usual[1]}, "people": people, "kinds": kinds}


def build_pack(records: list[Record], cfg: dict, out_dir) -> dict:
    out, p = Path(out_dir), cfg["pack"]
    groups: dict = defaultdict(list)
    for r in records:
        if kept(r):
            groups[(r.register, r.lang)].append(r)
    registers = []
    for (reg, lang), recs in sorted(groups.items()):
        if len(recs) < int(p["min_records"]):
            continue
        recs.sort(key=lambda r: hash_id(r.id))
        n_held = min(20, int(len(recs) * float(p["heldout_share"])))
        held, rest = recs[:n_held], recs[n_held:]
        st = profile.stats([r.text for r in rest], lang)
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
        "marker_base": markers.load()["version"], "registers": registers,
        "sources": dict(Counter(r.source for r in records if kept(r))), "set_aside": dict(aside), "cutoff": cfg["cutoff"],
        "settings": dict(p), "rules": {k: [str(x) for x in cfg.get("rules", {}).get(k, [])] for k in ("always", "never", "keep")},
    }
    out.mkdir(parents=True, exist_ok=True)
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    return manifest
