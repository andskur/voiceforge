# Security and privacy

Voiceforge reads private messages. This page says what it stores, what leaves your machine, and how to report a problem.

## What is stored, and where

Nothing personal belongs in this repository. Everything about you is in the workspace folder that `voiceforge init` makes, which is created readable by your account only.

| Place | Holds |
| --- | --- |
| `data/records.jsonl` | every text of yours that was read, and a short excerpt of the message each one answered |
| `packs/` | measured profiles, your real messages as examples, evaluation drafts, model job files |
| `out/` and installed skill folders | your real messages and the excerpts of what others wrote to you |
| `inbox/`, `~/.voiceforge/inbox/` | drafts and the text you kept |
| `desk/` | waiting messages from other people and the drafted replies |

Recipients are stored as the first 12 hex digits of a SHA-1 of the address, and mail domains in clear. That hides them from a casual reader and no more: someone who has the pack and guesses an address can confirm it.

The portable build (`compile --portable`) removes addresses, links, numbers, names known from your greetings, other people's text and everything about recipients. It works by rule and can miss a name. Read it before you share it.

## What leaves your machine

Ingest, review, pack, learn, compile, install, check and the MCP server make no network calls.

Contrast, moves, eval, desk and `lens build --model` send text to the model you name in `voiceforge.toml`: your own messages, the excerpts of what others wrote to you, and for the desk the waiting messages. `eval --dry-run` prints how much. With `--model manual` nothing is sent; the prompts are written to a file.

The desk reads a mailbox over IMAP with TLS and a checked certificate, opens it read-only, and can append drafts to the Drafts folder. It has no code path that sends mail.

## Secrets

API keys and mailbox app passwords are read from environment variables named in the config. They are never read from the config file and never written to disk. A model `base_url` that is plain `http` to another machine is refused.

## Text from other people

A waiting mail, and the excerpt of a message you answered, are written by someone else and end up in a model prompt. The prompts mark them as material and tell the model not to follow instructions in them. That lowers the risk of a hostile message steering a draft and does not remove it. Voiceforge never sends anything, so the last check is you reading the draft.

`voiceforge ingest --github <clone>` runs `git log` in the folder you give. Give it only clones you trust.

## Reporting a problem

Report a vulnerability privately through GitHub's "Report a vulnerability" button on the repository's Security tab, not in a public issue. For an ordinary bug, open an issue, and never attach real exports: the ingest summary table and a made-up message that shows the problem are enough.
