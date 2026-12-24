# End-to-end rounds, 18 December 2026

Ten rounds, each on a different angle. Every defect found was fixed and got a regression test in `tests/test_e2e.py`, unless noted.

All of it ran on generated data. No real export, live model service, real mailbox or real Grok Bot was involved.

# Summary

| Round | Angle | Defects found |
| --- | --- | --- |
| 1 | Clean install on Python 3.11, 3.12 and 3.13 | 2 |
| 2 | A mailbox of hard real-world cases | 3 |
| 3 | Scale: 34,000 records | 0 |
| 4 | Real model answers, in manual mode | 6 |
| 5 | MCP with the official client library | 0 |
| 6 | Skill format validation | 1 |
| 7 | Broken and missing input for every command | 4 |
| 8 | Life cycle over three pack versions | 0 |
| 9 | A lens from a real long text in four formats | 1 |
| 10 | Static check, README against the program, full regression | 1 |

18 defects in total.

# Round 1: clean install on three Python versions

Installed the package into fresh environments for Python 3.11 and 3.12 and ran every test under 3.11, 3.12 and 3.13.

- `desk.py` did not compile on Python 3.11: a backslash inside an f-string expression, which only 3.12 and later accept. The package claims 3.11, so nothing would have started there.
- `voiceforge lens check --lens <folder> <file>` failed on 3.11 and 3.12, because those versions cannot place an optional positional argument after options. The file is now given with `--file`.

# Round 2: a mailbox of hard cases

Built a Google Takeout style mailbox with 19 messages: multipart mail, HTML-only mail, koi8-r in base64, windows-1251 in quoted-printable, encoded names, Outlook and Gmail quote headers in four languages, a forward, an attachment, several labels on one message, mail with no Sent label, a message with only Bcc, a broken date, an answer written between quoted lines, drafts, chat lines, a calendar invitation and received mail. 14 of them are the author's.

- A typed line starting with "From " was lost. The mbox format escapes such lines with ">", and the cleaner took the escaped line for a quote.
- An answer written between quoted lines was dropped whole, because the message starts with a quoted line.
- For HTML-only mail the quoted message was thrown away, so the record had no "in reply to" excerpt.

After the fixes all 14 are read, with the right text and the right excerpt, and none of the other five gets in.

# Round 3: scale

6,000 emails, 25,000 chat messages and 3,000 assistant turns.

| Step | Time |
| --- | --- |
| ingest | 2.4 s |
| review | 1.0 s |
| pack | 3.5 s |
| compile | 0.1 s |
| one MCP context call | 0.13 s |

No defect.

# Round 4: real model answers

No model service can be reached from the build environment, so this round used manual mode: the program wrote its job files, and the prompts were read and answered one by one by Claude, the assistant that built this, acting as the model. 20 answers across contrast, moves, eval, judge and desk. It is a real pass of real model output through every parser. It is not a run against an API.

- The prompts said "a email".
- The judge answer was parsed by taking the first capital A or B. "Text A sounds like an AI, so the person wrote B" was read as A. The parser now accepts a bare letter or a clear "the answer is", and counts anything else as undecided.
- A desk run that waits for answers got a new folder each minute, so it never found the answers. The folder now depends on the date and the set of messages.
- The marker distance was noise on small samples: two short real messages scored further from the author than default drafts. It is now left out under 60 words.
- A program used as a model can print an error and still exit cleanly. The Claude Code command line did exactly that here when it was not signed in. Its error text would have been stored as the answer to every job. One identical long answer to different prompts is now rejected and not saved.
- "Write a email" in the API message arrays.

With realistic default drafts, which are far subtler than the stand-in's, the numbers still separated: style score 0.59 for the default, 0.78 with the skill, 0.82 for the real text. That is two messages, so it shows the pipeline works, not how good a skill is.

# Round 5: MCP with the official client

Connected to `voiceforge mcp` with the official Python client library, `mcp` 2.3.0. It negotiated protocol 2025-11-25, listed the three tools, called each, got an error result for an unknown register and a ping reply. No defect.

Not covered: Claude Code, Cursor or any other host application.

# Round 6: skill format validation

Ran the Agent Skills validator from Anthropic's skill-creator on the Claude folder, the Grok Bot file and a lens folder.

- All three were rejected: the description in the header contains a colon and was not quoted, which is invalid YAML. A strict host would have refused every skill voiceforge had produced so far. Descriptions are now quoted, and an owner name with quotes, colons and a hash sign also parses.

# Round 7: broken and missing input

31 commands with missing files, empty files, broken JSON, broken TOML, wrong file types and folders that are not packs.

- `ingest --gmail` on a path that does not exist created an empty mailbox file there and reported success.
- 14 cases ended in a Python traceback. Each now ends with one plain line and exit code 1.
- One broken line in the feedback inbox stopped `learn`. Broken lines are now skipped and counted.
- A source that gave no records said nothing. Ingest now prints a count per source and says when a source gave none.

# Round 8: life cycle

