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

Put every export in an `exports/` folder inside the repository. That folder is git-ignored. None of the exports needs attachments, photos or other media, and leaving them out makes each one much smaller and faster.

| Source | Wait | What voiceforge reads | Flag |
| --- | --- | --- | --- |
| Gmail | minutes to hours | mail you sent | `--gmail` |
| Claude | minutes | your own messages in chats | `--chats` |
| ChatGPT | minutes | your own messages in chats | `--chats` |
| LinkedIn | minutes for messages, about a day for the rest | your messages, comments and posts | `--linkedin` |
| Telegram | minutes | your own messages in the chats you pick | `--telegram` |

## Gmail

Uses Google Takeout, which exports mail as an mbox file.

1. Sign in to the Google account and open [takeout.google.com](https://takeout.google.com).
2. Click **Deselect all** at the top of the product list.
3. Scroll to **Mail** and tick it.
4. Click the button under it that reads **All Mail data included**. Untick **Include all messages in Mail**, tick only **Sent**, and confirm. Without this step you get your whole mailbox, which works but is far larger.
5. Scroll to the bottom and click **Next step**.
6. Keep **Send download link via email**, frequency **Export once**, file type **.zip**. Pick a file size of 4 GB or more so the mail is not split across files.
7. Click **Create export**. Google emails a link when it is ready. Small mailboxes take minutes, large ones can take hours.
8. Download and unzip. The file is at `Takeout/Mail/Sent.mbox`. Move it to `exports/`.

```bash
voiceforge ingest --gmail exports/Sent.mbox
```

Notes:

- For a second mailbox, repeat the steps in that account and pass `--gmail` twice. List both addresses in `own_emails`.
- If you exported the whole mailbox instead, pass that file. Voiceforge keeps only messages that carry the Sent label or come from an address in `own_emails`.
- Google limits how many mail exports an account can start per day. If the button is refused, wait a day.
- A Workspace administrator can switch Takeout off. If Mail is missing from the list, ask the administrator.

## Claude

1. Open Claude on the web or in the desktop app. The export is not offered in the phone apps.
2. Open **Settings**, then **Privacy**.
3. Click **Export data**.
4. Wait for the email with the download link, then download and unzip.
5. Move `conversations.json` to `exports/claude/`.

```bash
voiceforge ingest --chats exports/claude/conversations.json
```

Notes:

- On a Team or Enterprise plan the button appears only after an owner allows members to export their own data.
- Voiceforge reads only your own turns. Claude's answers are ignored. Turns that are mostly pasted material (code blocks, long pastes) are flagged `pasted` and set aside.

## ChatGPT

1. Sign in at [chatgpt.com](https://chatgpt.com).
2. Open the profile menu, then **Settings**, then **Data controls**.
3. Under **Export data**, click **Export**, then **Confirm export**.
4. Wait for the email. The link in it expires after 24 hours, so download promptly.
5. Unzip and move `conversations.json` to `exports/chatgpt/`.

```bash
voiceforge ingest --chats exports/chatgpt/conversations.json
```

Notes:

- A large account can get several numbered conversation files instead of one. Pass each with its own `--chats`.
- The export is not offered for Business or Enterprise workspaces.
- `--chats` accepts both formats. Voiceforge tells Claude and ChatGPT files apart by their content.

## LinkedIn

Comments and posts are only in the larger archive, so request that one. The quick category list has messages but not comments or posts.

1. On linkedin.com, click **Me** in the top bar, then **Settings & Privacy**.
2. Open **Data privacy** in the left column.
3. Under **How LinkedIn uses your data**, click **Get a copy of your data**.
4. Choose the larger data archive (the first option, the one that includes connections, messages, posts and more).
5. Click **Request archive** and confirm your password if asked.
6. LinkedIn sends two emails. The first arrives within minutes with a partial archive that already holds `messages.csv`. The second arrives within about a day with the complete archive.
7. Download the complete archive from the same page while the link is valid, which is 72 hours. Move the zip to `exports/`. There is no need to unzip it.

```bash
voiceforge ingest --linkedin exports/Complete_LinkedInDataExport.zip
```

Notes:

- Voiceforge reads three files and ignores the rest: `messages.csv` (direct messages), `Comments.csv` (your comments) and `Shares.csv` (your posts).
- To start sooner, run ingest on the first, partial archive for the messages, then run it again on the complete one. Records are merged, nothing is duplicated.
- In `messages.csv` your own messages are found by the FROM column. Open the file, check how your name is spelled there, and put exactly that in `own_names`.
- Sponsored messages and InMail from others are not yours and are skipped, since their FROM is someone else.

## Telegram

Needs Telegram Desktop from [desktop.telegram.org](https://desktop.telegram.org). The "Telegram" app from the Mac App Store has no export, and neither do the phone apps.

Export only the chats where you write as yourself. Two ways:

### One chat at a time

1. Open the chat in Telegram Desktop.
2. Click the three dots at the top right, then **Export chat history**.
3. Untick every media type (photos, videos, voice messages, stickers, files).
4. Set **Format** to **Machine-readable JSON**.
5. Pick the folder and click **Export**.
6. The result is a folder with `result.json`. Move the folder to `exports/telegram/` and give it a name you recognise.

### Several chats at once

1. Open **Settings**, then **Advanced**, then **Export Telegram data**.
2. Keep **Account information** ticked. Voiceforge uses it to tell which messages are yours.
3. Under chats, tick **Personal chats** and, if you want them, **Private groups**. Untick bots, public groups and channels.
4. Untick every media type.
5. Set the format to **Machine-readable JSON** and click **Export**.
6. Move the resulting folder to `exports/telegram/`.

```bash
voiceforge ingest --telegram exports/telegram/result.json
# several single-chat exports:
voiceforge ingest --telegram exports/telegram/anna/result.json --telegram exports/telegram/team/result.json
```

Notes:

- If you logged in to Telegram Desktop recently, Telegram makes you wait 24 hours before exporting, or confirm the request from another device.
- A single-chat export has no account information, so your messages are matched by display name. Put your Telegram display name in `own_names`, spelled as it appears in the chat.
- Forwarded messages and messages sent through bots are skipped, since you did not type them.
- The several-chats export includes every personal chat. Look through the review list before packing and set aside any chat that does not sound like you.

## After the exports

Run ingest once with everything, or once per source as each export arrives:

```bash
voiceforge ingest \
  --gmail exports/Sent.mbox \
  --chats exports/claude/conversations.json \
  --chats exports/chatgpt/conversations.json \
  --linkedin exports/Complete_LinkedInDataExport.zip \
  --telegram exports/telegram/result.json
```

The summary table shows, per register and language, how many records came in, how many are kept, and why the rest were set aside. If a source shows zero records, the usual cause is a name or address in `voiceforge.toml` that does not match the export.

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
