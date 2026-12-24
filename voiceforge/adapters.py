"""Source adapters. Each one reads an export and yields Records of text the person typed.

Other people's words are kept only as a short excerpt in `reply_to`. Recipients and chats
are stored as hashes.
"""
from __future__ import annotations

import csv
import html
import io
import json
import mailbox
import re
import subprocess
import zipfile
from collections import Counter
from datetime import datetime, timezone
from email.header import decode_header, make_header
from email.utils import getaddresses, parsedate_to_datetime
from pathlib import Path
from typing import Iterator

from . import clean
from .records import REGISTERS, Record, hash_id, wc

EXCERPT = 300
NOTES: list[str] = []      # hints for the person running ingest: whose text was seen but not read, and why


def _note(text: str) -> None:
    if text not in NOTES:
        NOTES.append(text)


def _top(counter, n=3) -> str:
    return ", ".join(f"{k} ({v})" for k, v in counter.most_common(n))


def _excerpt(text: str) -> str:
    return re.sub(r"\s+\n", "\n", (text or "").strip())[:EXCERPT]


# ---------------------------------------------------------------- Gmail (Google Takeout mbox)

def _header(msg, name: str) -> str:
    raw = msg.get(name)
    if raw is None:
        return ""
    try:
        return str(make_header(decode_header(str(raw))))
    except Exception:
        return str(raw)


def _body(msg) -> str:
    """The plain-text part with its hard wrapping undone, or the HTML part as text when there is no plain one."""
    plain = rich = None
    flowed = False
    for part in (msg.walk() if msg.is_multipart() else [msg]):
        if part.get_content_maintype() == "multipart" or part.get_filename():
            continue
        ctype = part.get_content_type()
        if ctype not in ("text/plain", "text/html"):
            continue
        try:
            payload = part.get_payload(decode=True) or b""
            text = payload.decode(part.get_content_charset() or "utf-8", "replace")
        except Exception:
            continue
        if ctype == "text/plain" and plain is None:
            plain, flowed = text, str(part.get_param("format") or "").lower() == "flowed"
        elif ctype == "text/html" and rich is None:
            rich = text
    if plain and plain.strip():
        return clean.unwrap(plain, flowed)
    return clean.html_to_text(rich) if rich else ""


def gmail_mbox(path, own_emails: list[str]) -> Iterator[Record]:
    """Sent mail from a Google Takeout mbox. A message counts as sent when it carries the
    Sent label or its From address is one of `own_emails`."""
    own = {e.lower() for e in own_emails}
    seen, n = Counter(), 0
    for msg in mailbox.mbox(str(path), create=False):
        sender = [a.lower() for _, a in getaddresses([_header(msg, "From")])]
        labels = _header(msg, "X-Gmail-Labels")
        if not (any(a in own for a in sender) or clean.SENT_LABEL.search(labels)):
            seen.update(sender[:1])
            continue
        if clean.SKIP_LABEL.search(labels):
            continue
        n += 1
        subject = _header(msg, "Subject").strip()
        raw = re.sub(r"(?m)^>(>*From )", r"\1", _body(msg))      # undo the mbox escaping of lines that start with "From "
        if clean.CAL.match(subject) or clean.AUTO.search(raw[:600]):
            continue
        to = [a.lower() for _, a in getaddresses([_header(msg, "To")]) if a]
        others = [a for a in to if a not in own]
        if to and not others:
            continue
        text, rest = clean.clean_own(raw)
        if wc(text) < 1:
            continue
        try:
            ts = parsedate_to_datetime(_header(msg, "Date")).astimezone(timezone.utc).isoformat(timespec="seconds")
        except Exception:
            ts = ""
        first = others[0] if others else ""
        # What stands under a forward is somebody else's mail being passed on, not a message the author is answering.
        forwarded = bool(re.match(r"(?i)\s*(fwd?|wg|tr|пересл\w*)\s*:", subject)) or any(clean.HDR2.match(x.strip()) and re.search(r"(?i)forward|пересыл|doorgestuurd|weitergeleitet", x) for x in rest[:3])
        yield Record(
            id=hash_id("gmail", _header(msg, "Message-ID") or subject + ts), source="gmail", register="email", ts=ts,
            text=text, reply_to="" if forwarded else clean.quoted_incoming(rest, EXCERPT), to=hash_id(first) if first else "",
            to_kind=first.split("@")[-1] if first else "", subject=subject[:140],
        )
    if not n and seen:
        _note(f"{path}: no message is from an address in own_emails or carries the Sent label. Most mail in it is from: {_top(seen)}")


