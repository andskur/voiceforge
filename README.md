# Voiceforge

Turns a person's own writing into a voice pack, and compiles that pack into skills so AI assistants draft the way that person writes.

Status: 0.2.0. It reads four kinds of export, measures the writing, and produces a skill for Claude, a single-file skill for Grok Bot and a plain system prompt. It can also build default-against-real pairs with a model and measure the result on messages the skill has never seen. The design is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

Ingest, review, pack, compile and check run on your machine and call nothing. The two optional steps, contrast and eval, send messages to the model you name. The corpus, the review list, the packs and the compiled skills are git-ignored and never belong in this repository.

# What it does

1. **Ingest** reads your exports and keeps only text you typed. Quoted history, signatures, forwarded text and other people's messages are stripped. What you were replying to is kept as a short excerpt.
2. **Review** flags text that looks AI-drafted or does not represent you, and writes a list you can correct.
3. **Pack** measures the kept text per register and language: length, greetings, sign-offs, sentence shape, punctuation, repeated phrases, and your own rate for each AI marker.
4. **Contrast** (optional, needs a model) has a model write some of your real messages again from a brief, and stores its default draft next to what you wrote, with the difference in two sentences.
5. **Compile** writes the skills, with your real messages and the contrast pairs inside.
6. **Eval** (optional, needs a model) has a model write the held-out messages again, with and without the skill, and measures both against what you really wrote.
7. **Check** compares any draft with your measured baseline and reports what deviates. It never rewrites.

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

