# Contributing

Bug reports from a first real run are the most useful thing you can send.

## Reporting a reader problem

Never attach a real export. Send:

1. the summary table that `voiceforge ingest` printed, and any `note:` lines
2. which source it is about and what you expected (for example "about 400 sent mails, 12 read")
3. if you can, one made-up message in the same shape as the one that went wrong

## Working on the code

```bash
git clone https://github.com/andskur/voiceforge && cd voiceforge
python3 -m pip install -e .
python3 -m unittest discover -s tests -t .
```

- Python 3.11 or newer, standard library only. A new dependency needs a strong reason.
- Every fix comes with a test. A reader fix comes with a fixture in the vendor's layout, written by hand.
- No real data in the repository, in tests or in issues.
- `tests/simulated/gen.py <folder>` writes three simulated users with full exports. `tests/test_simulated_users.py` reads them back and compares text for text.
- The README is tested: every command and flag it shows must exist.

## Markers

The marker base has its own format, in [docs/MARKERS.md](docs/MARKERS.md). A new marker needs its evidence type and source. `voiceforge markers` validates the file.
