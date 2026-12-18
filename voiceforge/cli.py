"""Command line: ingest, review, pack, contrast, compile, eval, check."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import adapters, check as checker, compile as compiler, contrast as contraster, evaluate, llm, pipeline
from .records import read_jsonl, write_jsonl


def _ingest(a) -> int:
    cfg = pipeline.load_config(a.config)
    existing = {r.id: r for r in read_jsonl(a.records)}
    new = []
    for path in a.gmail or []:
        new += list(adapters.gmail_mbox(path, cfg["own_emails"]))
    for path in a.chats or []:
        new += list(adapters.chat_export(path))
    for path in a.linkedin or []:
        new += list(adapters.linkedin(path, cfg["own_names"]))
    for path in a.telegram or []:
        new += list(adapters.telegram(path, cfg["own_names"]))
    added = 0
    for r in new:
        if r.id in existing:
            r.keep = existing[r.id].keep
        else:
            added += 1
        existing[r.id] = r
    records = pipeline.annotate(list(existing.values()), cfg)
    write_jsonl(a.records, records)
    print(f"{added} new records, {len(records)} in {a.records}\n\n{pipeline.summary(records)}")
    return 0


def _review(a) -> int:
    cfg = pipeline.load_config(a.config)
    records = read_jsonl(a.records)
    if a.apply:
        print(f"{pipeline.apply_review(records, a.apply)} overrides applied from {a.apply}")
    records = pipeline.annotate(records, cfg)
    write_jsonl(a.records, records)
    pipeline.write_review(records, a.out)
    print(f"review list written to {a.out}\n\n{pipeline.summary(records)}")
    return 0


def _pack(a) -> int:
    cfg = pipeline.load_config(a.config)
    out = a.out or f"packs/{cfg['pack']['name']}"
    manifest = pipeline.build_pack(pipeline.annotate(read_jsonl(a.records), cfg), cfg, out)
    if not manifest["registers"]:
        print(f"no register has {cfg['pack']['min_records']} kept records yet; nothing to pack", file=sys.stderr)
        return 1
    print(f"pack written to {out}")
    for r in manifest["registers"]:
        print(f"  {r['register']}.{r['lang']}: {r['records']} records, {r['bank']} in the bank, {r['heldout']} held out")
    return 0


def _compile(a) -> int:
    for target, paths in compiler.compile_pack(a.pack, a.out).items():
        print(f"{target}: " + ", ".join(paths))
    return 0


def _contrast(a) -> int:
    cfg = pipeline.load_config(a.config)
    try:
        res = contraster.build(a.pack, cfg, a.model, a.per_group)
    except llm.Pending as p:
        print(p)
        return 3
    except RuntimeError as e:
        print(e, file=sys.stderr)
        return 1
    print(f"contrast pairs written with {res['model']} (family {res['family']}):")
    for group, n in res["groups"].items():
        print(f"  {group}: {n}")
    print("run compile to put them into the skills")
    return 0


def _eval(a) -> int:
    cfg = pipeline.load_config(a.config)
    targets = [t.strip() for t in a.targets.split(",") if t.strip()]
    try:
        res = evaluate.run(a.pack, cfg, a.model, targets, a.judge, a.run, a.limit, a.baseline_from, not a.no_baseline, a.dry_run)
    except llm.Pending as p:
        print(p)
        return 3
    except RuntimeError as e:
        print(e, file=sys.stderr)
        return 1
    if a.dry_run:
        c, ch = res["calls"], res["characters_sent"]
        print(f"{res['items']} held-out messages, arms: {', '.join(res['arms'])}")
        print(f"calls: {c['brief']} brief, {c['draft']} draft, {c['judge']} judge")
        print(f"characters sent: about {ch['brief'] + ch['draft']:,} before the judge step (roughly {round((ch['brief'] + ch['draft']) / 4000):,} thousand tokens)")
        print(f"results would go to {res['run']}")
        return 0
    judged = bool(res["judge"])
    print(f"{res['records']} held-out messages, model {res['model']}\n")
    for arm, s in res["arms"].items():
        cells = evaluate._cells(arm, s, judged)
        line = f"{cells[0]:<28} hard fails {cells[2]:>5}   length {cells[4]:>6}   style {cells[5]}   gap closed {cells[6]:>5}"
        print(line + (f"   taken for the author {cells[7]}" if judged and cells[7] else ""))
    print(f"\nfull table: {res['path']}/results.md\nblind test sheet: {res['path']}/blind.md")
    return 0


def _check(a) -> int:
    pack = compiler.load_pack(a.pack)
    reg = next((r for r in pack["registers"] if r["register"] == a.register and r["lang"] == a.lang), None)
    if not reg:
        print(f"the pack has no {a.register}.{a.lang} register", file=sys.stderr)
        return 2
    text = sys.stdin.read() if a.file == "-" else Path(a.file).read_text(encoding="utf-8")
    result = checker.check(text, reg["stats"], reg["examples"])
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 1 if result["hard"] else 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="voiceforge", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("ingest", help="read exports into the private corpus")
    s.add_argument("--config", default="voiceforge.toml")
    s.add_argument("--records", default="data/records.jsonl")
    s.add_argument("--gmail", action="append", help="Google Takeout mbox")
    s.add_argument("--chats", action="append", help="Claude or ChatGPT conversations.json")
    s.add_argument("--linkedin", action="append", help="LinkedIn export folder or zip")
    s.add_argument("--telegram", action="append", help="Telegram Desktop result.json")
    s.set_defaults(fn=_ingest)

    s = sub.add_parser("review", help="write the review list, or apply an edited one")
    s.add_argument("--config", default="voiceforge.toml")
    s.add_argument("--records", default="data/records.jsonl")
    s.add_argument("--out", default="review.tsv")
    s.add_argument("--apply", help="an edited review list with y or n in the first column")
    s.set_defaults(fn=_review)

    s = sub.add_parser("pack", help="measure the kept records and build the voice pack")
    s.add_argument("--config", default="voiceforge.toml")
    s.add_argument("--records", default="data/records.jsonl")
    s.add_argument("--out")
    s.set_defaults(fn=_pack)

    s = sub.add_parser("compile", help="compile a pack into skills")
    s.add_argument("--pack", required=True)
    s.add_argument("--out", default="out")
    s.set_defaults(fn=_compile)

    s = sub.add_parser("contrast", help="build default-against-real pairs with a model")
    s.add_argument("--config", default="voiceforge.toml")
    s.add_argument("--pack", required=True)
    s.add_argument("--model", required=True, help="a [models.<name>] entry from the config, or manual")
    s.add_argument("--per-group", type=int, help="pairs per register and language (default 4)")
    s.set_defaults(fn=_contrast)

    s = sub.add_parser("eval", help="draft the held-out messages again and measure them against the real ones")
    s.add_argument("--config", default="voiceforge.toml")
    s.add_argument("--pack", required=True)
    s.add_argument("--model", required=True, help="a [models.<name>] entry from the config, or manual")
    s.add_argument("--targets", default="grok-bot", help="comma-separated: generic, grok-bot, claude, installed")
    s.add_argument("--judge", help="a model that picks the real message out of each pair")
    s.add_argument("--limit", type=int, default=10, help="held-out messages per register and language")
    s.add_argument("--run", help="name of the run folder under <pack>/eval (default: date and model)")
    s.add_argument("--baseline-from", help="reuse the default drafts of an earlier run instead of writing new ones")
    s.add_argument("--no-baseline", action="store_true", help="skip the default arm")
    s.add_argument("--dry-run", action="store_true", help="print the number of calls and the amount of text, call nothing")
    s.set_defaults(fn=_eval)

    s = sub.add_parser("check", help="check a draft against a register of the pack")
    s.add_argument("--pack", required=True)
    s.add_argument("--register", required=True)
    s.add_argument("--lang", default="en")
    s.add_argument("file", help="text file, or - for standard input")
    s.set_defaults(fn=_check)

    a = p.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    raise SystemExit(main())
