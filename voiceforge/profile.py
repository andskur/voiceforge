"""Measured voice profile: numbers and verbatim phrases, no adjectives."""
from __future__ import annotations

import re
from collections import Counter

from . import markers
from .records import wc

STOP = set((
    "the a an and or to of in on at for with is are was be it this that i you we my your our me us as by from have has had "
    "will would can could if so but not do does am "
    "и в на с что это как я вы мы не по для за но от к у же бы то а о из "
    "de het een en van ik je u niet voor met dat is zijn we wij te op in").split())
GREET = re.compile(r"^(hi|hello|hey|dear|good (morning|afternoon|evening)|greetings|добрый (день|вечер)|доброе утро|здравствуйте|здравствуй|привет|beste|hoi|hallo|geachte|goedemorgen|goedemiddag|goedenavond|dag)(?![^\W\d_])", re.I)
CLOSE = re.compile(r"^(kind regards|best regards|warm regards|regards|best|best wishes|thanks|thank you|many thanks|thanks in advance|thanks a lot|cheers|sincerely|br|с уважением|спасибо|заранее спасибо|благодарю|met vriendelijke groet|met vriendelijke groeten|vriendelijke groet|groet|groeten|groetjes|alvast bedankt|bedankt|mvg|viele grüße|mit freundlichen grüßen)[,!.]?$", re.I)
NO_GREETING, NO_SIGNOFF = "(no greeting)", "(none)"


def lines(text: str) -> list[str]:
    return [s.strip() for s in (text or "").split("\n") if s.strip()]


def tokens(text: str) -> list[str]:
    return re.findall(r"[^\W_]+(?:['’][^\W_]+)?", re.sub(r"https?:\S+", " ", (text or "").lower()))


def sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?…])\s+|\n+", text or "") if s.strip()]


def opener(text: str) -> str:
    ls = lines(text)
    if not ls or wc(ls[0]) > 7:
        return NO_GREETING
    a = ls[0]
    punct = a[-1] if a[-1] in ",!.:" else ""
    m = GREET.match(a)
    if m:
        after = a[m.end():]
        comma = bool(re.match(r"\s*,", after))
        rest = re.sub(r"[,!.:]+$", "", re.sub(r"^[\s,]+", "", after)).strip()
        return m.group(0).capitalize() + ((", " if comma else " ") + "{name}" if rest else "") + punct
    m2 = re.match(r"^([^\W\d_][^\W\d_ \-]{1,30}),\s*(.+?)[.!,]?$", a)
    if m2 and a[0].isupper() and GREET.match(m2.group(2)):
        return "{name}, " + m2.group(2).lower() + punct
    if re.match(r"^[^\W\d_][^\W\d_\-]{1,20},$", a) and a[0].isupper():
        return "{name},"
    return NO_GREETING


def signoff(text: str) -> str:
    ls = lines(text)
    n = len(ls)
    if not n:
        return NO_SIGNOFF
    for i in range(n - 1, max(-1, n - 4), -1):
        if CLOSE.match(ls[i]):
            name = ls[i + 1] if i + 1 < n and wc(ls[i + 1]) <= 3 and ls[i + 1][-1] not in ".!?" else ""
            return ls[i] + (" / " + name if name else "")
    last = ls[-1]
    if n > 1 and wc(last) <= 2 and last[0].isupper() and re.match(r"^[^\W\d_][^\W\d_.\- ]{1,24}$", last):
        return "(name only) / " + last
    return NO_SIGNOFF


def body_only(text: str) -> str:
    ls = lines(text)
    if ls and opener(text) != NO_GREETING:
        ls = ls[1:]
    so = signoff(text)
    if so != NO_SIGNOFF:
        parts = so.replace("(name only) / ", "").split(" / ")
        while ls and ls[-1] in parts:
            ls = ls[:-1]
    return "\n".join(ls)


def pct(values, p: float):
    if not values:
        return 0
    s = sorted(values)
    return s[min(len(s) - 1, int(p * len(s)))]


def phrase_bank(texts: list[str], limit: int = 22) -> list[dict]:
    seen: dict[str, set] = {}
    for idx, text in enumerate(texts):
        for sent in sentences(body_only(text)):
            tk = tokens(sent)
            for n in range(2, 6):
                for i in range(len(tk) - n + 1):
                    g = tk[i:i + n]
                    content = [x for x in g if x not in STOP]
                    if len(content) < (2 if n >= 4 else 1) or (g[0] in STOP and g[-1] in STOP and n < 4):
                        continue
                    if any(x.isdigit() for x in g):
                        continue
                    seen.setdefault(" ".join(g), set()).add(idx)
    need = 2 if len(texts) < 30 else 3
    cand = sorted(((k, len(v), k.count(" ") + 1) for k, v in seen.items() if len(v) >= need),
                  key=lambda c: -(c[1] * c[2] ** 1.4))
    out: list[tuple] = []
    for k, c, n in cand:
        if len(out) >= limit:
            break
        if any((k in o[0] and o[1] >= c * 0.7) or (o[0] in k and c < o[1] * 0.7) for o in out):
            continue
        ks = set(k.split())
        if any(len(ks & set(o[0].split())) >= max(2, min(n, o[2]) - 1) and o[0] not in k for o in out):
            continue          # a shifted window over a phrase already taken
        out = [o for o in out if not (o[0] in k and c >= o[1] * 0.7)]
        out.append((k, c, n))
    return [{"phrase": k, "count": c} for k, c, _ in out]


