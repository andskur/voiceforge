"""Command line: init, ingest, review, pack, contrast, moves, learn, compile, install, eval, check, desk, mcp, lens, markers."""
from __future__ import annotations

import argparse
import imaplib
import json
import sys
import tomllib
import zipfile
from pathlib import Path

from . import adapters, check as checker, compile as compiler, contrast as contraster, desk as desker, evaluate, learn as learner, lens as lenses, llm, markers, mcp, moves as mover, pipeline, workspace
from . import __version__
from .records import hash_id, read_jsonl, write_jsonl


def _ingest(a) -> int:
    cfg = pipeline.load_config(a.config, required=True)
    existing = {r.id: r for r in read_jsonl(a.records)}
    new, sources, gone = [], [], 0
    if not any((a.gmail, a.chats, a.linkedin, a.telegram, a.x, a.github, a.text)):
        print("nothing to read: give at least one source, for example --gmail exports/Sent.mbox (see voiceforge ingest --help)", file=sys.stderr)
        return 2
    placeholder = "you@example.com" in cfg["own_emails"] or "Your Name" in cfg["own_names"]
    for flag, items, read in (("--gmail", a.gmail, lambda p: adapters.gmail_mbox(p, cfg["own_emails"])), ("--chats", a.chats, adapters.chat_export),
                              ("--linkedin", a.linkedin, lambda p: adapters.linkedin(p, cfg["own_names"])), ("--telegram", a.telegram, lambda p: adapters.telegram(p, cfg["own_names"])),
                              ("--x", a.x, adapters.x_archive), ("--github", a.github, lambda p: adapters.github(p, cfg["own_emails"], cfg["own_names"])),
                              ("--text", a.text, adapters.text_files)):
        for path in items or []:
            target = path.partition("=")[2] if flag == "--text" and "=" in path else path
            if flag != "--text" or "=" in path:
                if not Path(target).exists():
                    raise SystemExit(f"{flag} {target}: no such file or folder")
            try:
                got = list(read(path))
            except json.JSONDecodeError as e:
                raise SystemExit(f"{flag} {target}: not valid JSON ({e.msg}, line {e.lineno})") from None
            except zipfile.BadZipFile:
                raise SystemExit(f"{flag} {target}: not a zip file") from None
            sources.append(f"{target}: {len(got)} records read" + ("" if got else ". Nothing in it was recognised as yours: check that it is the right kind of file for "
                                                                    f"{flag}, and the names and addresses in {a.config}"))
            origin = hash_id(flag, str(Path(target).resolve()))
            ids = {r.id for r in got}
            for r in got:
                r.origin = origin
            for rid in [rid for rid, r in existing.items() if r.origin == origin and rid not in ids]:
                del existing[rid]            # the same file no longer gives this record, for example after the config was corrected
                gone += 1
            new += got
    added = 0
    for r in new:
        if r.id in existing:
            r.keep = existing[r.id].keep
        else:
            added += 1
        existing[r.id] = r
    records = pipeline.annotate(list(existing.values()), cfg)
    write_jsonl(a.records, records)
    print("\n".join(sources))
    for note in adapters.NOTES:
        print("note:", note)
    if gone:
        print(f"note: {gone} records from an earlier ingest of the same files are no longer read and were removed")
    if placeholder:
        print(f"note: {a.config} still has the placeholder address or name (you@example.com, Your Name). Fill in own_emails and own_names "
              "and run ingest again, or text of yours is missed and mail you sent to yourself is kept.")
    print(f"{added} new records, {len(records)} in {a.records}\n\n{pipeline.summary(records)}")
    return 0


def _review(a) -> int:
    cfg = pipeline.load_config(a.config, required=True)
    records = read_jsonl(a.records)
    if not records:
        print(f"no records in {a.records} yet: run ingest first", file=sys.stderr)
        return 1
    if a.apply:
        print(f"{pipeline.apply_review(records, a.apply)} overrides applied from {a.apply}")
        if pipeline.IGNORED:
            print(f"{len(pipeline.IGNORED)} values in the keep column were not understood and were ignored (use y or n): " + "; ".join(pipeline.IGNORED[:5]))
    records = pipeline.annotate(records, cfg)
    write_jsonl(a.records, records)
    pipeline.write_review(records, a.out)
    print(f"review list written to {a.out}\n\n{pipeline.summary(records)}")
    return 0


