# Voiceforge

Turns a person's own writing into a voice pack, and compiles that pack into skills so AI assistants draft the way that person writes.

Status: first version, 0.1.0. It reads four kinds of export, measures the writing, and produces a skill for Claude, a single-file skill for Grok Bot and a plain system prompt. The design is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

Everything runs on your machine. The corpus, the review list, the packs and the compiled skills are git-ignored and never belong in this repository.

# What it does

1. **Ingest** reads your exports and keeps only text you typed. Quoted history, signatures, forwarded text and other people's messages are stripped. What you were replying to is kept as a short excerpt.
2. **Review** flags text that looks AI-drafted or does not represent you, and writes a list you can correct.
3. **Pack** measures the kept text per register and language: length, greetings, sign-offs, sentence shape, punctuation, repeated phrases, and your own rate for each AI marker.
4. **Compile** writes the skills, with your real messages inside as examples.
5. **Check** compares any draft with your measured baseline and reports what deviates. It never rewrites.

Registers: email, direct messages, comments, posts, chat. One profile per register and language.

# Quick start

Python 3.11 or newer. No dependencies.

```bash
pip install -e .
cp voiceforge.example.toml voiceforge.toml     # fill in your name and addresses

voiceforge ingest \
  --gmail exports/Sent.mbox \
  --chats exports/claude/conversations.json \
  --chats exports/chatgpt/conversations.json \
  --linkedin exports/linkedin.zip \
  --telegram exports/telegram/result.json

voiceforge review                              # writes review.tsv and prints a summary
# edit review.tsv: put y or n in the first column to override a row
voiceforge review --apply review.tsv

voiceforge pack                                # writes packs/<name>
voiceforge compile --pack packs/<name>         # writes out/
```

Ingest can be run again with more sources at any time. Records are merged by id and your review decisions are kept.

# Getting the exports

| Source | How | File to pass |
| --- | --- | --- |
| Gmail | Google Takeout, Mail only, choose the Sent label | the `.mbox` file |
| Claude | Settings, Privacy, Export data | `conversations.json` |
| ChatGPT | Settings, Data controls, Export data | `conversations.json` |
| LinkedIn | Settings, Data privacy, Get a copy of your data: Messages, Comments, Shares | the zip or the unpacked folder |
| Telegram | Telegram Desktop, Settings, Advanced, Export Telegram data, format JSON, no media | `result.json` |

For Telegram, export only the chats where you write as yourself. For LinkedIn and Telegram, `own_names` in the config must match your name exactly as the export spells it.

# The review step

Text is set aside by default when it carries one of these flags:

| Flag | Meaning |
| --- | --- |
| `ai:<marker>` | an AI marker from the marker base that is used for filtering |
| `after_cutoff` | written after the cut-off date for its register and longer than `short_words` |
| `pasted` | a chat turn that is mostly pasted material |
| `long` | too long to be a short message |
| `duplicate`, `tiny` | repeated or empty of content |

The cut-off exists because recent text is the most likely to be AI-drafted, and a voice pack built on AI drafts teaches the skill the wrong voice. Set the dates in `voiceforge.toml`.

# What comes out

```text
out/
  claude/voice-<name>/          skill folder: SKILL.md plus one reference file per register
  claude/voice-<name>.skill     the same folder zipped, for upload
  grok-bot/SKILL.md             one file with profiles and examples inline
  grok-bot/INSTALL.md           how to save it as a private skill on a Bot
  generic/system-prompt.md      the same text without a header, for any other assistant
```

Every skill has three modes. Draft writes from your examples and numbers. Correct fixes spelling and grammar in text you wrote and changes nothing else. Check reports how a text deviates from your baseline.

The skills contain your real messages. Treat the `out/` folder as private.

# Checking a draft

```bash
voiceforge check --pack packs/<name> --register email --lang en draft.txt
```

Hard findings: an AI marker you never use, a length above your usual range, the wrong language, a sentence copied from an example. Soft findings: a greeting or sign-off you do not use, sentence structure far from yours.

# The marker base

`voiceforge/data/markers.json` holds AI markers and human markers. Each entry has its level, language, evidence type, source and the date it was last verified. A marker is never an absolute ban: your own rate is measured, and a draft is compared with that. Vocabulary markers decay within a model generation and are labelled as weak evidence.

# Limits

- A skill cannot force a voice. Drafting from samples closes most of the style gap, not all of it. The Correct mode exists for text that has to be fully yours.
- This version has no evaluation harness. A share of the records is held out in each register (`heldout.jsonl`) for it, and until then the skills are judged by reading the drafts.
- Structural markers use simple proxies, not a parser.
- Russian relies on your own baseline only. There is little published evidence on AI markers in Russian.
- Some providers watermark model output. Style work does not affect that.

# Layout

```text
voiceforge/
  adapters.py     Gmail mbox, Claude and ChatGPT exports, LinkedIn export, Telegram export
  clean.py        mail cleaning
  markers.py      marker base loader and scoring
  pipeline.py     flags, review list, pack building
  profile.py      measurements and the rendered profile
  compile.py      targets
  check.py        draft check
  cli.py          command line
tests/            synthetic exports for all four sources and an end-to-end test
```

# Tests

```bash
python -m unittest tests.test_pipeline
```

The fixtures are synthetic. No real data is in the repository.

# Next

Contrast examples (a model's default draft next to the real text), the evaluation harness, an MCP runtime, learning from edits, more targets, author lenses from books and articles, and the marker base as its own repository.
