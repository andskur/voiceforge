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
GREET = re.compile(r"^(hi there|hi|hello|hey|heya|hiya|yo|dear|good (morning|afternoon|evening)|morning|greetings|добрый (день|вечер)|доброе утро|здравствуйте|здравствуй|привет|приветствую|уважаем(ый|ая|ые)|дорог(ой|ая|ие)|"
                   r"beste|hoi|hallo|geachte|goedemorgen|goedemiddag|goedenavond|dag|liebe[rs]?|guten (tag|morgen|abend)|sehr geehrte[rs]?|servus|moin|grüß gott|"
                   r"bonjour|bonsoir|salut|ch[èe]re?|hola|buen[oa]s (d[ií]as|tardes)|estimad[oa]|ciao|buongiorno|gentile)(?![^\W\d_])", re.I)
TITLE = re.compile(r"^(frau|herr|mr|mrs|ms|miss|dr|prof|mevrouw|meneer|madame|monsieur|господин|госпожа)\b\.?", re.I)
CLOSE = re.compile(r"^(kind regards|best regards|warm regards|warmly|regards|best|all the best|best wishes|thanks|thank you|many thanks|thanks in advance|thanks a lot|thanks again|thx|tnx|ty|cheers|sincerely|yours|talk soon|br|"
                   r"с уважением|с наилучшими пожеланиями|с наилучшими|всего наилучшего|спасибо|заранее спасибо|благодарю|всего доброго|хорошего дня|до связи|на связи|обнимаю|"
                   r"met vriendelijke groet|met vriendelijke groeten|vriendelijke groet|groet|groeten|groetjes|alvast bedankt|bedankt|mvg|"
                   r"viele grüße|mit freundlichen grüßen|freundliche grüße|herzliche grüße|beste grüße|liebe grüße|schöne grüße|viele liebe grüße|gruß|grüße|lg|vg|mfg|danke|vielen dank|besten dank|"
                   r"cordialement|bien cordialement|bien à vous|merci|saludos|un saludo|gracias|cordiali saluti|grazie)(\s*[,!.]|\s*[:;=]-?[)D]|\s*=\))?(\s*,?\s+[^\W\d_][^\W\d_.]{0,14}\.?)?$", re.I)
NO_GREETING, NO_SIGNOFF = "(no greeting)", "(none)"
# Marks that default model prose is full of. Where the author never types one in a register, a draft that has it stands out in any language.
HABITS = {"an em dash": r"—", "a semicolon": r";(?![)\-])", "an exclamation mark": r"!", "an emoji": r"[\U0001F300-\U0001FAFF\u2600-\u27BF]",
          "a bulleted or numbered list": r"(?:^|\n)\s*(?:\d+[.)]|[-•*])\s+\S", "bold or heading markup": r"\*\*\S|(?:^|\n)#{1,4} \S"}


def lines(text: str) -> list[str]:
    return [s.strip() for s in (text or "").split("\n") if s.strip()]


def tokens(text: str) -> list[str]:
    return re.findall(r"[^\W_]+(?:['’][^\W_]+)?", re.sub(r"https?:\S+", " ", (text or "").lower()))


def sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?…])\s+|\n+", text or "") if s.strip()]


def _key(line: str) -> str:
    return re.sub(r"[\s,!.]+$", "", line.strip().lower())


def learn_forms(texts: list[str]) -> dict:
    """Greeting words and closing lines this author uses often enough to count as their forms, whatever the language.
    A closing line is a short last line that keeps coming back. A greeting word is a first word that keeps coming back
    in front of a changing name. Both are counted, never guessed from a list."""
    n = len(texts)
    need = max(3, round(n * 0.04))
    last, first = Counter(), {}
    for t in texts:
        ls = lines(t)
        if len(ls) < 2:
            continue
        tail = [x for x in ls[-2:] if wc(x) <= 4 and len(x) <= 34 and not x.endswith("?")]
        if ls[-1] in tail:
            for x in (tail if len(ls) > 2 else tail[-1:]):
                last[_key(x)] += 1
        m = re.match(r"^([^\W\d_]+)\s+((?:[^\W\d_.]+\.?\s+)?[^\W\d_\-]+)\s*[,!]$", ls[0])
        if m:
            first.setdefault(m.group(1).lower(), []).append(m.group(2).lower())
    return {"close": sorted(k for k, c in last.items() if c >= need and k),
            "greet": sorted(w for w, names in first.items() if len(names) >= need and len(set(names)) >= 3)}