def _pack(a) -> int:
    cfg = pipeline.load_config(a.config, required=True)
    if not read_jsonl(a.records):
        print(f"no records in {a.records} yet: run ingest first", file=sys.stderr)
        return 1
    out = a.out or f"packs/{cfg['pack']['name']}"
    manifest = pipeline.build_pack(pipeline.annotate(read_jsonl(a.records), cfg), cfg, out)
    if not manifest["registers"]:
        print(f"no register has {cfg['pack']['min_records']} kept records yet; nothing to pack", file=sys.stderr)
        return 1
    print(f"pack written to {out}")
    for r in manifest["registers"]:
        print(f"  {r['register']}.{r['lang']}: {r['records'] + r['heldout']} kept records. {r['heldout']} held out for evaluation, {r['records']} measured, {r['bank']} of those in the example bank")
    for r in manifest.get("skipped", []):
        print(f"  {r['register']}.{r['lang']}: left out, {r['records']} kept records is under min_records = {cfg['pack']['min_records']}")
    print("the example bank holds up to bank_size messages and skips ones that are nearly the same as one already in it")
    return 0


def _compile(a) -> int:
    out = a.out or ("out-portable" if a.portable else "out")
    rules = pipeline.load_config(a.config).get("rules") if Path(a.config).exists() else None      # house rules apply as they are now, with no new pack
    for target, paths in compiler.compile_pack(a.pack, out, a.portable, rules).items():
        print(f"{target}: " + ", ".join(paths))
    for note in compiler.NOTES:
        print("note:", note)
    if a.portable:
        print("portable build: names, numbers, addresses and other people's text are scrubbed by rule. Read it before sharing.")
    return 0


def _install(a) -> int:
    if a.instructions:
        print(f"instruction block {compiler.install_block(a.pack, a.instructions)} in {a.instructions}")
    for host in a.host or []:
        print(f"{host}: {compiler.install(a.pack, host, a.project, a.portable)}")
    if a.project and a.host and not a.portable:
        print(f"note: the skill folder holds your real messages and what other people wrote to you. It is now inside {a.project}: "
              "keep it out of version control (add it to .gitignore), or install with --portable.")
    if not a.instructions and not a.host:
        print("nothing to do: give --host and/or --instructions", file=sys.stderr)
        return 2
    return 0


def _moves(a) -> int:
    cfg = pipeline.load_config(a.config)
    try:
        res = mover.build(a.pack, cfg, a.model)
    except llm.Pending as p:
        print(p)
        return 3
    except RuntimeError as e:
        print(e, file=sys.stderr)
        return 1
    for group, n in res["groups"].items():
        print(f"  {group}: {n} moves")
    print("run compile to put them into the skills")
    return 0


def _learn(a) -> int:
    cfg = pipeline.load_config(a.config)
    pack = compiler.load_pack(a.pack)
    inboxes = a.inbox or learner.inbox_paths(pack["name"])
    print("inbox read: " + ", ".join(f"{p} ({'found' if Path(p).exists() else 'no such file'})" for p in inboxes))
    explain = None
    if a.model:
        m = llm.model(cfg, a.model)
        def explain(e):
            t = {"default": e["draft"], "real": e["final"], "default_words": len(e["draft"].split()), "real_words": len(e["final"].split()), "default_markers": []}
            return llm.call(m, "", contraster.explain_prompt(t, e["register"]).replace("DEFAULT was written by an AI assistant from a brief", "DEFAULT is an earlier draft"))
    res = learner.learn(a.pack, inboxes, explain)
    print(f"{res['new']} new pairs, {res['total']} in {a.pack}/edits.jsonl")
    if res["bad_lines"]:
        print(f"{res['bad_lines']} inbox lines are not a JSON object and were skipped. Fix or delete them:")
        for b in res["bad"][:10]:
            print("  " + b)
    for group, g in res["groups"].items():
        print(f"  {group}: {g['pairs']} pairs, {g['changed']} changed, median edit share {g['edit_share']}, {len(g['rules'])} rules")
    for group, n in res["skipped"].items():
        print(f"  {group}: {n} pairs skipped, the pack has no such register")
    print("run compile to put the corrections and rules into the skills")
    return 0