# ---------------------------------------------------------------- assistant chat exports

def _pasted(text: str) -> bool:
    return "```" in text or text.count("\n") > 14 or wc(text) > 300


def chat_export(path) -> Iterator[Record]:
    """The person's own turns from a Claude or ChatGPT `conversations.json`."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    for conv in data if isinstance(data, list) else data.get("conversations", []):
        if "chat_messages" in conv:                       # Claude export
            conv_id = conv.get("uuid", "")
            for m in conv["chat_messages"]:
                if m.get("sender") != "human":
                    continue
                text = m.get("text") or "\n".join(c.get("text", "") for c in m.get("content", []) if c.get("type") == "text")
                yield from _chat_record("claude", conv_id, m.get("uuid", ""), m.get("created_at", ""), text)
        elif "mapping" in conv:                           # ChatGPT export
            conv_id = conv.get("id") or conv.get("conversation_id", "")
            for node in conv["mapping"].values():
                m = node.get("message") or {}
                if (m.get("author") or {}).get("role") != "user":
                    continue
                content = m.get("content") or {}
                if content.get("content_type") not in ("text", "multimodal_text"):      # typed text, with or without a picture
                    continue
                text = "\n".join(p for p in content.get("parts", []) if isinstance(p, str))
                t = m.get("create_time")
                ts = datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="seconds") if t else ""
                yield from _chat_record("chatgpt", conv_id, m.get("id", ""), ts, text)


def _chat_record(source, conv_id, msg_id, ts, text) -> Iterator[Record]:
    text = (text or "").strip()
    if not text:
        return
    flags = ["pasted"] if _pasted(text) else []
    yield Record(id=hash_id(source, conv_id, msg_id or text[:80]), source=source, register="chat", ts=str(ts)[:19],
                 text=text[:4000], to=hash_id(conv_id), to_kind="assistant", flags=flags)


# ---------------------------------------------------------------- LinkedIn data export

def _open_export(path) -> dict[str, str]:
    """Map lower-case base name to file text, from a folder or a zip."""
    p, out = Path(path), {}
    if p.is_dir():
        for f in p.rglob("*.csv"):
            out[f.name.lower()] = f.read_text(encoding="utf-8-sig", errors="replace")
    else:
        with zipfile.ZipFile(p) as z:
            for name in z.namelist():
                if name.lower().endswith(".csv"):
                    out[Path(name).name.lower()] = z.read(name).decode("utf-8-sig", "replace")
    return out


def _rows(text: str, must_have: str) -> list[dict]:
    """LinkedIn puts free-text notes above the header in some files: skip to the header row."""
    lines = text.splitlines(keepends=True)
    start = next((i for i, ln in enumerate(lines) if must_have.lower() in ln.lower()), 0)
    body = "".join(lines[start:])
    # Comments.csv escapes a quote inside a cell with a backslash, where the other files double it
    rows = csv.DictReader(io.StringIO(body), escapechar="\\") if '\\"' in body else csv.DictReader(io.StringIO(body))
    return [{(k or "").strip().lower(): (v or "") for k, v in r.items()} for r in rows]


def _li_text(s: str) -> str:
    s = re.sub(r"(?i)<br\s*/?>|</p>", "\n", s or "")
    return html.unescape(re.sub(r"<[^>]+>", "", s)).replace("\r\n", "\n").strip()


def _li_share(s: str) -> str:
    """Shares.csv wraps every line of a post in quotes of its own, so a parsed cell has a quote on each side of a line break."""
    if '"\n' not in s and '\n"' not in s:
        return s
    lines = s.replace("\r\n", "\n").split("\n")
    for i, ln in enumerate(lines):
        if i > 0 and ln.startswith('"'):
            ln = ln[1:]
        if i < len(lines) - 1 and ln.endswith('"'):
            ln = ln[:-1]
        lines[i] = ln
    return "\n".join(lines)


def _li_ts(s: str) -> str:
    s = (s or "").strip().replace(" UTC", "")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%m/%d/%y, %I:%M %p"):
        try:
            return datetime.strptime(s, fmt).isoformat(timespec="seconds")
        except ValueError:
            pass
    return s[:19]


def linkedin(path, own_names: list[str]) -> Iterator[Record]:
    """Messages, comments and posts from a LinkedIn data export (folder or zip)."""
    files = _open_export(path)
    own = {n.strip().lower() for n in own_names}
    if "messages.csv" in files:
        rows = _rows(files["messages.csv"], "conversation id")
        rows.sort(key=lambda r: (r.get("conversation id", ""), _li_ts(r.get("date", ""))))
        last_other: dict[str, str] = {}
        seen, n = Counter(), 0
        for r in rows:
            conv, text = r.get("conversation id", ""), _li_text(r.get("content", ""))
            if not text or r.get("is message draft", "").strip().lower() in ("yes", "true"):
                continue
            seen[r.get("from", "").strip()] += 1
            if r.get("from", "").strip().lower() in own:
                n += 1
                ts = _li_ts(r.get("date", ""))
                yield Record(id=hash_id("li-msg", conv, ts, text[:60]), source="linkedin", register="dm", ts=ts, text=text,
                             reply_to=_excerpt(last_other.get(conv, "")), to=hash_id(conv), to_kind="linkedin")
            else:
                last_other[conv] = text
        if not n and seen:
            _note(f"{path}: no message in messages.csv is from a name in own_names. The names in its FROM column: {_top(seen, 5)}")
    if "comments.csv" in files:
        for r in _rows(files["comments.csv"], "message"):
            text, ts = _li_text(r.get("message", "")), _li_ts(r.get("date", ""))
            if text:
                yield Record(id=hash_id("li-com", ts, text[:60]), source="linkedin", register="comment", ts=ts, text=text,
                             to=hash_id(r.get("link", "")), to_kind="linkedin")
    if "shares.csv" in files:
        for r in _rows(files["shares.csv"], "sharecommentary"):
            text, ts = _li_text(_li_share(r.get("sharecommentary", ""))), _li_ts(r.get("date", ""))
            if text:
                yield Record(id=hash_id("li-post", ts, text[:60]), source="linkedin", register="post", ts=ts, text=text,
                             to_kind="linkedin")


# ---------------------------------------------------------------- Telegram Desktop export

def _tg_text(t) -> str:
    if isinstance(t, str):
        return t
    return "".join(p if isinstance(p, str) else p.get("text", "") for p in (t or []))


def telegram(path, own_names: list[str]) -> Iterator[Record]:
    """The person's own messages from a Telegram Desktop JSON export (one chat or a full export)."""
    if Path(path).is_dir() and (Path(path) / "result.json").exists():
        path = Path(path) / "result.json"
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    own_id = (data.get("personal_information") or {}).get("user_id")
    own_from = f"user{own_id}" if own_id else None
    own = {n.strip().lower() for n in own_names}
    chats = (data.get("chats") or {}).get("list") if "chats" in data else [data]
    seen, n = Counter(), 0
    for chat in chats or []:
        chat_id, kind = str(chat.get("id", "")), chat.get("type", "")
        if kind in ("saved_messages", "bot_chat", "public_channel", "private_channel"):
            continue
        index, last_other = {}, ""
        for m in chat.get("messages", []):
            if m.get("type") != "message":
                continue
            text = _tg_text(m.get("text")).strip()
            index[m.get("id")] = (m, text)
            mine = (own_from and m.get("from_id") == own_from) or (m.get("from") or "").strip().lower() in own
            if not mine:
                if text:
                    last_other = text
                    seen[(m.get("from") or "").strip() or "(deleted account)"] += 1
                continue
            n += 1
            if not text or m.get("forwarded_from") or m.get("via_bot"):
                continue
            ref = index.get(m.get("reply_to_message_id"))
            reply = ref[1] if ref and ref[0].get("from_id") != m.get("from_id") else last_other
            yield Record(id=hash_id("tg", chat_id, m.get("id")), source="telegram", register="dm", ts=str(m.get("date", ""))[:19],
                         text=text, reply_to=_excerpt(reply), to=hash_id(chat_id), to_kind=kind)
    if not n and seen:
        _note(f"{path}: no message is from a name in own_names. The people writing in it: {_top(seen, 5)}")


