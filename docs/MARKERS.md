# The marker base

One JSON file, usable without the engine: `voiceforge/data/markers.json`.

# Top level

| Key | Meaning |
| --- | --- |
| `version` | version of the base, raised on every change |
| `updated` | date of the last change |
| `markers` | the entries |
| `dropped` | entries removed in an earlier version, each with `id`, `dropped_in` and `reason` |

# One marker

| Key | Required | Meaning |
| --- | --- | --- |
| `id` | yes | unique name |
| `kind` | yes | `ai` or `human` |
| `level` | yes | `lexical`, `structural`, `discourse`, `formatting` or `register` |
| `lang` | yes | a language code, or `any` |
| `evidence` | yes | `corpus`, `reader study`, `vendor` or `anecdote` |
| `source` | yes | where the evidence is published, or a note that there is none |
| `note` | yes | one or two sentences a model can act on |
| `last_verified` | yes | year and month the evidence was last checked |
| `pattern`, `flags` | one of pattern or metric | a regular expression, with optional flags `i`, `m`, `s` |
| `metric` | one of pattern or metric | name of a measured number, for markers a pattern cannot catch |
| `filter` | no | `true` if the marker sets text aside while a corpus is built. AI markers only |

# Rules of the base

- A marker is never an absolute ban. The engine measures the author's own rate and compares a draft with that.
- Markers decay. When one stops separating AI text from human text, it moves to `dropped` with the version and the reason, and is not deleted silently.
- An entry with `anecdote` evidence must not be used as a filter on its own judgement of quality. It is there to be measured against the author's baseline.
- Languages with little published evidence rely on the author's baseline only.

# Checking a file

```bash
voiceforge markers --file markers.json
```

Prints the entries and every problem found: a missing key, a value outside the lists above, an id used twice, a pattern that does not compile.