def _desk(a) -> int:
    cfg = pipeline.load_config(a.config)
    boxes = (cfg.get("desk") or {}).get("mailboxes") or {}
    items = [it for q in a.queue or [] for it in desker.load_queue(q)]
    chosen = []
    for name in a.mailbox or []:
        if name not in boxes:
            print(f"no [desk.mailboxes.{name}] in the config (defined: {', '.join(sorted(boxes)) or 'none'})", file=sys.stderr)
            return 2
        chosen.append(dict(boxes[name], name=name, own_emails=cfg.get("own_emails", [])))
        try:
            got = desker.fetch(chosen[-1], a.limit)
        except (OSError, imaplib.IMAP4.error) as e:
            print(f"mailbox {name}: cannot read {boxes[name].get('host', 'imap.gmail.com')} as {boxes[name].get('user', '?')}: {e}. "
                  "Check the host, the address and the app password.", file=sys.stderr)
            return 1
        print(f"{name}: {len(got)} messages waiting")
        items += got
    if not items:
        print("nothing waiting: give --queue and/or --mailbox")
        return 0
    try:
        res = desker.run(a.pack, cfg, a.model, items, a.out, run_name=a.run)
    except llm.Pending as p:
        print(p)
        return 3
    except RuntimeError as e:
        print(e, file=sys.stderr)
        return 1
    print(f"drafts: {res['drafts']}, waiting for your answer first: {res['questions']}, still flagged by the check: {res['flagged']}, skipped: {res['skipped']}")
    print(f"open {res['path']}/index.html")
    if a.save_drafts:
        for box in chosen:
            try:
                print(f"{box['name']}: {desker.save_drafts(box, res['results'])} drafts saved to the Drafts folder. Nothing was sent.")
            except (OSError, imaplib.IMAP4.error) as e:
                print(f"mailbox {box['name']}: the drafts could not be saved: {e}. They are still on the page.", file=sys.stderr)
                return 1
    return 0


def _init(a) -> int:
    made = workspace.init(a.path, a.owner)
    print(f"workspace at {a.path}: " + (", ".join(made) + " created" if made else "already set up"))
    return 0


def _mcp(a) -> int:
    return mcp.serve(a.pack, a.inbox)


def _lens(a) -> int:
    if a.action == "build":
        cfg = pipeline.load_config(a.config)
        if not (a.name and a.author and a.source):
            print("lens build needs --name, --author and at least one --source", file=sys.stderr)
            return 2
        res = lenses.build(a.name, a.source, a.author, a.genre, a.public_domain, cfg, a.model, a.root, a.fragment_words)
        print(f"lens written to {res['path']}: {res['passages']} passages measured, {res['devices']} devices described, {res['fragments']} turns of phrase, "
              f"{res['index_runs']:,} runs in the overlap index, distribution {res['distribution']}")
        return 0
    if not a.lens:
        print("give --lens <folder>", file=sys.stderr)
        return 2
    if a.action == "compile":
        res = lenses.compile_lens(a.lens, a.out)
        print(f"skill folder: {res['folder']}\nzip: {res['archive']}\nsingle file: {res['single']}\ndistribution: {res['distribution']}")
        return 0
    text = sys.stdin.read() if a.file in (None, "-") else Path(a.file).read_text(encoding="utf-8")
    hits = lenses.overlaps(text, lenses.load(a.lens)["index"])
    for h in hits:
        print("repeats the source:", h)
    if not hits:
        print("no stretch of eight words or more repeats the source")
    return 1 if hits else 0


