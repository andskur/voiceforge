# Summary

Voiceforge (working name) turns a person's own writing into a voice pack, and compiles that pack into skills and instruction files for the assistants he uses: Claude and Grok Bot first, then ChatGPT, coding agents, and anything that takes a system prompt. Sources are sent mail, chat exports, public posts, messenger history and repository history. A separate open marker base holds what is known about AI tells and human tells, with the evidence for each. The same pipeline reads books and articles and produces a style lens for an author, used to shape the user's own text and never presented as the author's words. Everything runs from a local repository, driven by a coding agent plus deterministic scripts, so the corpus never leaves the machine. The engine and the marker base are built to be opened later; the corpus and the packs stay private.

One limit shapes the whole design. A skill cannot force a model into a person's voice. The best 2026 measurement has sample-based drafting closing about 71% to 75% of the style gap, and no prompt technique closes the rest. So every generated skill carries real examples, measured numbers and checks, offers a mode where the user writes and the model only corrects, and is scored against held-out text before it ships.

# Requirements

- Sources
  - Personal: Gmail sent mail, LinkedIn export (messages, posts, comments), X archive, Telegram export, assistant chat exports (the user's own turns only), GitHub history (commit messages, pull request descriptions, review comments, issues), pasted text and files
  - Authors: books and articles as EPUB, PDF, text or HTML, read locally
  - Every record carries channel, register, language, date, and provenance: typed, corrected, AI-drafted or unknown
  - Only text the person typed enters a voice bank. AI-drafted and unknown text is set aside by default, with a per-source cut-off date and manual override
  - Other people's words are kept only as short excerpts for context. Recipients are stored as hashes plus a relationship kind
- Marker base
  - One entry per marker: AI or human, level (lexical, structural, discourse, formatting, register), language, how it is detected, effect size, evidence type (corpus, reader study, vendor, anecdote), source, model era, date last verified
  - Markers decay, so the base is versioned and dated, and each release records what was dropped
  - A marker is judged against the person's own measured rate, never as an absolute ban. If he uses a construction, it stays
  - Human markers are included: reuse of his own phrases, uneven sentence length, particulars from the situation, his own errors and word order
  - Russian has almost no published evidence, so Russian checks rely on his own baseline only
- Voice pack
  - One canonical, target-neutral format. Every target is compiled from it
  - Per register and language: measured stats, written profile, example bank, contrast triples (model draft, his real text, what differs), phrase bank, keep list, never list
  - House rules, rules learned from edits, optional per-recipient greeting and sign-off
  - Two builds: private (full examples) and portable (examples scrubbed of names, numbers and third-party text)
- Targets
  - Agent Skills folder for hosts on the open standard. Claude and Grok Bot (xAI's always-on agents) are the first two targets; ChatGPT and Codex, Cursor, Copilot, Gemini CLI and others follow
  - Instruction files for coding agents: AGENTS.md, CLAUDE.md, Cursor rules, Copilot instructions, GEMINI.md
  - A compact card for character-limited instruction fields, built to a stated budget
  - A full system prompt plus a few-shot message array for API use and local models
  - A runtime for tool-capable hosts and the reply desk: an MCP server with three calls (context, check, log)
- Modes in every generated skill
  - Draft: write from his examples and numbers
  - Correct: he writes, the model fixes grammar only, with a do-not-fix list
  - Check: report marker and structure deviations; never rewrite
  - Learn: record the draft and what he kept
  - No generative pass on text he has already edited
- Evaluation
  - A held-out set per register that never enters the bank
  - Per target model: edit distance to his real text, authorship-embedding similarity, marker-rate distance from his baseline, forced-choice judge, a real-versus-draft classifier
  - A pack version ships only if it does not regress
  - A blind test kit for human readers, since his own ear and the edit share are weak measures
- Author lenses
  - Used to draft or reshape the user's text in an author's manner. No persona, no attribution, no quotes
  - The pack holds statistics, described devices and short fragments, never passages. A local index of the source blocks output that overlaps it
  - Packs from in-copyright books are private by default
- Privacy and openness
  - Corpus, packs and evaluation results live in a private repository and are never committed to the engine
  - The engine ships with synthetic fixtures only
  - No remote endpoint exposes the private pack without authentication

# Architecture

```mermaid
flowchart LR
  subgraph SRC["Sources"]
    MAIL["Sent mail"]
    SOC["LinkedIn, X,<br>Telegram exports"]
    CHAT["Assistant chat exports<br>user turns only"]
    GIT["GitHub history"]
    BOOKS["Books and articles"]
  end
  subgraph ENG["Voiceforge engine"]
    ING["Ingest adapters<br>clean, tag, provenance"]
    FIL["Contamination filter<br>and review"]
    PRO["Profiler<br>stats, structure, phrases"]
    CON["Contrast builder<br>model draft vs real text"]
    CMP["Compiler<br>targets and budgets"]
    EVAL["Evaluation harness"]
    LRN["Learner<br>pairs to rules and triples"]
  end
  MB["Marker base<br>AI and human markers, versioned"]
  COR["Private corpus"]
  PACK["Voice pack<br>private and portable builds"]
  subgraph OUT["Compiled targets"]
    SK["Agent Skills folder"]
    INS["Instruction files<br>for coding agents"]
    CARD["Compact card"]
    SYS["System prompt<br>and few-shot array"]
    MCP["MCP server"]
  end
  subgraph HOSTS["Hosts"]
    H1["Claude and Grok Bot first,<br>then ChatGPT, Cursor,<br>Copilot, Gemini CLI"]
    H2["API use and<br>local models"]
    H3["Reply desk"]
  end

  MAIL --> ING
  SOC --> ING
  CHAT --> ING
  GIT --> ING
  BOOKS --> ING
  ING --> COR
  COR --> FIL
  MB --> FIL
  FIL --> PRO
  MB --> PRO
  PRO --> CON
  PRO --> PACK
  CON --> PACK
  PACK --> CMP
  MB --> CMP
  CMP --> SK
  CMP --> INS
  CMP --> CARD
  CMP --> SYS
  CMP --> MCP
  SK --> H1
  INS --> H1
  CARD --> H1
  SYS --> H2
  MCP --> H1
  MCP --> H3
  PACK --> EVAL
  CMP --> EVAL
  H1 -.->|"draft and kept text"| LRN
  H2 -.->|"draft and kept text"| LRN
  H3 -.->|"draft and sent text"| LRN
  LRN --> PACK
```

- The voice pack is the only interface between analysis and targets. A new assistant needs a new compiler target, nothing else.
- The marker base feeds three places: the contamination filter, the profiler's comparison against his baseline, and the checks compiled into each target.
- Hosts differ in what they can run, so the compiler has four tiers. A skill with scripts selects examples per task. A skill without scripts gets a fixed set of top examples. A character-limited field gets the compact card. A host with tools calls the MCP server and gets per-message selection.
- Dotted lines are the feedback path. It works the same from every host: a pair of draft and kept text.
- The reply desk becomes one consumer of the pack, and the current humanizer skill is replaced by the Check mode.

## Ingest and corpus

### Ingest adapters

- One adapter per source. Each strips quoted text, signatures, forwarded blocks and HTML, removes duplicates, and emits the same record shape.
- Registers are assigned by source and form: email, direct message, post, comment, chat, dev (commits, pull requests, reviews), long-form.
- Assistant chat exports are a large body of text he typed, but in a register of its own. They feed the chat register and the phrase bank, not email or posts.

### Contamination filter and review

- Sets aside text by provenance, by a per-source cut-off date, and by a marker score well above his early baseline.
- A review list shows every record with its flags and a keep or set-aside switch. Nothing reaches the profiler unreviewed on the first build.

### Private corpus

JSONL records with a SQLite index, in the private repository. Recipients hashed. Book and article sources are indexed locally and never copied into a pack.

## Marker base

A separate open repository of data files plus detector code.

- Detectors are regular expressions for surface markers, parser patterns for structure (participial clauses, nominalizations, passives, sentence-length spread), and metric functions for distribution markers.
- Seeded from the December 2026 research notes: structure and rhythm markers have corpus support and persist across model generations; vocabulary markers decay and are flagged as such; reader-reported and anecdotal markers are kept but labelled.
- A scheduled research pass proposes additions and retirements. Changes arrive as reviewed pull requests with a source for each.

## Profiler and contrast builder

### Profiler

- Deterministic measurements per register and language: length range, greeting and sign-off shares, sentence and paragraph shape, punctuation habits, structural rates, phrase bank, function-word profile.
- One model step writes the short profile of moves (how he asks, agrees, declines, closes), each line tied to at least three records.

### Contrast builder

- For a sample of real situations, a model writes its default draft with no voice material. The builder stores the default draft, his real text, and a short explanation of the difference.
- These triples are the strongest prompt-level addition found in the research, and they go into every target that has room.

## Voice pack

A directory with a manifest, one folder per register and language, rules, checks and the held-out set. Versioned. The manifest records the sources used, the cut-offs applied and the marker base version, so any compiled skill can be traced to its inputs.

## Compiler

### Agent Skills folder

- SKILL.md with the four modes, references for profiles and banks, and scripts for example selection and checks.
- Small overlays per host where they differ: metadata files, script permissions, install paths.
- Grok Bot takes the skill as a private skill: the SKILL.md is pasted into a one-to-one chat with a Bot, saved, and enabled per Bot. The terminal agent reads the same folder from `.grok/skills/` in Grok Build.
- Hosts that cannot run scripts get the same folder with a fixed example set and checks written as instructions.

### Instruction files

Short blocks for AGENTS.md, CLAUDE.md, Cursor rules, Copilot instructions and GEMINI.md. They cover the dev register and point to the skill for anything longer.

### Compact card and system prompt

- The card is built to a character budget: hard rules, length range, greeting and sign-off, and as many scrubbed examples as fit.
- The system prompt is the full form for API use and local models, with the examples as a message array.

### MCP server

- Three tools: get voice context for a task, check a text, log a draft with the kept text.
- Runs locally for desktop and terminal hosts.
- Grok Bot gets no runtime in the first version. Its skill carries a fixed set of full real examples per register.

## Evaluation harness

- Runs each compiled target against each reachable model on the held-out set and writes one results table per pack version.
- The authorship-embedding score and the judge are calibrated on his own floor (two of his texts) and ceiling (his text against a default draft), because the metrics disagree with each other.

## Author lenses

The same ingest and profiler, with genre in place of register and no recipients. The pack describes devices: how the author opens, builds an argument, moves between points, uses examples and ends. The compiled skill applies the lens to the user's text, keeps his facts, and refuses to quote or sign as the author.

## Repositories

- `voiceforge`: engine, compiler, MCP server, builder skills, synthetic fixtures. Python. Open-source ready.
- `ai-human-markers`: the marker base. Open, versioned, usable without the engine.
- `voice-andskur`: private. Corpus, packs, evaluation results, feedback inbox.

# Flows

## Build

### Personal voice pack

```mermaid
sequenceDiagram
  autonumber
  actor U as User
  participant A as Coding agent
  participant I as Ingest adapters
  participant F as Filter and review
  participant P as Profiler
  participant C as Contrast builder
  participant K as Voice pack
  U->>A: Build my pack from these sources
  A->>I: Run adapters on exports and connectors
  I-->>A: Records with provenance
  A->>F: Score against marker base and cut-offs
  F-->>U: Review list with flags
  U->>F: Keep or set aside
  F->>P: Reviewed records, held-out set removed
  P->>P: Measure per register and language
  P->>C: Sample situations
  C->>C: Default draft, real text, explanation
  P->>K: Stats, profile, bank, phrases
  C->>K: Contrast triples
  K-->>U: Pack version with source summary
```

1. The user points the agent at the exports and connectors to use.
2. The agent runs one adapter per source.
3. Each adapter returns cleaned records tagged with channel, register, language and provenance.
4. The filter scores every record against the marker base and applies the cut-off dates.
5. The user sees the review list. Flagged records are set aside by default.
6. The user overrides where the filter is wrong.
7. Reviewed records go to the profiler. A held-out share is removed first and stored for evaluation.
8. The profiler measures each register and language separately.
9. It passes a sample of real situations to the contrast builder.
10. The builder produces the default draft, pairs it with the real text and writes the difference.
11. Stats, profile, bank and phrases are written to the pack.
12. Contrast triples are added.
13. The user gets a versioned pack and a summary of what went in and what was set aside.

### Author lens

```mermaid
sequenceDiagram
  autonumber
  actor U as User
  participant A as Coding agent
  participant I as Ingest adapters
  participant P as Profiler
  participant K as Author pack
  participant X as Local source index
  U->>A: Build a lens from these books
  A->>I: Read files locally
  I->>X: Index the source text
  I->>P: Passages by genre
  P->>P: Measure, describe devices
  P->>K: Stats, devices, short fragments
  K-->>U: Private lens with a distribution flag
```

1. The user names the files.
2. The adapter reads them on the machine.
3. The full text goes only into a local index, used later to block overlapping output.
4. Passages go to the profiler, grouped by genre.
5. The profiler measures them and describes the author's devices.
6. The pack receives statistics, descriptions and short fragments, never passages.
7. The lens is marked private unless the source is in the public domain.

## Use

### Compile and install

```mermaid
sequenceDiagram
  autonumber
  actor U as User
  participant M as Compiler
  participant E as Evaluation harness
  participant H as Host
  U->>M: Compile pack for these targets
  M->>M: Pick tier and budget per target
  M->>E: Compiled artefacts
  E->>E: Run held-out set per model
  alt Regression
    E-->>U: Results, release blocked
  else Passes
    E-->>U: Results table
    U->>H: Install skill, files or card
  end
```

1. The user names the targets.
2. The compiler picks the tier each host supports and the build, private or portable.
3. The artefacts go to the harness.
4. The harness drafts the held-out situations with each reachable model and scores them.
5. On a regression against the previous version, the release stops and the user sees why.
6. Otherwise the user gets the results table.
7. The user installs. Installation stays manual.

### Draft and learn

```mermaid
sequenceDiagram
  autonumber
  actor U as User
  participant H as Host assistant
  participant S as Skill or MCP server
  participant L as Learner
  participant K as Voice pack
  U->>H: Reply to this, here is what I want to say
  H->>S: Context for register, language, recipient, topic
  S-->>H: Examples, numbers, triples, rules
  H->>H: Draft
  H->>S: Check the draft
  S-->>H: Deviations from his baseline
  H-->>U: Draft with soft flags
  U->>U: Edit and send by hand
  U->>S: Log draft and kept text
  S->>L: Pair
  L->>K: New triple, rule counts, next version
```

1. The user gives the task and, where it matters, a first line or a note in his own words.
2. The host asks the skill or the server for voice context.
3. It gets the closest examples, the measured numbers, contrast triples and rules.
4. The host drafts.
5. It runs the check.
6. The check returns deviations from his baseline. One hard failure allows one redraft.
7. The user sees the draft with any remaining flags.
8. He edits and sends by hand. No model pass follows his edit.
9. The pair is logged, from the skill or by dropping a file into the feedback inbox.
10. The learner receives it.
11. It writes a new contrast triple, updates rule counts, and the next compile carries both.

# Timeline

Order of work. Estimates are in working days with agents doing the build.

## Foundations

About 5 days.

- Record schema, pack format, repository split
- Marker base seeded from the research notes, with detectors and tests
- Adapters for all four sources: sent mail, assistant chat exports, LinkedIn export, Telegram export
- Profiler and review list

## First pack, Claude and Grok Bot

About 5 days.

- Personal pack for short writing (email, direct messages, comments, chat), with held-out set
- Contrast builder
- Agent Skills target with all four modes, installed in Claude and on a Grok Bot
- Evaluation harness for Claude, first results table; the Grok Bot skill is checked by hand on the held-out set

## Remaining targets

About 5 days.

- Skill overlays for ChatGPT, Cursor, Copilot and Gemini CLI
- Instruction files and the dev register from GitHub history
- Compact card and system prompt
- Harness extended to the other reachable models

## Runtime and learning

About 4 days.

- MCP server
- Feedback inbox and learner
- Reply desk switched to the pack

## More sources and author lenses

About 5 days.

- X adapter, GitHub history, more registers
- Author lens build with the overlap guard

## Opening

When the personal use has run for a month.

- Synthetic fixtures, documentation, licence
- Marker base published first, engine second

# References

- Agent Skills open standard: https://agentskills.io/
- ChatGPT and Codex skills: https://learn.chatgpt.com/docs/build-skills
- Grok skills and plugins: https://docs.x.ai/build/features/skills-plugins-marketplaces
- Grok custom MCP connectors: https://docs.x.ai/grok/connectors
- AGENTS.md support across coding agents: https://morphllm.com/agents-md-guide
- Research behind the limits and the marker seed: `Removing AI tells from drafts.md`