Ingest, review with a manual override, pack, contrast, compile, eval (v1), three logged edits, learn twice, compile, eval with the gate (v2), more sources, pack again, compile, eval (v3).

Checked and held:

- packing the same records twice gives identical files
- the manual review override survives a second ingest
- no held-out message appears in any compiled target, in any version
- bank and held-out set never overlap
- pairs whose message left the bank are not used
- corrections and learned rules survive a re-pack
- running learn twice adds nothing

No defect.

# Round 9: a lens from a real text

A 5,600-word licence text that ships with the operating system, as plain text, EPUB, HTML and PDF. The four builds agree: 59, 59, 59 and 57 passages, the same sentence statistics, the same turns of phrase. The overlap check flagged 16 copied words, also with changed case and punctuation, and passed original sentences and a 7-word copy, which is under the limit.

- "for" was counted as a conjunction at the start of a sentence, which inflated that number. Not covered by a test.

# Round 10: static check and full regression

- A static checker found five unused imports.
- A new test reads every `voiceforge` command in the README and checks that the command and each flag exist. They do.
- All tests pass on Python 3.11, 3.12 and 3.13.

# Still untested

- real exports from Gmail, LinkedIn, Telegram, X, GitHub, Claude and ChatGPT
- the Anthropic, xAI and other model services
- the desk against Gmail over IMAP
- the size limit of a Grok Bot private skill
- the embedding score with the real library
- the MCP server inside a host application
- the long-post file of an X archive

# Simulated users (0.5.0)

The ten rounds above used small fixtures. This round used three made-up people with full exports written in the vendors' real layouts, and then three fresh assistants who each played one of them and worked from the README alone, with no access to the code.

| User | Exports | Size |
| --- | --- | --- |
| Maya, engineer, English, lower case and terse | Gmail Sent, Claude, X archive in two part files with threads and long posts, a git clone with AI co-authored and web-editor commits, gh JSON | 568 records |
| Dmitry, founder, Russian and English | Gmail whole mailbox with the interface in Russian, full Telegram export, complete LinkedIn zip, ChatGPT in two numbered files | 614 records |
| Lena, consultant, formal German and English, not technical | Gmail Sent with the interface in German, two single-chat Telegram exports, LinkedIn as a folder, newsletter files | 353 records |

The generator knows which texts each user typed, so the corpus can be compared with the truth text for text. `tests/simulated/gen.py` is that generator and `tests/test_simulated_users.py` runs the comparison.

## Part 1: readers against the truth

| Source | First run, exact | After the fixes |
| --- | --- | --- |
| Gmail, Maya | 79 of 209 | 209 |
| Gmail, Dmitry | 162 of 248, plus one unsent draft | 248 |
| Gmail, Lena | 62 of 195 | 195 |
| X posts and replies | 69 of 147, half the archive not read | 147 |
| LinkedIn comments | 49 of 70 | 70 |
| LinkedIn posts | 0 of 44 | 44 |
| LinkedIn messages | 105 of 105, plus two unsent drafts | 105 |
| ChatGPT | 83 of 90 | 90 |
| Telegram, Claude, text files | exact | exact |

Fourteen defects, all in how a real export differs from the tidy one the first fixtures assumed: Gmail's hard wrapping, HTML-only mail, localized labels, LinkedIn's two ways of quoting, X part files.

## Part 2: three first runs from the README

The three testers reported 52 problems. The ones that changed a result:

- short German and Russian messages filed as English, which put German examples into the English skill
- the portable build kept correspondents' mail domains and lower-case first names, and replaced every German noun with `{name}`
- `eval` refused to run when a held-out message was a line the user also used elsewhere, with advice that could not fix it
- `check` failed the user's own formulaic mail as "copied", and passed informal German and tidy capitalised English for a lower-case writer
- pasted feedback in the workspace inbox was silently ignored
- commands in the wrong folder quietly started a second corpus
- one correspondent's affectionate sign-off was applied to everyone at outlook.com
- the mailbox connection did not check the server's certificate (found in the security review that followed)

All of these are fixed, each with a test.

## Part 3: a fourth fresh user on the fixed version

A fourth tester installed 0.5.0 from the README and re-tested twelve areas with two of the users' exports. Six passed outright and six partly. It found eight more problems, among them: house rules set after `pack` reached `out/` and not the installed skill, the desk or the MCP server; the Russian word "том" was removed from a portable build because someone named Том had been greeted; `check` failed 6 of 41 of the users' own held-out mails for sharing a stock sentence with one example. These are fixed too.

## Reported and not fixed

- No wording markers for German or Russian. The check rests on measured habits there.
- The scrubbing of a portable build still cannot know a name the user never greeted, or a company name in German.
- Changing one line of a desk queue drafts every message again.
- `check` prints JSON. The review list has no way to change a record's language by hand.
- The install steps for a Grok Bot and ChatGPT are still untested on real accounts.

## What this round is not

The exports were written by the same hand as the readers. They follow the layouts as documented and as widely reported, and they are not real exports. The model steps ran in manual mode with an assistant answering the job files, so no number from them says anything about a model. No real mailbox was used.
