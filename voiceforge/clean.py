"""Mail cleaning: quoted history, signatures, forwarded blocks, HTML bodies.

Handles Gmail, Apple Mail and Outlook quote headers in English, Russian, Dutch and German.
"""
import html as _html
import re

EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
SIG = re.compile(r"^(sent from my .{2,40}|sent from .{2,30} for (ios|android|iphone)|отправлено с .{2,40}|verstuurd vanaf mijn .{2,40}|get outlook for .{2,20})\.?$", re.I)
HDR1 = re.compile(r"^(on\s.{4,220}\swrote|am\s.{4,220}\sschrieb.{0,40}|op\s.{4,220}\sschreef.{0,60}|le\s.{4,220}\sa écrit|.{4,220}\s(пишет|написал|написала|написал\(а\)))\s*:\s*$", re.I)
HDR2 = re.compile(r"^-{2,}\s*(original message|forwarded message|исходное сообщение|пересылаемое сообщение|пересылаемое письмо|oorspronkelijk bericht|doorgestuurd bericht).*$|^begin forwarded message:\s*$|^_{8,}\s*$", re.I)
HDRF = re.compile(r"^(from|от|van|von)\s*:\s*\S", re.I)
HDRN = re.compile(r"^(sent|date|subject|to|cc|дата|тема|кому|отправлено|datum|onderwerp|aan|verzonden|betreff|gesendet)\s*:", re.I)
LEAD = re.compile(r"^(on|am|op|le)\s", re.I)
CAL = re.compile(r"^(invitation|updated invitation|accepted|declined|tentatively accepted|tentative|canceled event|cancelled event|updated video conference|new event|приглашение|принято|отклонено|uitnodiging|geaccepteerd)\b", re.I)
AUTO = re.compile(r"this event has been updated|invitation from google calendar|you are receiving this (email|courtesy)|automatic reply|out of office|автоответ", re.I)
BOT = re.compile(r"no[\-_.]?reply|do[\-_.]?not[\-_.]?reply|notification|mailer-daemon|postmaster|newsletter|digest@|alerts?@|updates?@|news@|marketing@|receipts?@|invoice|billing@|bounce|@(.*\.)?(linkedin|github|gitlab|slack|atlassian|notion|stripe|calendly|docusign|substack|medium|facebookmail|zoom)\.(com|us|so)", re.I)


def emails(s):
    return [x.lower() for x in EMAIL.findall(s or "")]

def who(s):
    return re.sub(r"<.*?>|\"", "", s or "").strip()

def _plain(h):
    h = re.sub(r"(?i)<br\s*/?>", "\n", h)
    h = re.sub(r"(?i)</(div|p|li|tr|h[1-6])>", "\n", h)
    h = re.sub(r"(?s)<[^>]+>", "", h)
    return _html.unescape(h).replace("\xa0", " ")

def html_to_text(h):
    """Text of an HTML body. Everything from the first blockquote on is the quoted history: it is kept, marked with '>'."""
    h = re.sub(r"(?is)<(script|style|head)\b.*?</\1>", "", h)
    m = re.search(r"(?i)<blockquote\b", h)
    if not m:
        return _plain(h)
    quoted = "\n".join("> " + ln.strip() for ln in _plain(h[m.start():]).split("\n") if ln.strip())
    return _plain(h[:m.start()]) + "\n" + (quoted or "> ") + "\n"

def norm_lines(text):
    text = text or ""
    if text.count("<") > 5 and re.search(r"<(html|div|br|p|span|body|meta|table)\b", text[:3000], re.I):
        text = html_to_text(text)
    return text.replace("\r\n", "\n").replace("\r", "\n").replace("￼", "").replace("​", "").split("\n")

def split_quote(text):
    lines = norm_lines(text)
    cut = len(lines)
    for i, ln in enumerate(lines):
        s = ln.strip()
        if s.startswith(">") or HDR2.match(s) or HDR1.match(s):
            cut = i
            break
        if LEAD.match(s):
            j1 = s + " " + (lines[i + 1].strip() if i + 1 < len(lines) else "")
            j2 = j1 + " " + (lines[i + 2].strip() if i + 2 < len(lines) else "")
            if HDR1.match(j1) or HDR1.match(j2):
                cut = i
                break
        if HDRF.match(s) and any(HDRN.match(x.strip()) for x in lines[i + 1:i + 5]):
            cut = i
            break
    own = lines[:cut]
    rest = lines[cut:]
    if rest and rest[0].strip().startswith(">"):
        # An answer written between the quoted lines: what is not quoted, up to the next quote header, is the author's.
        between, stop = [], len(rest)
        for i, ln in enumerate(rest):
            s = ln.strip()
            if HDR1.match(s) or HDR2.match(s) or (HDRF.match(s) and any(HDRN.match(x.strip()) for x in rest[i + 1:i + 5])):
                stop = i
                break
            if not s.startswith(">"):
                between.append(ln)
        if any(x.strip() and not SIG.match(x.strip()) for x in between):
            own = own + [""] + between
            rest = [ln for ln in rest[:stop] if ln.strip().startswith(">")] + rest[stop:]
    while own and not own[-1].strip():
        own.pop()
    if rest and rest[0].strip().startswith(">") and own:
        tail = own[-1].strip()
        prev = own[-2].strip() if len(own) > 1 else ""
        if tail.endswith(":") and re.search(r"@|\d{4}|\d{1,2}[:.]\d{2}", prev + " " + tail):
            drop = 1
            if prev and not prev.endswith((".", "!", "?")) and re.search(r"\d{4}|\d{1,2}[:.]\d{2}", prev) and len(tail) < 60:
                drop = 2
            own = own[:-drop]
    return own, rest

def clean_own(text):
    own, rest = split_quote(text)
    out = []
    for ln in own:
        s = ln.rstrip()
        if s.strip() in ("--", "—"):
            break
        if SIG.match(s.strip()):
            continue
        out.append(s)
    txt = re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()
    return txt, rest

def quoted_incoming(rest, cap):
    out = []
    has_gt = any(x.strip().startswith(">") for x in rest)
    started = False
    for ln in rest:
        s = ln.strip()
        if has_gt:
            if not s.startswith(">"):
                if started and s:
                    break
                continue
            body = re.sub(r"^>\s?", "", s)
            if body.startswith(">") or HDR1.match(body) or HDR2.match(body):
                if started:
                    break
                continue
            started = True
            out.append(body)
        else:
            hdr = HDRF.match(s) or HDR1.match(s) or HDR2.match(s)
            if not started and (hdr or HDRN.match(s) or not s):
                continue
            if started and hdr:
                break
            started = True
            out.append(s)
        if sum(len(x) + 1 for x in out) > cap:
            break
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()[:cap]
