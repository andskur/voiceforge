"""`voiceforge init`: a private workspace for one person's voice.

The engine repository holds no personal data. The workspace does: the corpus,
the packs, evaluation results and the feedback inbox. It is meant to be its own
private git repository, so a voice has history and can be restored.
"""
from __future__ import annotations

import subprocess
from importlib import resources
from pathlib import Path

IGNORE = """# Raw exports and compiled skills are rebuilt from what is kept here.
/exports/
/out/
/out-portable/
/desk/
review.tsv
*.mbox
__pycache__/
# Model job files hold whole prompts and can be large.
/packs/*/work/
/packs/*/eval/*/*.jobs.jsonl
"""
README = """# Voice workspace of {owner}

Private. This folder holds real messages. Keep the repository private and do not add collaborators lightly.

| Folder | Holds |
| --- | --- |
| `voiceforge.toml` | settings, house rules, models |
| `data/records.jsonl` | the corpus: everything ingested, with flags and review decisions |
| `packs/` | voice packs: measured profiles, example banks, pairs, corrections, evaluation results |
| `inbox/` | the feedback inbox: drafts and the text that was kept |
| `lenses/` | author lenses |
| `exports/` | raw exports, not committed |
| `out/` | compiled skills, not committed |

Commands are run from this folder. The inbox lives here when `VOICEFORGE_INBOX` points at `inbox/`:

```bash
export VOICEFORGE_INBOX="$PWD/inbox"
```
"""


def init(path, owner: str = "Your Name") -> list[str]:
    root = Path(path)
    root.mkdir(parents=True, exist_ok=True)
    made = []
    example = resources.files("voiceforge").joinpath("data/voiceforge.example.toml").read_text(encoding="utf-8")
    files = {"voiceforge.toml": example.replace('owner = "Your Name"', f'owner = "{owner}"'), ".gitignore": IGNORE, "README.md": README.format(owner=owner)}
    for name, text in files.items():
        if not (root / name).exists():
            (root / name).write_text(text, encoding="utf-8")
            made.append(name)
    for d in ("exports", "data", "packs", "inbox", "lenses"):
        (root / d).mkdir(exist_ok=True)
        keep = root / d / ".gitkeep"
        if d != "exports" and not any((root / d).iterdir()):
            keep.write_text("", encoding="utf-8")
    if not (root / ".git").exists():
        try:
            subprocess.run(["git", "init", "-q", str(root)], check=True, capture_output=True)
            made.append(".git")
        except (OSError, subprocess.CalledProcessError):
            pass
    return made
