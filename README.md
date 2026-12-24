# Voiceforge

Turns a person's own writing into a voice pack, and compiles that pack into skills so AI assistants draft the way that person writes.

Status: 0.5.0, MIT licence. Every part of the design in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) is built. It has been tested on generated data only: ten end-to-end rounds, then three simulated users with exports written in the vendors' real layouts, who ran everything from this README ([docs/E2E.md](docs/E2E.md) has the record). It has not yet run on a real person's exports, a live model service or a real mailbox, so expect to report something on your first run. [What is tested and what is not](#what-is-tested-and-what-is-not) has the list.

Ingest, review, pack, learn, compile, install, check and the MCP server run on your machine and call nothing. Five steps send text to the model you name: contrast, moves, eval, desk, and a lens built with `--model`. Your corpus, packs and compiled skills live in a workspace folder of your own, never in this repository. [SECURITY.md](SECURITY.md) says what is stored where and what leaves your machine.

# What it does

1. **Ingest** reads your exports and keeps only text you typed. Quoted history, signatures, forwarded text and other people's messages are stripped. What you were replying to is kept as a short excerpt.
2. **Review** flags text that looks AI-drafted or does not represent you, and writes a list you can correct.
3. **Pack** measures the kept text per register and language: length, greetings, sign-offs, sentence shape, punctuation, formal or informal address, repeated phrases, and your own rate for each AI marker.
4. **Contrast** and **moves** (optional, need a model) add default-against-real pairs and a short profile of how you ask, agree, decline and close.
5. **Learn** turns drafts you edited into corrections and counted rules.
6. **Compile** writes the skills and the other targets. **Install** puts them where an agent reads them.
7. **Eval** (optional, needs a model) rewrites held-out messages with and without the skill and measures both against what you really wrote.
8. **Check** compares any draft with your measured baseline. The **MCP server** gives an assistant the same things at the moment it drafts.
9. **Desk** drafts a reply to every message that waits, from a queue file or straight from a mailbox. Drafts only.
10. **Lens** builds a style lens from an author's books or articles, to reshape your own text.

Registers: `email`, `dm` (direct messages), `comment`, `post`, `chat` (what you type to assistants), `xpost`, `xreply` and `dev` (commit messages, pull request descriptions, review comments, issues). One profile per register and language.

# Install

You need Python 3.11 or newer and git. Check with `python3 --version`. If it is older or missing, get Python from [python.org/downloads](https://www.python.org/downloads/). All commands below are typed into a terminal (Terminal on a Mac, PowerShell or Windows Terminal on Windows).

```bash
git clone https://github.com/andskur/voiceforge
cd voiceforge
python3 -m pip install .
voiceforge --help
```

Voiceforge has no dependencies. If `pip` refuses to install into the system Python, use `pipx install .`, or a virtual environment: `python3 -m venv .venv`, then `.venv/bin/pip install .`, and from then on call the program as `.venv/bin/voiceforge` (on Windows `.venv\Scripts\voiceforge`) or activate the environment first. Where this page writes `python`, type `python3` if that is what your system calls it.

# Quick start

Everything about you lives in a workspace folder that `init` makes. Run every later command from inside it.

```bash
voiceforge init ~/voice --owner "Your Name"
cd ~/voice
```

Open `voiceforge.toml` in a plain text editor (TextEdit, Notepad, VS Code) and fill in the first lines. Keep the straight quotes:

```toml
own_emails = ["you@example.com", "you@work.example"]    # every address you send mail from
own_names = ["Your Name", "Your Name As Telegram Shows It"]   # every spelling the exports use

[pack]
name = "yourname"            # one short word. The commands below call it <name>: type it without the angle brackets
```

Put your exports into the `exports` folder of the workspace ([Getting the exports](#getting-the-exports) says how to get each one), then read them. Give only the sources you have:

```bash
voiceforge ingest --gmail exports/Sent.mbox --linkedin exports/Complete_LinkedInDataExport.zip
voiceforge ingest --telegram exports/telegram/result.json        # more sources can be added at any time
```

All the sources: `--gmail`, `--chats` (Claude and ChatGPT), `--linkedin`, `--telegram`, `--x`, `--github` and `--text`. Each can be given several times.

```bash
voiceforge review                              # writes review.tsv and prints a summary
voiceforge review --apply review.tsv           # after you edited the list (see "The review step")
voiceforge pack                                # writes packs/<name>
voiceforge compile --pack packs/<name>         # writes out/
```

Ingest prints how many records each source gave, and a note when a source gave none: it names the addresses or names it saw in the file, so you can see what to put in the config. Records are merged by id, your review decisions are kept, and reading the same file again drops records it no longer gives (for example after you corrected the config).

With a model set up (see [Models](#models)):

```bash
voiceforge contrast --pack packs/<name> --model grok     # default-against-real pairs
voiceforge compile  --pack packs/<name>                  # again, so the pairs are in the skills
voiceforge eval     --pack packs/<name> --model grok --targets grok-bot --dry-run   # what it would send
voiceforge eval     --pack packs/<name> --model grok --targets grok-bot --judge claude
voiceforge moves    --pack packs/<name> --model grok     # how you ask, agree, decline and close
```

Day to day, once a skill is in use:

```bash
voiceforge install --pack packs/<name> --host claude-code --host grok-build   # the skill folder, where each agent looks for it
voiceforge learn   --pack packs/<name>                   # read the feedback inbox: corrections and rules
voiceforge compile --pack packs/<name>                   # the next version of every target
```

## The workspace

`voiceforge init` makes a folder with `voiceforge.toml`, `data/`, `packs/`, `inbox/`, `lenses/` and `exports/`, readable only by your own account, and starts a git repository in it. The workspace holds real messages, so if you push it anywhere, push it to a private repository. Its `.gitignore` leaves out raw exports and compiled skills, which can be rebuilt, and keeps the corpus, the packs, the evaluation results and the feedback inbox under version control.

`ingest`, `review` and `pack` refuse to run in a folder that has no `voiceforge.toml`, so a command typed in the wrong folder does not start a second corpus.

# Getting the exports

Put every export in the `exports/` folder of your workspace. That folder is git-ignored. None of the exports needs attachments, photos or other media, and leaving them out makes each one much smaller and faster.

| Source | Wait | What voiceforge reads | Flag |
| --- | --- | --- | --- |
| Gmail | minutes to hours | mail you sent | `--gmail` |
| Claude | minutes | your own messages in chats | `--chats` |
| ChatGPT | minutes | your own messages in chats | `--chats` |
| LinkedIn | minutes for messages, about a day for the rest | your messages, comments and posts | `--linkedin` |
| Telegram | minutes | your own messages in the chats you pick | `--telegram` |
| X | hours to days | your posts, replies and long posts | `--x` |
| GitHub | none | your commit messages, pull requests, issues, review comments | `--github` |
| Text files | none | anything else you typed | `--text` |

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
7. Download the complete archive from the same page while the link is valid, which is 72 hours. Move the zip to `exports/`. There is no need to unzip it; an unzipped folder works too.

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
6. The result is a folder with `result.json`. Move the folder to `exports/telegram/` and give it a name you recognise. Pass either the folder or the `result.json` inside it.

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

## X

1. On x.com, click **More**, then **Settings and privacy**, then **Your account**.
2. Click **Download an archive of your data**, confirm your password and the code X sends you.
3. Click **Request archive**. X emails you and shows a notification when it is ready. That takes from a few hours to a few days.
4. Download the zip and move it to `exports/`. There is no need to unzip it.

```bash
voiceforge ingest --x exports/x-archive.zip
```

Notes:

- Voiceforge reads `data/tweets.js` and, in a large archive, `data/tweets-part1.js` and the files after it. Posts go to the `xpost` register and replies to `xreply`. A reply to yourself is part of a thread and counts as a post. Reposts are skipped, and so are the leading @names of a reply and the shortened links.
- Long posts written in the long-post editor are read from `data/note-tweet.js` into the `post` register, and the shortened copy of each in `tweets.js` is skipped. That reader is written from the known layout of the file and has not seen a real one.
- Pass the zip, the unpacked folder, or `data/tweets.js` inside the unpacked folder. All three read the whole archive.

## GitHub

Two kinds of input, both passed with `--github`.

Commit messages come from a local clone. Only commits by an address in `own_emails` or a name in `own_names` are read:

```bash
voiceforge ingest --github ~/code/repo-one --github ~/code/repo-two
```

Pull requests, issues and review comments come from JSON saved with the GitHub command line tool:

```bash
mkdir -p exports/github
gh api --paginate "search/issues?q=author:@me+type:pr"    --jq '.items[]' > exports/github/prs.jsonl
gh api --paginate "search/issues?q=author:@me+type:issue" --jq '.items[]' > exports/github/issues.jsonl
# review comments, one repository at a time:
gh api --paginate "repos/OWNER/REPO/pulls/comments" --jq '.[] | select(.user.login=="YOUR_LOGIN")' > exports/github/reviews-REPO.jsonl

voiceforge ingest --github exports/github/prs.jsonl --github exports/github/issues.jsonl --github exports/github/reviews-REPO.jsonl
```

Notes:

- Everything lands in the `dev` register.
- A commit with an AI co-author line (Claude, Copilot, Cursor, Codex and similar) is flagged `ai:coauthored` and set aside. Merge commits, version bumps and reverts are skipped.
- Commits made in GitHub's web editor carry a `users.noreply.github.com` address. Ingest names the authors it did not read, so you can add yours to `own_emails`.
- Bodies that are mostly code are flagged `pasted`. Markdown in a pull request or an issue is normal and is not held against it.
- The JSON files are read as they are. Filter them to your own items before saving, as the commands above do.

## Text files

Anything else you typed by hand, as `.txt` or `.md`:

```bash
voiceforge ingest --text post=exports/posts --text email=exports/old-mail.txt
```

The part before `=` is the register and must be one of the eight listed under [What it does](#what-it-does). A folder is read file by file. A line of three dashes splits one file into several texts. A text file carries no date of writing, so the cut-off date does not apply to it: leave out files a model helped write.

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

`review.tsv` is a tab-separated table: open it in a spreadsheet program (LibreOffice, Numbers, Excel through its import dialog with UTF-8) or a text editor. To override a row, put `y` (keep) or `n` (set aside) in its first column, save it under the same name and in the same format, and run `voiceforge review --apply review.tsv`. Values that are not understood are reported, not guessed. The `source` and `conversation` columns let you sort by where a text came from and set a whole chat aside.

A message too short to show its language (a bare "ok") is filed under the language of the conversation it came from.

The review list has a `provenance` column: `typed` for text that is kept as yours, `AI-drafted` for text with an AI marker or an AI co-author line, `unknown` for long recent or pasted text. Text you edited after a model wrote it is never in the corpus. It lives in the feedback inbox.

The cut-off exists because recent text is the most likely to be AI-drafted, and a voice pack built on AI drafts teaches the skill the wrong voice. Set the dates in `voiceforge.toml`.

# What comes out

```text
out/
  claude/voice-<name>/          skill folder: SKILL.md, one reference file per register, helper scripts
  claude/voice-<name>.skill     the same folder zipped, for upload
  grok-bot/SKILL.md             one file with profiles, pairs and examples inline, filled to the character budget
  grok-bot/INSTALL.md           how to save it as a private skill on a Bot
  generic/system-prompt.md      the same text without a header, for any other assistant
  chatgpt/                      custom instructions, project instructions, a knowledge file, INSTALL.md
  card/card.md                  a compact card for instruction fields with a character limit (1,500 by default)
  instructions/                 the same short block as AGENTS.md, CLAUDE.md, GEMINI.md, a Cursor rule and Copilot instructions
  api/system.md, messages.json  a system prompt plus few-shot message arrays per register
```

Every skill has four modes. Draft writes from your examples and numbers. Correct fixes spelling and grammar in text you wrote and changes nothing else. Check reports how a text deviates from your baseline. Learn records a draft together with the text you kept.

The skills contain your real messages. Treat the `out/` folder as private.

## The skill folder

The folder follows the Agent Skills format, so the same folder works in every agent that reads it. It carries its own copy of the checker and the example search in `scripts/`, with no install needed:

```bash
python scripts/voice.py examples --register email --lang en --situation "the message being answered"
python scripts/voice.py check    --register email --lang en draft.txt
python scripts/voice.py log      --register email --lang en --draft-file draft.txt --final-file sent.txt
```

An agent that can run scripts gets the real messages closest to the one it is answering. An agent that cannot reads the reference file, which holds the full bank.

## Greeting and sign-off per recipient

Pack records, per register, which greeting and sign-off you use with each person you wrote to three times or more, and with each mail domain where your forms differ from your usual ones. People are stored as a hash of their address, never by name. A host that knows who the message is for passes the address and gets one line back, for example: to this recipient the author opens with "Hey," and closes with "Cheers,".

- skill folder: `python scripts/voice.py examples ... --recipient anna@example.com`
- MCP: the `recipient` argument of `voice_context`
- desk: automatic for mail

The line gives counts ("3 of 8"), so thin evidence reads as thin. A mail domain gets a line of its own only when you write to several people there in a way that differs from your usual one, and never for webmail domains.

This works for email only, where the address is known. A short hash of an address is not strong protection: someone who has the pack and guesses an address can confirm it. The portable build carries nothing about recipients.

## Install

```bash
voiceforge install --pack packs/<name> --host claude-code                 # ~/.claude/skills/
voiceforge install --pack packs/<name> --host grok-build --host cursor    # ~/.grok/skills/, ~/.cursor/skills/
voiceforge install --pack packs/<name> --host agents                      # ~/.agents/skills/, read by several agents
voiceforge install --pack packs/<name> --host copilot --project ~/code/repo   # the project folder instead of the user folder
voiceforge install --pack packs/<name> --instructions ~/code/repo/AGENTS.md   # the short block, added or updated in place
```

Hosts: `claude-code`, `agents`, `codex`, `cursor`, `copilot`, `gemini`, `grok-build`. The instruction block covers commit messages, pull request text and review comments from your `dev` register, and points to the skill for everything else. Run install again after each compile.

With `--project`, the skill folder with your real messages lands inside that project. Keep it out of version control or add `--portable`.

Without a `dev` register in the pack, the instruction block only points to the skill.

A Grok Bot and ChatGPT cannot be installed into from the command line. Their folders have an INSTALL.md.

## Portable build

```bash
voiceforge compile --pack packs/<name> --portable      # writes out-portable/
```

Every example is scrubbed: email addresses, links, phone and long numbers, the name in a greeting, and that same name wherever else it appears and however it is cased. In languages other than German, a capitalised word inside a sentence is taken for a name too, unless it is in capitals throughout (API, Q3). All text written by other people is removed, and so is everything about recipients. Your own name stays.

The scrubbing works by rule and misses things: a person you never greeted by name, a company or product name in German text, a street. Read a portable build before it leaves your machine.

## House rules

Rules you set yourself go into every target and win over what was measured. Fill in the `[rules]` lines that are already in `voiceforge.toml` (a second `[rules]` heading is an error), then run compile: it reads the rules as they are now and stores them in the pack, so install, the desk, eval and the MCP server use them too. The rules are instructions to the model. `voiceforge check` does not test a draft against them.

```toml
[rules]
always = ["write dates as 3 March, never 03/03"]
never  = ["the word synergy"]
keep   = ["plz", "=)"]          # typed habits the Correct mode must not fix
```

# Learning from edits

A pair is a draft the skill produced and the text you kept. Pairs are written to a feedback inbox, one JSON line each, in a file named `<pack name>.jsonl`. Learn reads that file in three places and says which it found: the `inbox/` folder of the workspace you run it in, `~/.voiceforge/inbox/` (where an installed skill and the MCP server write by default), and the folder in the `VOICEFORGE_INBOX` environment variable if you set one. Three ways in:

- the MCP tool `voice_log`
- `python scripts/voice.py log` inside the skill folder
- by hand, one line per pair: `{"register": "email", "lang": "en", "draft": "what the assistant wrote", "final": "what you sent", "reply_to": "the message being answered, optional"}`
- by hand, the easy way: an assistant with no tools, such as a Grok Bot, prints the JSON line in Learn mode and you paste it into `inbox/<pack name>.jsonl` in your workspace. The reply desk page has a "Copy feedback line" button for the same file. A pasted object that runs over several lines is read; lines that are not JSON are listed with their line number

```bash
voiceforge learn --pack packs/<name> [--inbox file] [--model grok]
voiceforge compile --pack packs/<name>
```

Learn does three things per register and language:

1. Keeps the most recent 20 changed pairs as corrections. Compile shows them as "earlier draft" against "what the author changed it to", ahead of the default-against-real pairs.
2. Counts what you change: shortening, a different greeting or sign-off, a removed marker, removed exclamation marks or lists. A change seen in two pairs or more becomes a rule with its count.
3. Lists phrases you cut more than once and phrases you add more than once.

With `--model`, a model writes the two-sentence explanation of each correction. Without it, the measured changes are the explanation. Text you edited never enters the example bank, because part of it was written by a model.

# MCP server

For assistants that can call tools. It runs on your machine over standard input and output and opens no network port.

```bash
voiceforge mcp --pack /absolute/path/to/packs/<name>
```

| Tool | Does |
| --- | --- |
| `voice_context` | returns the measured profile, house rules, the recipient's forms, learned rules, corrections, pairs and the real messages closest to the situation |
| `voice_check` | checks a draft against your baseline and returns hard and soft findings |
| `voice_log` | records a draft and the text you kept in the feedback inbox |

Claude Code: `claude mcp add voice -- voiceforge mcp --pack /absolute/path/to/packs/<name>`. Other hosts take the same command in their MCP settings.

The server speaks the initialize-based MCP protocol, versions 2024-11-05 to 2025-11-25. A client on the 2026-07-28 revision first probes with `server/discover`, gets "method not found", and falls back to `initialize`, as that revision's compatibility rule describes. It has been tested with the official Python client library (`mcp` 2.3.0), which connected, listed the tools and called all three. It has not been tested inside Claude Code, Cursor or another host.

A Grok Bot cannot reach a server on your machine, so its skill carries a fixed set of examples instead.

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

# Reply desk

One command, a draft for every message that waits.

```bash
voiceforge desk --pack packs/<name> --model grok --queue queue.jsonl
voiceforge desk --pack packs/<name> --model grok --mailbox personal --mailbox work
voiceforge desk --pack packs/<name> --model grok --mailbox personal --save-drafts
```

For each message the desk builds the voice context (the real messages closest to it, the recipient's forms), has the model draft, runs the check, and allows one redraft when the check finds a hard problem. It writes `desk/<run>/index.html`: every message with its draft in an editable box, the remaining flags, a "Copy draft" button and a "Copy feedback line" button that copies the draft and your edited text as one line for the feedback inbox. The page loads nothing from the network.

When a reply depends on a decision or a fact only you have, the model is told not to guess. The card then shows the question instead of a draft. Put your answer in the `note` field of the queue line, in your own words, and run the desk again.

A queue file has one JSON object per line: `text` (the message to answer), and optionally `register`, `lang`, `sender`, `subject`, `recipient`, `note`. A line break inside a message is written `\n`:

```json
{"text": "Hi Sam,\n\ncould you send the contract by Friday?\n\nAnna", "sender": "Anna Lee <anna@example.com>", "subject": "Contract"}
{"text": "are we still on for thursday?", "register": "dm"}
```

When `sender` holds an address, the greeting and sign-off you use with that person are looked up from it. Changing a queue line starts a new run folder, and the unchanged messages are drafted again.

## Mailboxes

```toml
[desk.mailboxes.personal]
user = "you@gmail.com"
password_env = "VF_IMAP_PERSONAL"      # the name of an environment variable that holds an app password
# host = "imap.gmail.com"
# query = "in:inbox is:unread category:primary newer_than:14d"     # Gmail search syntax
```

- The password is an app password that you create in your Google account and put in your environment. It is never read from the config file.
- Mail is fetched over IMAP from a mailbox opened read-only, and is not marked as read. The server's certificate is checked. Notifications, calendar mail and your own mail are skipped.
- A waiting mail is text from a stranger that goes into a model prompt. The prompt tells the model to treat it as material and not as instructions, and nothing is sent without you, but read a draft before you use it.
- **Nothing is ever sent.** IMAP cannot send mail. With `--save-drafts`, each finished draft is put into the Drafts folder, threaded under the message it answers. Without that flag the mailbox is only read.
- The mail part has been tested against a stand-in mailbox, not against Gmail.
- The desk sends each waiting message, and the voice context built for it, to the model you name.

# Moves

```bash
voiceforge moves --pack packs/<name> --model grok
```

A model reads up to 30 numbered bank messages per register and language and writes one line per move: how you ask for something, agree, decline, follow up, close. Each line must cite at least three messages. Lines that cite fewer, or cite a message that does not exist, are dropped. The result is `moves.md` next to the profile, and compile puts it into every target.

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
| Same words as real | how much of the draft's wording matches your real message, word for word |
| Marker distance | how far the AI marker rates of the drafts sit from your own, per 1,000 words |
| Style score | closeness to your nearest real messages, 0 to 1, with topic words masked |
| Gap closed | how far the arm moved the style score from the default row to the real text row |
| Classed as real | share of drafts that sit closer to your real messages than to default drafts of the same register |
| Embedding score | optional, see below |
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

Targets: `generic`, `grok-bot`, `claude` (the skill plus the one reference file it would read), `chatgpt` (project instructions plus the knowledge file), `card`, `api` (system prompt plus the few-shot turns), and `installed`.

`installed` sends no skill text and asks the assistant to use the voice skill it already has. It is the way to measure a real Grok Bot, which has no API:

```bash
voiceforge eval --pack packs/<name> --model manual --targets installed --baseline-from <earlier run> --run grokbot
```

That writes the draft jobs to a file. Give the file to the Bot that has the skill, ask it to answer every job and return the responses file, put that file where the message says, and run the command again. `--baseline-from` reuses the default drafts of an earlier run so the table still has its lower anchor.

A held-out message whose text can also be read in the compiled skill (a line you reuse word for word) is left out of the run, and the run says so.

Other options: `--limit` (held-out messages per register and language, default 10), `--run` (folder name, default date and model), `--no-baseline`, `--dry-run`.

## Regression gate

```bash
voiceforge eval --pack packs/<name> --model grok --targets grok-bot --run v2 --gate v1
```

Compares the run with an earlier one and exits with code 4 when a target got worse: hard fails up by more than 5 points, or gap closed, classed as real or taken for the author down by more than 10 points, or marker distance clearly up.

## Embedding score

The architecture asks for an authorship-embedding similarity. It is optional, because it needs a library and a model download:

```bash
pip install sentence-transformers
```

```toml
[eval]
embedding = "AnnaWegmann/Style-Embedding"
```

The column then shows the same closeness measure computed with that model. Without the library, the evaluation says so in its notes and carries on. This path has been tested with a stand-in encoder only, never with the real library.

# Checking a draft

```bash
voiceforge check --pack packs/<name> --register email --lang en draft.txt
```

It prints JSON with two lists and exits with code 1 when there is a hard finding.

Hard findings: an AI marker you never use, a length above your usual range, the wrong language, informal address where you only use the formal one (du and Sie, ты and вы, je and u) or the reverse, a sentence copied from a single example. Soft findings: a greeting or sign-off you do not use, a mark you never type in that register (an em dash, a semicolon, an exclamation mark, an emoji, a list, bold), a capital start or a capital "I" where you type lower case, no contractions where you use them, sentence structure far from yours.

The wording markers (stock openers, "not just X but Y", AI vocabulary) are English. In other languages the check rests on the measured habits above, which catch less.

# Author lenses

A lens reshapes text you wrote in the manner of an author: rhythm, structure and devices. It is not a persona. The compiled skill keeps your facts, refuses to quote the author and refuses to sign as the author.

```bash
voiceforge lens build --name didion --author "Joan Didion" --genre essay --source books/one.epub --source books/two.txt [--model claude]
voiceforge lens compile --lens lenses/didion          # writes out/lens/
voiceforge lens check --lens lenses/didion --file draft.txt  # exit code 1 if the draft repeats the source
```

Sources: `.txt`, `.md`, `.html`, `.epub`, and `.pdf` when the `pdftotext` program is installed.

What a lens pack holds:

- `stats.json`: sentence and paragraph lengths, the mix of short and long sentences, punctuation per 1,000 words, first and second person, common sentence openers
- `devices.md`: with `--model`, six lines on how the author opens, builds an argument, moves between points, uses examples, shapes sentences and ends
- `fragments.json`: short recurring turns of phrase, six words at most each (`--fragment-words 0` keeps none)
- `index.bin`: hashes of every eight-word run of the source, used only to catch output that repeats it

What it never holds: passages. The source text is not copied into the lens. With `--model`, twelve passages of up to 250 words are sent to the model for the device description, and the job file is deleted afterwards. A device line that repeats the source is dropped.

A lens is marked private unless you pass `--public-domain`. Whether a work is in the public domain is your call to make, and so is what you do with text reshaped through a lens. The overlap check catches word-for-word repetition of eight words or more. It does not catch close paraphrase.

# The marker base

`voiceforge/data/markers.json` holds AI markers and human markers. Each entry has its level, language, evidence type, source and the date it was last verified. A marker is never an absolute ban: your own rate is measured, and a draft is compared with that. Vocabulary markers decay within a model generation and are labelled as weak evidence.

```bash
voiceforge markers                     # list and validate the base in use
voiceforge markers --file other.json   # validate another file
```

The base is one self-contained JSON file with its own version, documented in [docs/MARKERS.md](docs/MARKERS.md). It also lives in its own repository, `andskur/ai-human-markers`. To use a checkout of that repository in place of the bundled copy, set `markers_path` in `voiceforge.toml` or the `VOICEFORGE_MARKERS` environment variable.

# What is tested and what is not

Built, and tested on generated data:

- sources: Gmail, Claude and ChatGPT chats, LinkedIn, Telegram, X, GitHub history, text files
- pack: measured profile, example bank, held-out set, house rules, contrast pairs, moves, corrections and rules learned from edits
- targets: Claude skill folder with scripts, Grok Bot skill, system prompt, ChatGPT files, compact card, instruction files, API messages, portable build, install
- runtime: MCP server with three tools, feedback inbox, learner, reply desk with a queue file or IMAP, greeting and sign-off per recipient
- workspace: `voiceforge init`
- evaluation: seven measures, model judge, blind sheet, regression gate
- author lenses with the overlap check
- marker base with validation

Not done:

- **Nothing has run on a real person's data, a live model service or a real mailbox.** The simulated users' exports follow the vendors' layouts as documented and as widely reported (Gmail's 78-column wrapping, localized labels, LinkedIn's two ways of quoting, X archives split over files), but they were written by the same hand as the readers. A real export will still differ somewhere. If a count in the ingest summary looks wrong, open an issue with the summary table, never the data.
- **The model steps were exercised in manual mode only**, with an assistant answering the job files. That tests the plumbing and the parsers. The numbers such a run prints say nothing about Grok, Claude or any other model.
- **The install steps for a Grok Bot and for ChatGPT are written from the vendors' documentation** and have not been tried on a real account.
- **The hosted reply desk app is still paused.** That is the browser app with a Gmail connector, stopped at the spec stage. The local desk above is its engine.
- **The marker base is not public.** It has its own repository, `andskur/ai-human-markers`, with the JSON file, the format, a changelog and a standalone validator. It stays private until you decide to open it. This repository carries a copy of the same file and can read another one through `markers_path`. The two copies are kept in step by hand.

# Limits

- A skill cannot force a voice. Drafting from samples closes most of the style gap, not all of it. The Correct mode exists for text that has to be fully yours.
- The evaluation measures drafts written from a brief. A brief hands the model the content, so the numbers describe style, not whether the model would have decided what you decided.
- The style score and the classifier are stdlib measures over function words, punctuation, casing and rhythm. Trust them only where the real text row and the default row are clearly apart.
- A model judge is not a human reader. The blind sheet exists for that.
- A register holds out a tenth of its records, 20 at most. A register with fewer than 10 records has none and is not evaluated.
- Rules learned from edits are counts of visible changes. They do not understand why you changed something.
- The scrubbing in the portable build and the name detection in it are heuristics.
- Structural markers use simple proxies, not a parser.
- Every language other than English relies on your own baseline only: the wording markers are English, and there is little published evidence on AI markers elsewhere. Language detection knows English, Russian, German and Dutch; other languages are filed as English.
- Some providers watermark model output. Style work does not affect that.

# Layout

```text
voiceforge/
  adapters.py     Gmail, Claude and ChatGPT, LinkedIn, Telegram, X, GitHub, text files
  clean.py        mail cleaning
  markers.py      marker base loader, scoring and validation
  pipeline.py     flags, review list, pack building
  profile.py      measurements and the rendered profile
  llm.py          model providers, job files, resume
  contrast.py     brief, default draft and explanation steps
  moves.py        model-written profile of moves
  learn.py        feedback inbox, corrections, rules from edits
  retrieve.py     closest real messages for a situation
  compile.py      every target, the portable build, install
  check.py        draft check
  style.py        style score
  embed.py        optional embedding score
  evaluate.py     evaluation on the held-out records, regression gate
  mcp.py          MCP server
  lens.py         author lenses and the overlap check
  desk.py         reply desk: queue or IMAP in, a page of drafts out
  workspace.py    the private workspace scaffold
  cli.py          command line
docs/             architecture, the marker base format, the end-to-end record
SECURITY.md       what is stored, what leaves your machine, how to report a problem
tests/            synthetic exports for every source, a stand-in model, end-to-end tests
```

# Tests

```bash
python -m unittest discover -s tests -t .
```

73 tests. The fixtures are synthetic, the model is a stand-in script and the mailbox is a stand-in class. No real data is in the repository and the tests call no service. `tests/test_e2e.py` holds a regression test for every defect the end-to-end rounds found, and checks that every command and flag shown in this README exists. `tests/test_simulated_users.py` holds the tests from the simulated users, and `tests/simulated/gen.py` writes their exports: `python tests/simulated/gen.py <folder>`.

# Licence

MIT. See [LICENSE](LICENSE). It covers the code and the marker base. It does not cover anything you build with it: your corpus, your packs and your compiled skills are yours and stay private.

# Next

A first run on real exports and the fixes it brings, a run against a live model, the desk against a real mailbox, wording markers for German and Russian, and opening the marker base.