With a model set up (see [Models](#models)):

```bash
voiceforge contrast --pack packs/<name> --model grok     # default-against-real pairs
voiceforge compile  --pack packs/<name>                  # again, so the pairs are in the skills
voiceforge eval     --pack packs/<name> --model grok --targets grok-bot --dry-run   # what it would send
voiceforge eval     --pack packs/<name> --model grok --targets grok-bot --judge claude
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
  grok-bot/SKILL.md             one file with profiles, contrast pairs and examples inline
  grok-bot/INSTALL.md           how to save it as a private skill on a Bot
  generic/system-prompt.md      the same text without a header, for any other assistant
```

Every skill has three modes. Draft writes from your examples and numbers. Correct fixes spelling and grammar in text you wrote and changes nothing else. Check reports how a text deviates from your baseline.

The skills contain your real messages. Treat the `out/` folder as private.

# Models

Contrast and eval need a model. Add one or more to `voiceforge.toml`:

```toml
[models.grok]
provider = "openai"                 # any OpenAI-compatible chat completions API
base_url = "https://api.x.ai/v1"
model = "grok-4.7"
key_env = "XAI_API_KEY"             # the name of the environment variable that holds the key
family = "grok"

[models.claude]
provider = "anthropic"
model = "claude-sonnet-5-5"
key_env = "ANTHROPIC_API_KEY"
family = "claude"
```

| Provider | Calls |
| --- | --- |
| `anthropic` | the Anthropic Messages API |
| `openai` | `POST <base_url>/chat/completions`, which xAI, OpenAI, OpenRouter and local servers such as Ollama accept |
| `responses` | `POST <base_url>/responses`, for services that have retired chat completions |
| `command` | a program on your machine: the prompt goes to standard input, the answer is read from standard output |
| `manual` | nothing. The jobs are written to a file and the command stops until the answers are in |

- Keys are read from the environment. They are never read from the config file and never written anywhere.
- `family` says whose default a contrast pair shows. The Grok Bot skill prefers pairs made by a `grok` model, the Claude skill prefers `claude`. Run contrast once per family you use.
- `command` runs in an empty folder. `{system_file}` and `{prompt_file}` in the command are replaced by file paths. Without `{system_file}`, the skill text is put in front of the prompt. Example for Claude Code: `command = ["claude", "-p"]`. Claude Code loads your own skills and instructions in that mode, so if your voice skill is installed there, the default arm of an evaluation is not a clean default.
- `--model manual` needs no entry. It writes `<stage>.jobs.jsonl`, each line with `id`, `system` and `prompt`, and waits for `<stage>.responses.jsonl` with one `{"id": ..., "output": ...}` line per job. Run the same command again to continue. Give each stage to a fresh conversation, because the draft stage must not have seen the real messages from the brief stage.
- Every answer is saved as it arrives. A run that stops halfway continues where it stopped, and nothing is asked twice.

What leaves your machine: for each sampled message, the message itself and the excerpt it replies to (brief step), then the brief, the excerpt and, for skill arms, the whole skill text (draft step). Use `--dry-run` on eval to see the number of calls and the amount of text first.

# Contrast pairs

```bash
voiceforge contrast --pack packs/<name> --model grok [--per-group 4]
voiceforge compile --pack packs/<name>
```

For a few bank messages per register and language, replies first, three model steps run with a fresh context each:

1. **Brief**: the model reads your message and states what it says, with none of its wording.
2. **Draft**: the model writes the message from the brief alone, with no voice material. This is its default.
3. **Explain**: the model sees both and says in two sentences what you do differently.

The result is `packs/<name>/registers/<register>.<lang>/contrast.jsonl`. Compile puts the pairs in front of the plain examples: all of them in the Claude reference files, and as many as the character budget allows in single-file targets (`inline_contrast`, default 2 per register). A message shown in a pair is not repeated as a plain example. Pairs come from the bank only, never from the held-out messages.

# Evaluation

```bash
voiceforge eval --pack packs/<name> --model grok --targets grok-bot,generic --judge claude
```

For each held-out message the model gets the brief and the excerpt being answered, and writes the message again: once with no voice material (the default arm) and once per target. The real message and every draft are then measured the same way.

| Column | Meaning |
| --- | --- |
| Hard fails | share of drafts with at least one hard finding from `voiceforge check` |
| Soft flags per draft | average number of soft findings |
| Length against real | median of draft words divided by the words of your real message |
| Style score | closeness to your nearest real messages, 0 to 1, with topic words masked |
| Gap closed | how far the arm moved the style score from the default row to the real text row |
| Taken for the author | with `--judge`: how often a model, shown three of your messages and a pair, picked the draft over your real message. 50% means it cannot tell |

The real text row and the default row are the two anchors. A number for a skill arm means something only between them. When the style score does not separate your real text from default drafts in a register, the gap is printed as "n/a" for that row.

Output, under `packs/<name>/eval/<run>/`:

```text
results.md        the table, overall and per register, with the most common hard fails
results.json      the same numbers
drafts.jsonl      every draft of every arm next to the real message
blind.md          pairs of real message and draft in random order, for a person who knows you
blind-key.json    which one of each pair is real
```

Targets: `generic`, `grok-bot`, `claude` (the skill plus the one reference file it would read), and `installed`.

`installed` sends no skill text and asks the assistant to use the voice skill it already has. It is the way to measure a real Grok Bot, which has no API:

```bash
voiceforge eval --pack packs/<name> --model manual --targets installed --baseline-from <earlier run> --run grokbot
```

That writes the draft jobs to a file. Give the file to the Bot that has the skill, ask it to answer every job and return the responses file, put that file where the message says, and run the command again. `--baseline-from` reuses the default drafts of an earlier run so the table still has its lower anchor.

Other options: `--limit` (held-out messages per register and language, default 10), `--run` (folder name, default date and model), `--no-baseline`, `--dry-run`.

# Checking a draft

```bash
voiceforge check --pack packs/<name> --register email --lang en draft.txt
```

Hard findings: an AI marker you never use, a length above your usual range, the wrong language, a sentence copied from an example. Soft findings: a greeting or sign-off you do not use, sentence structure far from yours.

# The marker base

`voiceforge/data/markers.json` holds AI markers and human markers. Each entry has its level, language, evidence type, source and the date it was last verified. A marker is never an absolute ban: your own rate is measured, and a draft is compared with that. Vocabulary markers decay within a model generation and are labelled as weak evidence.

# Limits

- A skill cannot force a voice. Drafting from samples closes most of the style gap, not all of it. The Correct mode exists for text that has to be fully yours.
- The evaluation measures drafts written from a brief. A brief hands the model the content, so the numbers describe style, not whether the model would have decided what you decided.
- The style score is a stdlib measure over function words, punctuation, casing and rhythm. The architecture calls for an authorship-embedding model, which is not built. Trust the score only where the real text row and the default row are clearly apart.
- A model judge is not a human reader. The blind sheet exists for that.
- A register holds out a tenth of its records, 20 at most. A register with fewer than 10 records has none and is not evaluated.
- The calls to the Anthropic, xAI and other APIs are tested against a local stand-in, not against the live services.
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
  llm.py          model providers, job files, resume
  contrast.py     brief, default draft and explanation steps
  style.py        style score
  evaluate.py     evaluation on the held-out records
  cli.py          command line
tests/            synthetic exports for all four sources, a stand-in model, end-to-end tests
```

# Tests

```bash
python -m unittest tests.test_pipeline tests.test_models
```

The fixtures are synthetic and the model is a stand-in script. No real data is in the repository and the tests call no service.

# Next

A model-written profile of moves (how you ask, agree, decline and close), an authorship-embedding score, an MCP runtime, learning from edits, more targets, author lenses from books and articles, and the marker base as its own repository.