def text_metrics(text: str) -> dict:
    """The numbers a single draft is compared on."""
    sl = [wc(s) for s in sentences(body_only(text)) if wc(s) > 0]
    return {
        "words": wc(text),
        "sentence_len_p50": pct(sl, .5),
        "sentence_len_spread": (pct(sl, .9) - pct(sl, .1)) if sl else 0,
        "short_sentence_share": round(100 * sum(1 for x in sl if x <= 4) / len(sl)) if sl else 0,
        "opener": opener(text),
        "signoff": signoff(text),
    }


def stats(texts: list[str], lang: str) -> dict:
    n = len(texts)
    words = [wc(t) for t in texts]
    core = [body_only(t) for t in texts]
    sent = [sentences(c) for c in core]
    sl = [wc(s) for ss in sent for s in ss if wc(s) > 1]
    total_words = sum(words) or 1
    count = lambda pat, flags=0: sum(len(re.findall(pat, t, flags)) for t in texts)
    share = lambda pat, flags=0: round(100 * sum(1 for t in texts if re.search(pat, t, flags)) / n)
    top = lambda values, k=6: [{"form": f, "share": round(100 * c / n)} for f, c in Counter(values).most_common(k)]
    emo = Counter(e for t in texts for e in re.findall(r"[:;=]-?[)(DPp](?![A-Za-z0-9])|\)\)+", t))
    return {
        "n": n,
        "lang": lang,
        "words": {"p10": pct(words, .1), "p50": pct(words, .5), "p90": pct(words, .9)},
        "sentences_per_message": pct([len(s) for s in sent], .5),
        "sentence_len": {"p10": pct(sl, .1), "p50": pct(sl, .5), "p90": pct(sl, .9)},
        "short_sentence_share": round(100 * sum(1 for x in sl if x <= 4) / len(sl)) if sl else 0,
        "paragraphs": pct([max(1, len(re.split(r"\n\s*\n", c))) for c in core], .5),
        "openers": top([opener(t) for t in texts]),
        "signoffs": top([signoff(t) for t in texts]),
        "exclamations_per_100": round(100 * count(r"!") / n),
        "questions_per_100": round(100 * count(r"\?") / n),
        "ends_with_question": share(r"\?\s*(\n[^\n]{0,40}){0,3}\s*\Z"),
        "contractions_per_100w": round(100 * count(r"[a-z]['’](s|re|ll|ve|d|t|m)\b", re.I) / total_words, 1),
        "lowercase_i": count(r"(?<![A-Za-z'])i(?=[\s,.'’!?]|$)", re.M),
        "uppercase_i": count(r"(?<![A-Za-z'])I(?=[\s,.'’!?]|$)", re.M),
        "starts_lowercase": share(r"\A\s*[a-zа-яё]"),
        "no_final_period": round(100 * sum(1 for c in core if c and c.rstrip()[-1] not in ".!?…)") / n),
        "emoticons": [{"form": k, "count": c} for k, c in emo.most_common(5)],
        "bullets": share(r"^\s*(\d+[.)]|[-•*])\s+\S", re.M),
        "phrases": phrase_bank(texts),
        "marker_rates": markers.rates(texts, lang),
    }


def length_target(st: dict | None) -> dict:
    if not st:
        return {"min": 5, "max": 90, "cap": 130}
    top = max(12, st["words"]["p90"])
    return {"min": max(1, st["words"]["p10"]), "max": top, "cap": round(max(20, top * 1.3))}


def render(st: dict, register: str) -> str:
    """The measured profile as short plain lines a model can follow."""
    t = length_target(st)
    forms = lambda items: ", ".join(f'"{o["form"]}" {o["share"]}%' for o in items if o["share"] >= 3)
    out = [
        f"- Measured on {st['n']} of the author's own messages.",
        f"- Length: median {st['words']['p50']} words, 80% between {st['words']['p10']} and {st['words']['p90']}. Aim for {t['min']} to {t['max']}, never above {t['cap']}.",
        f"- Sentences: about {st['sentences_per_message']} per message, median {st['sentence_len']['p50']} words, rarely above {st['sentence_len']['p90']}. {st['short_sentence_share']}% of the sentences have four words or fewer.",
        f"- Body: usually {st['paragraphs']} paragraph{'s' if st['paragraphs'] > 1 else ''}.",
        f"- Greetings used: {forms(st['openers'])}.",
        f"- Sign-offs used (slash means a line break): {forms(st['signoffs'])}.",
        f"- Exclamation marks: {st['exclamations_per_100']} per 100 messages. Question marks: {st['questions_per_100']} per 100. Ends on a question in {st['ends_with_question']}% of messages.",
        f"- Lists or bullets: in {st['bullets']}% of messages. Starts in lower case in {st['starts_lowercase']}% of messages. Leaves off the final period in {st['no_final_period']}%.",
    ]
    if st["lang"] == "en":
        out.append(f"- Contractions: {st['contractions_per_100w']} per 100 words.")
        if st["lowercase_i"] > 2:
            out.append(f"- A lowercase \"i\" appears ({st['lowercase_i']} times against {st['uppercase_i']} capital). Keep it where it fits.")
    out.append("- Emoticons typed: " + ", ".join(f"{e['form']} ({e['count']})" for e in st["emoticons"]) + ". No other emoji." if st["emoticons"] else "- No emoji or emoticons.")
    if st["phrases"]:
        out.append("- Repeated phrases, reuse where they fit: " + ", ".join(f'"{p["phrase"]}"' for p in st["phrases"][:18]) + ".")
    return "\n".join(out)