def opener(text: str, learned: dict | None = None) -> str:
    ls = lines(text)
    if not ls or wc(ls[0]) > 7:
        return NO_GREETING
    a = ls[0]
    punct = a[-1] if a[-1] in ",!.:" else ""
    m = GREET.match(a)
    if not m and learned and a.split()[0].lower() in learned.get("greet", ()) and len(ls) > 1 and wc(a) <= 4:
        m = re.match(r"^\S+", a)
    if m:
        after = a[m.end():]
        comma = bool(re.match(r"\s*,", after))
        rest = re.sub(r"[,!.:]+$", "", re.sub(r"^[\s,]+", "", after)).strip()
        title = TITLE.match(rest)
        name = (title.group(0) + " {name}" if title and rest[title.end():].strip() else "{name}") if rest else ""
        return m.group(0) + ((", " if comma else " ") + name if name else "") + punct
    m2 = re.match(r"^([^\W\d_][^\W\d_ \-]{1,30}),\s*(.+?)[.!,]?$", a)
    if m2 and GREET.match(m2.group(2)):
        return "{name}, " + m2.group(2).lower() + punct
    if len(ls) > 1 and re.match(r"^[^\W\d_][^\W\d_\-]{1,20}\s*[-–—]$", a):
        return "{name} -"
    if re.match(r"^[^\W\d_][^\W\d_\-]{1,20},$", a) and (a[0].isupper() or len(ls) > 1):
        return "{name},"
    return NO_GREETING


def signoff(text: str, learned: dict | None = None) -> str:
    ls = lines(text)
    n = len(ls)
    if not n:
        return NO_SIGNOFF
    known = set((learned or {}).get("close", ()))
    if n > 1:
        tail = []
        for ln in reversed(ls[max(1, n - 2):]):
            if _key(ln) in known or (CLOSE.match(ln) and wc(ln) <= 4):
                tail.insert(0, ln)
            else:
                break
        if tail:
            return " / ".join(tail)
    for i in range(n - 1, max(-1, n - 4), -1):
        if CLOSE.match(ls[i]) and i > 0:           # a message that is one line is a message, not a sign-off
            name = ls[i + 1] if i + 1 < n and wc(ls[i + 1]) <= 3 and ls[i + 1][-1] not in ".!?" else ""
            return ls[i] + (" / " + name if name else "")
    last = ls[-1]
    if n > 1 and wc(last) <= 2 and (last[0].isupper() or len(last) <= 2) and re.match(r"^[^\W\d_][^\W\d_.\- ]{0,24}\.?$", last):
        return "(name only) / " + last
    return NO_SIGNOFF


def body_only(text: str, learned: dict | None = None) -> str:
    """The text without its greeting line and its closing lines. Empty lines between paragraphs are kept."""
    raw = [s.strip() for s in (text or "").strip().split("\n")]
    if raw and opener(text, learned) != NO_GREETING:
        raw = raw[1:]
    so = signoff(text, learned)
    if so != NO_SIGNOFF:
        parts = so.replace("(name only) / ", "").split(" / ")
        while raw and (not raw[-1] or raw[-1] in parts):
            raw = raw[:-1]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(raw)).strip()


def pct(values, p: float):
    if not values:
        return 0
    s = sorted(values)
    return s[min(len(s) - 1, int(p * len(s)))]