# ---------------------------------------------------------------- X archive

_X_TWEETS = re.compile(r"^tweets?(-part\d+)?\.js$")
_X_NOTES = re.compile(r"^note[-_]tweet(-part\d+)?\.js$")
_X_ACCOUNT = re.compile(r"^account\.js$")


def _x_files(path, pattern) -> list[str]:
    """The text of every file of the archive whose name matches. A large archive splits its posts over tweets.js, tweets-part1.js and so on."""
    p = Path(path)
    if p.is_dir():
        return [f.read_text(encoding="utf-8", errors="replace") for f in sorted(p.rglob("*.js")) if pattern.match(f.name)]
    if p.suffix.lower() == ".zip":
        with zipfile.ZipFile(p) as z:
            return [z.read(n).decode("utf-8", "replace") for n in sorted(z.namelist()) if pattern.match(Path(n).name)]
    return [p.read_text(encoding="utf-8", errors="replace")] if pattern.match(p.name) else []


def _x_json(raw: str) -> list:
    start = raw.find("[")
    return json.loads(raw[start:]) if start >= 0 else []


def _x_key(text: str) -> str:
    return " ".join(text.split())[:120].lower()


def x_archive(path) -> Iterator[Record]:
    """Own posts and replies from an X archive. Reposts are skipped. A reply to yourself is part of a thread and counts as a post.
    Long posts live in `data/note-tweet.js`; the shortened copy of each in `data/tweets.js` is skipped."""
    if Path(path).is_file() and Path(path).suffix.lower() == ".js" and (_X_TWEETS.match(Path(path).name) or _X_NOTES.match(Path(path).name)):
        path = Path(path).parent        # one file of an unpacked archive: its neighbours hold the rest of the posts
    own_ids = {str((e.get("account") or e).get("accountId", "")) for raw in _x_files(path, _X_ACCOUNT) for e in _x_json(raw)} - {""}
    long_starts = []
    for raw in _x_files(path, _X_NOTES):
        for entry in _x_json(raw):
            n = entry.get("noteTweet", entry)
            text = html.unescape(((n.get("core") or {}).get("text") or n.get("text") or "")).strip()
            if text:
                long_starts.append(_x_key(text))
                yield Record(id=hash_id("x-note", n.get("noteTweetId") or text[:80]), source="x", register="post", ts=str(n.get("createdAt", ""))[:19],
                             text=text[:8000], to_kind="public")
    if Path(path).is_file() and Path(path).suffix.lower() == ".js" and not _X_TWEETS.match(Path(path).name) and not _X_NOTES.match(Path(path).name):
        _note(f"{path}: not a file of an X archive that holds posts. Pass the zip, the unpacked folder, or data/tweets.js")
    for raw in _x_files(path, _X_TWEETS):
        for entry in _x_json(raw):
            t = entry.get("tweet", entry)
            full = html.unescape(t.get("full_text") or t.get("text") or "")
            if not full or full.startswith("RT @") or t.get("retweeted") is True:
                continue
            to_user = str(t.get("in_reply_to_user_id_str") or t.get("in_reply_to_user_id") or "")
            reply = bool(t.get("in_reply_to_status_id_str") or t.get("in_reply_to_status_id") or to_user) and to_user not in own_ids
            text = re.sub(r"\s*https://t\.co/\w+", "", full)
            if reply:
                text = re.sub(r"^(@\w+\s+)+", "", text)
            text = text.strip()
            if not text:
                continue
            cut = _x_key(text.rstrip("…. "))
            if len(cut) > 60 and any(s.startswith(cut[:100]) for s in long_starts):
                continue
            try:
                ts = datetime.strptime(t.get("created_at", ""), "%a %b %d %H:%M:%S %z %Y").strftime("%Y-%m-%dT%H:%M:%S")
            except ValueError:
                ts = str(t.get("created_at", ""))[:19]
            yield Record(id=hash_id("x", t.get("id_str") or t.get("id") or text[:80]), source="x", register="xreply" if reply else "xpost", ts=ts,
                         text=text, to=hash_id(t.get("in_reply_to_screen_name", "")) if reply else "", to_kind="reply" if reply else "public")


