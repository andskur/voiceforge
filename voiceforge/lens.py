"""Author lenses: reshape the user's own text in the manner of an author.

A lens is built from books or articles read on this machine. The lens pack holds
measurements, described devices and short recurring turns of phrase. It never
holds passages. The source text itself is reduced to a local index of hashed
eight-word runs, which the overlap check uses to catch any output that repeats
the source. A lens from in-copyright work is marked private.

The compiled skill applies the lens to text the user wrote, keeps the user's
facts, and refuses to quote the author or to sign as the author.
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import shutil
import subprocess
import zipfile
from collections import Counter
from datetime import date
from pathlib import Path

from . import llm, profile
from .records import hash_id, wc

RUN = 8                    # words in a row that count as repeating the source
OPEN = re.compile(r"^[\"'“‘(\[]*([^\W\d_]+)")


def read_source(path) -> str:
    p = Path(path)
    ext = p.suffix.lower()
    if ext in (".txt", ".md", ""):
        return p.read_text(encoding="utf-8", errors="replace")
    if ext in (".html", ".htm", ".xhtml"):
        return _html(p.read_text(encoding="utf-8", errors="replace"))
    if ext == ".epub":
        with zipfile.ZipFile(p) as z:
            names = sorted(n for n in z.namelist() if n.lower().endswith((".xhtml", ".html", ".htm")))
            return "\n\n".join(_html(z.read(n).decode("utf-8", "replace")) for n in names)
    if ext == ".pdf":
        if not shutil.which("pdftotext"):
            raise SystemExit(f"{p.name}: reading PDF needs the pdftotext program (poppler). Install it, or convert the file to text first.")
        res = subprocess.run(["pdftotext", "-layout", str(p), "-"], capture_output=True, text=True, encoding="utf-8", errors="replace")
        if res.returncode != 0:
            raise SystemExit(f"pdftotext failed on {p.name}: {res.stderr.strip()[:200]}")
        return res.stdout
    raise SystemExit(f"{p.name}: unsupported file type. Use .txt, .md, .html, .epub or .pdf")


def _html(raw: str) -> str:
    """Text of an HTML page with a blank line wherever a block ends, so paragraphs survive."""
    raw = re.sub(r"(?is)<(script|style|head|nav|footer)\b.*?</\1>", " ", raw)
    raw = re.sub(r"(?i)</(p|div|h[1-6]|li|blockquote|section|article|tr)>|<br\s*/?>\s*<br\s*/?>", "\n\n", raw)
    return html.unescape(re.sub(r"<[^>]+>", " ", raw))


def passages(text: str) -> list[str]:
    """Paragraphs of running prose. Headings, tables of contents and other short lines fall out.
    A block with no paragraph breaks (common in PDF text) is cut into stretches of whole sentences."""
    out = []
    for p in (" ".join(p.split()) for p in re.split(r"\n\s*\n", text)):
        if wc(p) <= 500:
            out.append(p)
            continue
        cur: list[str] = []
        for s in profile.sentences(p):
            cur.append(s)
            if sum(wc(x) for x in cur) >= 150:
                out.append(" ".join(cur))
                cur = []
        if cur:
            out.append(" ".join(cur))
    return [p for p in out if 40 <= wc(p) <= 500]


def _shingles(text: str):
    tk = profile.tokens(text)
    for i in range(len(tk) - RUN + 1):
        yield i, hashlib.sha1(" ".join(tk[i:i + RUN]).encode("utf-8")).digest()[:8]


def index(text: str) -> bytes:
    return b"".join(sorted({h for _, h in _shingles(text)}))


def overlaps(text: str, idx: bytes) -> list[str]:
    """Stretches of the text that repeat the source for eight words or more."""
    known = {idx[i:i + 8] for i in range(0, len(idx), 8)}
    tk, hit = profile.tokens(text), []
    for i, h in _shingles(text):
        if h in known:
            if hit and i <= hit[-1][1]:
                hit[-1][1] = i + RUN
            else:
                hit.append([i, i + RUN])
    return [" ".join(tk[a:b]) for a, b in hit]


def stats(paras: list[str]) -> dict:
    sents = [s for p in paras for s in profile.sentences(p) if wc(s) > 1]
    sl, words = [wc(s) for s in sents], sum(wc(p) for p in paras) or 1
    per = lambda pat, flags=0: round(1000 * sum(len(re.findall(pat, p, flags)) for p in paras) / words, 1)
    openers = Counter(m.group(1).lower() for s in sents if (m := OPEN.match(s)))
    n = len(sents) or 1
    return {
        "passages": len(paras), "words": words,
        "sentence_len": {"p10": profile.pct(sl, .1), "p50": profile.pct(sl, .5), "p90": profile.pct(sl, .9)},
        "short_sentence_share": round(100 * sum(1 for x in sl if x <= 6) / n), "long_sentence_share": round(100 * sum(1 for x in sl if x >= 35) / n),
        "paragraph_words": {"p10": profile.pct([wc(p) for p in paras], .1), "p50": profile.pct([wc(p) for p in paras], .5), "p90": profile.pct([wc(p) for p in paras], .9)},
        "sentences_per_paragraph": profile.pct([len(profile.sentences(p)) for p in paras], .5),
        "questions_per_100_sentences": round(100 * sum(1 for s in sents if s.rstrip().endswith("?")) / n, 1),
        "per_1000_words": {"commas": per(r","), "semicolons": per(r";"), "colons": per(r":"), "dashes": per(r"\u2014|\u2013| - "), "parentheses": per(r"\("),
                           "first_person": per(r"\b(I|me|my|we|our|us)\b"), "second_person": per(r"\b(you|your)\b", re.I), "quotations": per(r"[\"“]")},
        "sentence_openers": [{"word": w, "share": round(100 * c / n, 1)} for w, c in openers.most_common(10)],
        "starts_with_conjunction": round(100 * sum(c for w, c in openers.items() if w in ("and", "but", "or", "so", "yet", "nor")) / n, 1),
    }


def shape(st: dict) -> str:
    s, p, r = st["sentence_len"], st["paragraph_words"], st["per_1000_words"]
    return "\n".join([
        f"- Sentences: median {s['p50']} words, from {s['p10']} to {s['p90']}. {st['short_sentence_share']}% have six words or fewer, {st['long_sentence_share']}% have 35 or more. Mix them in that proportion.",
        f"- Paragraphs: median {p['p50']} words, from {p['p10']} to {p['p90']}, about {st['sentences_per_paragraph']} sentences each.",
        f"- {st['starts_with_conjunction']}% of sentences start with a conjunction. {st['questions_per_100_sentences']} in 100 sentences are questions.",
        f"- Per 1,000 words: {r['commas']} commas, {r['semicolons']} semicolons, {r['colons']} colons, {r['dashes']} dashes, {r['parentheses']} parentheses.",
        f"- First person {r['first_person']} per 1,000 words, second person {r['second_person']}, quotation marks {r['quotations']}.",
        "- Most common sentence openers: " + ", ".join(f"{o['word']} {o['share']}%" for o in st["sentence_openers"][:8]) + ".",
    ])


def fragments(paras: list[str], max_words: int, limit: int) -> list[str]:
    """Short turns of phrase the author repeats. Never longer than max_words."""
    if max_words < 2 or limit < 1:
        return []
    bank = profile.phrase_bank(paras[:4000], limit * 3)
    return [b["phrase"] for b in bank if 2 <= len(b["phrase"].split()) <= max_words][:limit]


DEVICES = ("Opening", "Building an argument", "Moving between points", "Using examples", "Sentence habits", "Ending")


def devices_prompt(author: str, genre: str, sample: list[str]) -> str:
    shown = "\n\n".join(f"[{i}]\n{p}" for i, p in enumerate(sample, 1))
    return (
        f"Below are {len(sample)} passages of {genre} writing by {author}.\n\n{shown}\n\n"
        "Describe the author's devices so that another writer could apply them to different material. One line each, in this exact form:\n\n"
        + "\n".join(f"- {d}: <one or two plain sentences>" for d in DEVICES) + "\n\n"
        "Rules: describe technique only, never content. Do not quote the passages and do not reuse any run of four or more words from them. "
        "Do not name people, places or works from the passages. No praise. Output only the six lines.\n")


def build(name: str, sources: list, author: str, genre: str, public_domain: bool, cfg: dict, model_name: str | None = None,
          out_root="lenses", fragment_words: int = 6, fragment_count: int = 20) -> dict:
    text = "\n\n".join(read_source(s) for s in sources)
    paras = passages(text)
    if len(paras) < 20:
        raise SystemExit(f"only {len(paras)} passages of running prose found; a lens needs at least 20")
    root = Path(out_root) / name
    root.mkdir(parents=True, exist_ok=True)
    idx, st = index(text), stats(paras)
    described = []
    if model_name:
        m = llm.model(cfg, model_name)
        sample = [" ".join(p.split()[:250]) for p in sorted(paras, key=lambda p: hash_id("lens", p[:80]))[:12]]
        out = llm.run([llm.job("devices", devices_prompt(author, genre, sample))], m, root / "work", "devices")
        for line in out["devices"].splitlines():
            mm = re.match(r"^\s*[-*]\s*([^:]{3,40}):\s*(.+)$", line)
            if mm and not overlaps(mm.group(2), idx):            # a line that repeats the source is dropped
                described.append(f"- {mm.group(1).strip()}: {mm.group(2).strip()}")
        shutil.rmtree(root / "work", ignore_errors=True)        # the job file holds passages; it must not stay in the pack
    frags = [f for f in fragments(paras, fragment_words, fragment_count)]
    manifest = {"name": name, "author": author, "genre": genre, "created": date.today().isoformat(),
                "distribution": "public domain" if public_domain else "private",
                "sources": [{"file": Path(s).name, "sha1": hashlib.sha1(Path(s).read_bytes()).hexdigest()[:12]} for s in sources],
                "passages": len(paras), "words": st["words"], "fragment_words": fragment_words}
    (root / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    (root / "stats.json").write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    (root / "devices.md").write_text("\n".join(described) + ("\n" if described else ""), encoding="utf-8")
    (root / "fragments.json").write_text(json.dumps(frags, ensure_ascii=False, indent=1), encoding="utf-8")
    (root / "index.bin").write_bytes(idx)
    return {**manifest, "devices": len(described), "fragments": len(frags), "index_runs": len(idx) // 8, "path": str(root)}


OVERLAP_PY = '''#!/usr/bin/env python3
"""Report any stretch of a text that repeats the lens source for eight words or more. Standard library only."""
import hashlib
import re
import sys
from pathlib import Path

RUN = 8
idx = (Path(__file__).resolve().parent / "index.bin").read_bytes()
known = {idx[i:i + 8] for i in range(0, len(idx), 8)}
text = sys.stdin.read() if len(sys.argv) < 2 or sys.argv[1] == "-" else Path(sys.argv[1]).read_text(encoding="utf-8")
tk = re.findall(r"[^\\W_]+(?:['\u2019][^\\W_]+)?", re.sub(r"https?:\\S+", " ", text.lower()))
hit = []
for i in range(len(tk) - RUN + 1):
    if hashlib.sha1(" ".join(tk[i:i + RUN]).encode("utf-8")).digest()[:8] in known:
        if hit and i <= hit[-1][1]:
            hit[-1][1] = i + RUN
        else:
            hit.append([i, i + RUN])
for a, b in hit:
    print("repeats the source:", " ".join(tk[a:b]))
sys.exit(1 if hit else 0)
'''


def load(lens_dir) -> dict:
    root = Path(lens_dir)
    if not (root / "index.bin").exists():
        raise SystemExit(f"no lens at {root}. Run `voiceforge lens build` first, or check the path.")
    lens = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    lens["stats"] = json.loads((root / "stats.json").read_text(encoding="utf-8"))
    lens["devices"] = (root / "devices.md").read_text(encoding="utf-8").strip()
    lens["fragments"] = json.loads((root / "fragments.json").read_text(encoding="utf-8"))
    lens["index"] = (root / "index.bin").read_bytes()
    return lens


def skill(lens: dict, scripts: bool) -> str:
    a, g = lens["author"], lens["genre"]
    slug = re.sub(r"[^a-z0-9]+", "-", lens["name"].lower()).strip("-")
    desc = (f"Reshape text the user wrote so it is built the way {a}'s {g} writing is built: rhythm, structure and devices only. "
            f"Use when asked to apply the {a} lens to a draft. Keeps the user's facts. Never quotes {a} and never signs as {a}.")
    check = " If you can run scripts, save the result to a file, run `python scripts/overlap.py <file>` and rewrite any sentence it reports." if scripts else ""
    private = ("This lens was built from work that is in copyright. It is for the owner's private use and must not be shared or published."
               if lens["distribution"] == "private" else "This lens was built from work in the public domain.")
    parts = [
        f"---\nname: lens-{slug}\ndescription: {json.dumps(desc, ensure_ascii=False)}\n---\n",
        f"# The {a} lens\n\nThis skill reshapes text the user wrote so it moves the way {a}'s {g} writing moves. It changes how the text is built, never what it says.\n",
        "## Rules\n\n"
        "1. Work only on text the user gives. Keep every fact, name, number and claim. Add none.\n"
        f"2. Apply the measured shape and the devices below. Do not take subject matter, opinions, characters or settings from {a}.\n"
        f"3. Never quote {a}. Never reproduce a sentence from {a}'s work, from this file or from memory. The turns of phrase listed below show the manner; use at most a few and never string them together.\n"
        f"4. Never sign as {a}, never present the result as written by {a}, and never speak as {a}. The result is the user's text.\n"
        f"5. Asked to write something new \"as {a}\" with no text from the user, ask for the user's draft or notes first.\n"
        f"6. Return the reshaped text, then one line naming the devices applied.{check}\n",
        "## Measured shape\n\n" + shape(lens["stats"]) + "\n",
    ]
    if lens["devices"]:
        parts.append("## Devices\n\n" + lens["devices"] + "\n")
    if lens["fragments"]:
        parts.append(f"## Turns of phrase\n\nRecurring, {lens.get('fragment_words', 6)} words at most each: " + ", ".join(f'"{f}"' for f in lens["fragments"]) + ".\n")
    parts.append("## Distribution\n\n" + private + "\n")
    return "\n".join(parts)


def compile_lens(lens_dir, out_dir) -> dict:
    lens = load(lens_dir)
    name = "lens-" + re.sub(r"[^a-z0-9]+", "-", lens["name"].lower()).strip("-")
    folder = Path(out_dir) / "lens" / name
    (folder / "scripts").mkdir(parents=True, exist_ok=True)
    (folder / "SKILL.md").write_text(skill(lens, scripts=True), encoding="utf-8")
    (folder / "scripts" / "overlap.py").write_text(OVERLAP_PY, encoding="utf-8")
    (folder / "scripts" / "index.bin").write_bytes(lens["index"])
    single = Path(out_dir) / "lens" / f"{name}.md"
    single.write_text(skill(lens, scripts=False), encoding="utf-8")
    archive = Path(out_dir) / "lens" / f"{name}.skill"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(folder.rglob("*")):
            if f.is_file():
                z.write(f, f"{name}/{f.relative_to(folder)}")
    return {"folder": str(folder), "archive": str(archive), "single": str(single), "distribution": lens["distribution"]}