def phrase_bank(texts: list[str], limit: int = 22, learned: dict | None = None) -> list[dict]:
    seen: dict[str, set] = {}
    for idx, text in enumerate(texts):
        for sent in sentences(body_only(text, learned)):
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
        if any(len(ks & set(o[0].split())) >= max(2, min(n, o[2]) - 2) and o[0] not in k for o in out):
            continue          # a shifted window over a phrase already taken
        out = [o for o in out if not (o[0] in k and c >= o[1] * 0.7)]
        out.append((k, c, n))
    return [{"phrase": k, "count": c} for k, c, _ in out]


def text_metrics(text: str, learned: dict | None = None) -> dict:
    """The numbers a single draft is compared on."""
    sl = [wc(s) for s in sentences(body_only(text, learned)) if wc(s) > 0]
    return {
        "words": wc(text),
        "sentence_len_p50": pct(sl, .5),
        "sentence_len_spread": (pct(sl, .9) - pct(sl, .1)) if sl else 0,
        "short_sentence_share": round(100 * sum(1 for x in sl if x <= 4) / len(sl)) if sl else 0,
        "opener": opener(text, learned),
        "signoff": signoff(text, learned),
    }


ADDRESS = {   # formal and informal address of the reader, in the languages that mark it
    "de": (r"(?<=[a-zäöüß,;] )(Sie|Ihnen|Ihre?[mnrs]?)\b", r"(?i)\b(du|dir|dich|dein(e|en|em|er|es)?|euch|euer|eure)\b", "Sie", "du"),
    "ru": (r"(?i)\b(вы|вас|вам|вами|ваш(а|е|и|его|ей|ему|им|их)?)\b", r"(?i)\b(ты|тебя|тебе|тобой|тво(й|я|ё|и|его|ей|ему|им|их))\b", "вы", "ты"),
    "nl": (r"(?i)\b(u|uw)\b", r"(?i)\b(je|jij|jou|jouw)\b", "u", "je"),
}


def address(text: str, lang: str) -> tuple[bool, bool]:
    """Whether the text addresses its reader formally, informally (or both)."""
    if lang not in ADDRESS:
        return False, False
    formal, informal = ADDRESS[lang][:2]
    return bool(re.search(formal, text or "")), bool(re.search(informal, text or ""))


def stats(texts: list[str], lang: str, register: str | None = None) -> dict:
    n = len(texts)
    words = [wc(t) for t in texts]
    # Greeting and closing lines are a thing of mail and messages. In posts, commits and chat turns a short last line is content.
    learned = learn_forms(texts) if register in (None, "email", "dm") else {"close": [], "greet": []}
    addr = [address(t, lang) for t in texts]
    core = [body_only(t, learned) for t in texts]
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
        "learned": learned,
        "address": {"formal": sum(1 for f, _ in addr if f), "informal": sum(1 for _, i in addr if i)},
        "openers": top([opener(t, learned) for t in texts]),
        "signoffs": top([signoff(t, learned) for t in texts]),
        "never_typed": [name for name, pat in HABITS.items() if n >= 30 and not count(pat)],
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
        "phrases": phrase_bank(texts, learned=learned),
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
    a = st.get("address") or {}
    if st["lang"] in ADDRESS and a.get("formal", 0) + a.get("informal", 0) >= 5:
        f, i = ADDRESS[st["lang"]][2:]
        if not a["informal"]:
            out.append(f"- Addresses the reader formally ({f}) in every message that addresses them ({a['formal']}). Never {i} in this register.")
        elif not a["formal"]:
            out.append(f"- Addresses the reader informally ({i}) in every message that addresses them ({a['informal']}). Never {f} in this register.")
        else:
            out.append(f"- Addresses the reader formally ({f}) in {a['formal']} messages and informally ({i}) in {a['informal']}. Go by the message being answered and by the examples.")
    if st.get("never_typed"):
        out.append("- Never typed in these messages, so never write one: " + ", ".join(st["never_typed"]) + ".")
    if st["phrases"]:
        out.append("- Repeated phrases, reuse where they fit: " + ", ".join(f'"{p["phrase"]}"' for p in st["phrases"][:18]) + ".")
    return "\n".join(out)