def _markers(a) -> int:
    if a.file:
        markers.use(a.file)
    else:
        pipeline.load_config(a.config)
    try:
        data = markers.load()
        if not isinstance(data, dict) or not isinstance(data.get("markers"), list):
            print("not a marker base: the file needs a top-level \"markers\" list (see docs/MARKERS.md)", file=sys.stderr)
            return 1
        problems = markers.validate()
        print(f"marker base {data.get('version')}, updated {data.get('updated')}: {len(data['markers'])} markers, {len(data.get('dropped', []))} dropped")
        for m in data["markers"]:
            print(f"  {m.get('kind', '?'):<5} {m.get('level', '?'):<10} {m.get('lang', '?'):<3} {m.get('evidence', '?'):<12} {'filter' if m.get('filter') else '      '} {m.get('id', '?')}")
        for prob in problems:
            print("problem:", prob, file=sys.stderr)
        return 1 if problems else 0
    finally:
        if a.file:
            markers.use(None)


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
    pct = lambda v: "n/a" if v is None else f"{v}%"
    print(f"{res['records']} held-out messages, model {res['model']}\n")
    for arm, s in res["arms"].items():
        gap = "100%" if arm == "real" else "0%" if arm == "default" else pct(s.get("gap_closed"))
        line = (f"{evaluate.LABEL.get(arm, arm):<28} hard fails {s['hard_share']:>3}%   length {s['length_ratio']:>5}x   same words {s['same_words']:>3}%   "
                f"style {s['style']:<5}  gap closed {gap:>5}   classed as real {pct(s.get('classed_real')):>4}")
        print(line + (f"   taken for the author {pct(s.get('taken_for_author'))}" if res["judge"] and arm != "real" else ""))
    print(f"\nfull table: {res['path']}/results.md\nblind test sheet: {res['path']}/blind.md")
    if a.gate:
        old = Path(a.pack) / "eval" / a.gate / "results.json"
        if not old.exists():
            print(f"no earlier run at {old}", file=sys.stderr)
            return 2
        worse = evaluate.gate(res, json.loads(old.read_text(encoding="utf-8")))
        for w in worse:
            print("worse than", a.gate + ":", w)
        if worse:
            return 4
        print(f"no regression against {a.gate}")
    return 0