# ---------------------------------------------------------------- GitHub history

_TRAILER = re.compile(r"^(co-authored-by|signed-off-by|claude-session|reviewed-by|change-id)\s*:.*$|^.*generated with \[?claude code.*$", re.I | re.M)
_AI_AUTHOR = re.compile(r"co-authored-by:.*(claude|copilot|cursor|codex|gemini|devin|aider|noreply@anthropic\.com|\[bot\])|generated with \[?claude code", re.I)
_AUTO = re.compile(r"^(merge\b|revert\b|bump\b|initial commit$|wip$|update \S+$|release v?\d)", re.I)


def _git_commits(repo: Path, own_emails: list[str], own_names: list[str]) -> Iterator[Record]:
    fmt = "%H%x1f%aI%x1f%ae%x1f%an%x1f%B%x1e"
    res = subprocess.run(["git", "-C", str(repo), "log", "--no-merges", f"--format={fmt}"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res.returncode != 0:
        raise SystemExit(f"git log failed in {repo}: {res.stderr.strip()[:200]}")
    emails, names = {e.lower() for e in own_emails}, {n.lower() for n in own_names}
    others = Counter()
    for chunk in res.stdout.split("\x1e"):
        parts = chunk.strip("\n").split("\x1f")
        if len(parts) < 5:
            continue
        if parts[2].lower() not in emails and parts[3].lower() not in names:
            if "[bot]" not in parts[3]:
                others[f"{parts[3]} <{parts[2]}>"] += 1
            continue
        sha, ts, body = parts[0], parts[1][:19], parts[4]
        text = re.sub(r"\n{3,}", "\n\n", _TRAILER.sub("", body)).strip()
        if not text or _AUTO.match(text):
            continue
        yield Record(id=hash_id("git", sha), source="github", register="dev", ts=ts, text=text[:4000], to=hash_id(repo.resolve().name),
                     to_kind="commit", subject=text.split("\n")[0][:120], flags=["ai:coauthored"] if _AI_AUTHOR.search(body) else [])
    if others:
        _note(f"{repo}: commits by other authors were not read: {_top(others)}. If one of these is you (GitHub's web editor commits under "
              "a users.noreply.github.com address), add the address to own_emails or the name to own_names and run ingest again")


def _gh_items(path: Path) -> Iterator[Record]:
    raw = path.read_text(encoding="utf-8")
    data = json.loads(raw) if raw.lstrip().startswith("[") else [json.loads(x) for x in raw.splitlines() if x.strip()]
    for it in data:
        if not isinstance(it, dict) or (it.get("user") or {}).get("type") == "Bot":
            continue
        body, title = (it.get("body") or "").replace("\r\n", "\n").strip(), (it.get("title") or "").strip()
        body = re.sub(r"<!--.*?-->", "", body, flags=re.S).strip()
        kind = "review" if "diff_hunk" in it or "pull_request_review_id" in it else "pr" if "pull_request" in it else "issue" if title else "comment"
        text = (title + "\n\n" + body).strip() if title else body
        if not text:
            continue
        flags = (["pasted"] if _pasted(body) else []) + (["ai:coauthored"] if _AI_AUTHOR.search(body) else [])
        yield Record(id=hash_id("gh", it.get("node_id") or it.get("html_url") or it.get("id") or text[:80]), source="github", register="dev",
                     ts=str(it.get("created_at", ""))[:19], text=text[:4000], to=hash_id(str(it.get("repository_url") or it.get("html_url", ""))[:60]),
                     to_kind=kind, subject=title[:120], flags=flags)


def github(path, own_emails: list[str], own_names: list[str]) -> Iterator[Record]:
    """Commit messages from a local clone, or pull requests, issues and comments from a JSON file saved with `gh api`."""
    p = Path(path)
    if p.is_dir():
        yield from _git_commits(p, own_emails, own_names)
    else:
        yield from _gh_items(p)


# ---------------------------------------------------------------- plain text files

def text_files(spec: str) -> Iterator[Record]:
    """`register=path`. A file or a folder of .txt and .md files. A line of three dashes splits one file into several texts."""
    register, _, path = spec.partition("=")
    if not path:
        raise SystemExit("--text takes register=path, for example post=exports/posts")
    if register.strip() not in REGISTERS:
        raise SystemExit(f"--text {spec}: {register.strip()!r} is not a register. Use one of: {', '.join(REGISTERS)}")
    p = Path(path)
    files = sorted(f for f in p.rglob("*") if f.suffix.lower() in (".txt", ".md")) if p.is_dir() else [p]
    for f in files:
        ts = ""      # a text file carries no date of writing: the file's own date is the day it was saved or copied
        for n, part in enumerate(re.split(r"(?m)^\s*---+\s*$", f.read_text(encoding="utf-8", errors="replace"))):
            text = part.strip()
            if text:
                yield Record(id=hash_id("text", f.name, n, text[:80]), source="text", register=register.strip(), ts=ts, text=text[:8000], to_kind="file")
