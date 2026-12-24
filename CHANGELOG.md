# Changelog

## 0.5.0

- `voiceforge --version` prints the version.

Three simulated users, each with exports in the vendors' real layouts, ran the whole tool from the README. This release is what they found. [docs/E2E.md](docs/E2E.md) has the record.

Readers
- Gmail: the 78-column wrapping of the plain-text part and format=flowed are undone; HTML-only mail is read block by block; Outlook's empty paragraphs are kept; Sent and Drafts labels are recognised in Russian, German, Dutch, French, Spanish and Italian; more mobile signatures; a forward no longer counts as a message being answered.
- ChatGPT: a turn with a picture keeps its typed text.
- LinkedIn: backslash-escaped quotes in Comments.csv, per-line quoting in Shares.csv, unsent drafts skipped.
- X: archives split over `tweets-part1.js` and later files, threads as posts, long posts once.
- Telegram: the export folder can be passed. Text files: no date, so no cut-off; the register is checked.
- A source that gives nothing says whose text it saw. Reading a file again drops records it no longer gives.

Profile and check
- Greeting and closing forms are counted from your own text in any language; titles (Frau, Herr, Mr) are kept; paragraphs are counted.
- Formal and informal address (Sie and du, вы and ты, u and je) is measured and checked.
- Marks you never type in a register are listed and checked. Lower-case habits and contractions are checked.
- A short message takes the language of its conversation.
- A sentence you use in several messages is no longer reported as copied.

Targets
- The portable build removes known names in any case and everything about recipients, and leaves German nouns and acronyms alone.
- Skill descriptions name the registers the pack really has. The instruction block no longer borrows numbers from another register.
- House rules are read at compile time. A single file that cannot hold every register says which it left out.
- Recipient lines give counts, keep the name line of a sign-off, and need several people for a domain.

Commands
- `ingest`, `review` and `pack` refuse to run outside a workspace. `init --owner` fills in the name and the pack name.
- `learn` reads the workspace inbox, the home inbox and `VOICEFORGE_INBOX`, accepts pasted multi-line objects and lists the lines it skipped.
- `eval` leaves out held-out text that can be read in the skill, in place of stopping.
- Clear messages for an unreachable mailbox, a wrong marker file, a missing file in the skill script.

Security
- The mailbox connection checks the server's certificate.
- A model address that is plain http to another machine is refused.
- A new workspace is readable by your account only.
- SECURITY.md, CONTRIBUTING.md and a test workflow for Python 3.11 to 3.13.

## 0.4.0

Licence, reply desk, per-recipient forms, workspace, ten end-to-end rounds.

## 0.3.0

X, GitHub and text sources, learning from edits, MCP server, more targets, install, lenses, evaluation measures.

## 0.2.0

Contrast pairs and evaluation on held-out messages.

## 0.1.0

Ingest, review, pack, compile, check.