def _check(a) -> int:
    pack = compiler.load_pack(a.pack)
    reg = next((r for r in pack["registers"] if r["register"] == a.register and r["lang"] == a.lang), None)
    if not reg:
        print(f"the pack has no {a.register}.{a.lang} register. It has: " + ", ".join(f"{r['register']}.{r['lang']}" for r in pack["registers"]), file=sys.stderr)
        return 2
    text = sys.stdin.read() if a.file == "-" else Path(a.file).read_text(encoding="utf-8")
    result = checker.check(text, reg["stats"], reg["examples"])
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 1 if result["hard"] else 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="voiceforge", description=__doc__)
    p.add_argument("--version", action="version", version=f"voiceforge {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("ingest", help="read exports into the private corpus")
    s.add_argument("--config", default="voiceforge.toml")
    s.add_argument("--records", default="data/records.jsonl")
    s.add_argument("--gmail", action="append", help="Google Takeout mbox")
    s.add_argument("--chats", action="append", help="Claude or ChatGPT conversations.json")
    s.add_argument("--linkedin", action="append", help="LinkedIn export folder or zip")
    s.add_argument("--telegram", action="append", help="Telegram Desktop result.json")
    s.add_argument("--x", action="append", help="X archive: the zip, the folder, or data/tweets.js")
    s.add_argument("--github", action="append", help="a local clone (commit messages) or a JSON file saved with gh api (pull requests, issues, comments)")
    s.add_argument("--text", action="append", help="register=path: a text file or a folder of .txt and .md files")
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
    s.add_argument("--config", default="voiceforge.toml", help="house rules are read from it when it exists")
    s.add_argument("--pack", required=True)
    s.add_argument("--out", help="output folder (default out, or out-portable with --portable)")
    s.add_argument("--portable", action="store_true", help="scrub names, numbers, addresses and other people's text from every example")
    s.set_defaults(fn=_compile)

    s = sub.add_parser("install", help="put the skill folder or the instruction block where an agent reads it")
    s.add_argument("--pack", required=True)
    s.add_argument("--host", action="append", help=", ".join(compiler.HOSTS))
    s.add_argument("--project", help="install into this project folder instead of the user folder")
    s.add_argument("--instructions", help="an instruction file to add the short block to, for example AGENTS.md")
    s.add_argument("--portable", action="store_true")
    s.set_defaults(fn=_install)

    s = sub.add_parser("moves", help="have a model describe how the author asks, agrees, declines and closes")
    s.add_argument("--config", default="voiceforge.toml")
    s.add_argument("--pack", required=True)
    s.add_argument("--model", required=True)
    s.set_defaults(fn=_moves)

    s = sub.add_parser("learn", help="turn logged draft-and-kept-text pairs into corrections and rules")
    s.add_argument("--config", default="voiceforge.toml")
    s.add_argument("--pack", required=True)
    s.add_argument("--inbox", action="append", help="feedback inbox file (default ~/.voiceforge/inbox/<pack name>.jsonl)")
    s.add_argument("--model", help="a model that explains each edit in two sentences (optional)")
    s.set_defaults(fn=_learn)

    s = sub.add_parser("desk", help="draft a reply to every waiting message; drafts only, nothing is sent")
    s.add_argument("--config", default="voiceforge.toml")
    s.add_argument("--pack", required=True)
    s.add_argument("--model", required=True)
    s.add_argument("--queue", action="append", help="JSON lines: text, and optionally register, lang, sender, subject, recipient, note")
    s.add_argument("--mailbox", action="append", help="a [desk.mailboxes.<name>] entry: waiting mail is fetched over IMAP, read-only")
    s.add_argument("--limit", type=int, default=30, help="messages per mailbox")
    s.add_argument("--out", default="desk")
    s.add_argument("--run", help="name of the run folder (default: the date and a code for this set of messages)")
    s.add_argument("--save-drafts", action="store_true", help="also put the drafts into the mailbox's Drafts folder")
    s.set_defaults(fn=_desk)

    s = sub.add_parser("init", help="set up a private workspace folder for one person's voice")
    s.add_argument("path")
    s.add_argument("--owner", default="Your Name")
    s.set_defaults(fn=_init)

    s = sub.add_parser("mcp", help="serve the pack to an assistant over MCP on standard input and output")
    s.add_argument("--pack", required=True)
    s.add_argument("--inbox", help="feedback inbox file (default ~/.voiceforge/inbox/<pack name>.jsonl)")
    s.set_defaults(fn=_mcp)

    s = sub.add_parser("lens", help="build, compile or check an author lens")
    s.add_argument("action", choices=("build", "compile", "check"))
    s.add_argument("--file", default="-", help="for check: the text to test (default: standard input)")
    s.add_argument("--config", default="voiceforge.toml")
    s.add_argument("--name")
    s.add_argument("--author")
    s.add_argument("--genre", default="prose")
    s.add_argument("--source", action="append", help=".txt, .md, .html, .epub or .pdf")
    s.add_argument("--public-domain", action="store_true", help="the source is in the public domain, so the lens may be shared")
    s.add_argument("--model", help="a model that describes the author's devices (optional; passages are sent to it)")
    s.add_argument("--fragment-words", type=int, default=6, help="longest turn of phrase kept, in words (0 keeps none)")
    s.add_argument("--root", default="lenses")
    s.add_argument("--lens", help="lens folder, for compile and check")
    s.add_argument("--out", default="out")
    s.set_defaults(fn=_lens)

    s = sub.add_parser("markers", help="list and validate the marker base")
    s.add_argument("--config", default="voiceforge.toml")
    s.add_argument("--file", help="a marker file to validate instead of the one in use")
    s.set_defaults(fn=_markers)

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
    s.add_argument("--targets", default="grok-bot", help="comma-separated: generic, grok-bot, claude, chatgpt, card, api, installed")
    s.add_argument("--judge", help="a model that picks the real message out of each pair")
    s.add_argument("--limit", type=int, default=10, help="held-out messages per register and language")
    s.add_argument("--run", help="name of the run folder under <pack>/eval (default: date and model)")
    s.add_argument("--baseline-from", help="reuse the default drafts of an earlier run instead of writing new ones")
    s.add_argument("--no-baseline", action="store_true", help="skip the default arm")
    s.add_argument("--dry-run", action="store_true", help="print the number of calls and the amount of text, call nothing")
    s.add_argument("--gate", help="an earlier run to compare with; exit code 4 if this run is worse")
    s.set_defaults(fn=_eval)

    s = sub.add_parser("check", help="check a draft against a register of the pack")
    s.add_argument("--pack", required=True)
    s.add_argument("--register", required=True)
    s.add_argument("--lang", default="en")
    s.add_argument("file", help="text file, or - for standard input")
    s.set_defaults(fn=_check)

    a = p.parse_args(argv)
    try:
        return a.fn(a)
    except FileNotFoundError as e:
        print(f"voiceforge: no such file or folder: {e.filename or e}", file=sys.stderr)
    except (IsADirectoryError, NotADirectoryError, PermissionError) as e:
        print(f"voiceforge: cannot read {e.filename or e}: {e.strerror}", file=sys.stderr)
    except json.JSONDecodeError as e:
        print(f"voiceforge: a file is not valid JSON ({e.msg}, line {e.lineno})", file=sys.stderr)
    except tomllib.TOMLDecodeError as e:
        print(f"voiceforge: the config file is not valid TOML: {e}", file=sys.stderr)
    except zipfile.BadZipFile:
        print("voiceforge: a file given as a zip is not a zip file", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
