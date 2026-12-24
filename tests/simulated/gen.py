"""Simulated users with exports in the real vendor layouts. Writes exports + truth.json per persona."""
import base64, csv, io, json, os, random, subprocess, sys, textwrap, zipfile, quopri
from datetime import datetime, timedelta, timezone
from email.header import Header
from email.utils import format_datetime, formataddr
from pathlib import Path

OUT = Path(sys.argv[1])

def wrap78(text):
    out = []
    for para in text.split("\n"):
        out.extend(textwrap.wrap(para, 78, break_long_words=False, break_on_hyphens=False) or [""])
    return "\n".join(out)

class P:
    def __init__(s, key, name, emails, seed):
        s.key, s.name, s.emails = key, name, emails
        s.r = random.Random(seed)
        s.dir = OUT / key / "exports"; s.dir.mkdir(parents=True, exist_ok=True)
        s.truth, s.never = [], []
        s.t = datetime(2023, 2, 1, 9, 0, tzinfo=timezone.utc)
    def tick(s):
        s.t += timedelta(hours=s.r.randint(5, 90), minutes=s.r.randint(0, 59)); return s.t
    def own(s, source, register, text):
        s.truth.append({"source": source, "register": register, "text": text})
    def other(s, text):
        s.never.append(text)

# ------------------------------------------------------------------ text pools
PEOPLE = [("Anna Lee","anna.lee@northwind.io"),("Tom Baker","tom@bakerlabs.com"),("Priya Nair","priya.nair@helios.dev"),
          ("Jonas Weber","j.weber@kontor-digital.de"),("Sofia Marin","sofia@marin.studio"),("Chen Wei","chen.wei@lattice.co"),
          ("Olga Petrova","olga.petrova@vostok.ru"),("Marc Dubois","marc@dubois-conseil.fr"),("Igor Belov","belov@sputnik-tech.ru"),
          ("Katrin Vogel","k.vogel@stadtwerke-nord.de"),("Sam Ortiz","sam.ortiz@gmail.com"),("Nina Roth","nina.roth@outlook.com")]
THEIRS_EN = ["Could you take a look at the {thing} before {day}? We are blocked on it.","Thanks for the update. Do you have an estimate for the {thing}?",
    "Are you free for a quick call on {day} about the {thing}?","I went through the {thing} and left a few comments, mostly small.",
    "We need to decide on the {thing} this week, what is your view?","Attached is the latest {thing}. Let me know if anything looks off.",
    "Following up on my last message about the {thing}.","Quick question: who owns the {thing} on your side?"]
THEIRS_RU = ["Сможешь посмотреть {thing_ru} до {day_ru}? Мы без этого стоим.","Спасибо за апдейт. Есть оценка по срокам на {thing_ru}?",
    "Есть время созвониться в {day_ru} по поводу {thing_ru}?","Посмотрел {thing_ru}, оставил пару комментариев, в основном мелочи.",
    "Надо решить по {thing_ru} на этой неделе, что думаешь?","Напоминаю про {thing_ru}, ждём ответа."]
THEIRS_DE = ["Könnten Sie sich bis {day_de} {thing_de} ansehen? Wir warten darauf.","Vielen Dank für das Update. Haben Sie eine Einschätzung zu {thing_de}?",
    "Hätten Sie am {day_de} Zeit für ein kurzes Gespräch über {thing_de}?","Anbei die aktuelle Fassung. Geben Sie mir bitte Bescheid, ob {thing_de} so passt.",
    "Wir müssen diese Woche über {thing_de} entscheiden, wie sehen Sie das?"]
SL = dict(thing=["migration plan","billing export","rate limiter","onboarding flow","Q3 report","staging cluster","pricing page","audit log","search index","contract draft","release checklist","webhook retries","data room","API keys rotation","landing copy","invoice batch"],
    day=["Monday","Tuesday","Wednesday","Thursday","Friday","tomorrow","next week","the 14th","end of month"],
    thing_ru=["план миграции","выгрузку биллинга","договор","отчёт за квартал","стейджинг","лендинг","оффер","смету","презентацию для инвесторов","интеграцию с банком","условия по пилоту","бэклог"],
    day_ru=["понедельник","вторник","среду","четверг","пятницу","завтра","конца недели"],
    thing_de=["den Redaktionsplan","das Angebot","die Kampagne","den Newsletter","das Briefing","die Präsentation","den Vertrag","die Auswertung","das Budget","den Workshop"],
    day_de=["Montag","Dienstag","Mittwoch","Donnerstag","Freitag","morgen","Ende der Woche"],
    n=["2","3","4","5","10","12","20","30"], pct=["5","8","12","15","40"], name=["anna","tom","priya","sam","chen","sofia"])
def fill(r, t):
    for k, v in SL.items():
        while "{"+k+"}" in t:
            t = t.replace("{"+k+"}", r.choice(v), 1)
    return t

# Maya: lowercase, no greeting mostly, "cheers", dashes, short.
MAYA = dict(open=["","","","hey {Name},","{Name} -"], close=["","","cheers","cheers, m","thx","m"],
  body=["looked at the {thing}, it's fine apart from the retry bit. will push a fix {day}.","yep works for me. {day} after 2 is best.",
    "can't do {day}, sorry. {day} morning instead?","the {thing} is about {pct}% done. rest lands {day}, assuming CI behaves.",
    "not sure i follow - is the {thing} meant to replace the old one or sit next to it?","short answer: no. long answer: we tried that with the {thing} and it fell over at {n}k rows.",
    "ok shipped. shout if the {thing} looks weird on your side.","i'd rather not touch the {thing} until the freeze is over tbh.",
    "good catch, that's my bug. fixing now.","who owns the {thing} these days? i keep getting pinged about it.",
    "fwiw i think we're overthinking the {thing}. ship the dumb version, measure, then decide.","that estimate is off by about {n}x, the {thing} alone is a week.",
    "can you send me the logs from {day}? can't reproduce the {thing} issue locally.","ah ok, makes sense now. ignore my last message.",
    "+1 to what {name} said. the {thing} needs an owner before we add more to it.","running late, start without me. i'll catch up on the {thing} notes after.",
    "merged. the {thing} change goes out with the {day} deploy.","honestly no strong opinion on the {thing}, pick one and i'll review.",
    "two things: the {thing} test is flaky again, and i need {n} more days on the other one.","nope, still broken. same error as {day}, different line."])
# Dmitry: RU casual with =) and plz, EN terse business; "Привет", "Добрый день"; signs "Д." / "Best, Dmitry"
DMI_RU = dict(open=["Привет!","Привет, {Name_ru}!","Добрый день!","","{Name_ru}, привет."], close=["","","Д.","Спасибо!","На связи.","Обнимаю =)"],
  body=["Посмотрел {thing_ru}, в целом ок. Пара вопросов по цифрам, наберу в {day_ru}.","Да, давай в {day_ru}. После обеда удобнее.",
    "В {day_ru} не смогу, сорри. Может в {day_ru} с утра?","По {thing_ru} пока тишина, пну их ещё раз завтра.",
    "Скинь плз {thing_ru} в том виде, как есть. Причешем потом.","Не уверен, что нам это надо прямо сейчас. Давай вернёмся после раунда.",
    "Ок, беру на себя {thing_ru}. Дедлайн {day_ru}, если ничего не сломается =)","Коротко: нет. Длинно: мы уже пробовали так с {thing_ru}, вышло дорого и долго.",
    "Супер, спасибо! Перешлю инвесторам как есть.","Слушай, а кто у нас сейчас отвечает за {thing_ru}? Меня уже третий раз спрашивают.",
    "Цифры не бьются с тем, что было в {day_ru}. Перепроверь плз {thing_ru}.","Согласен. Только давай без созвона на час, {n} минут хватит.",
    "Опаздываю минут на {n}, начинайте без меня.","Я бы не трогал {thing_ru} до конца месяца, честно говоря.",
    "Получил, спасибо. Отвечу по существу в {day_ru}.","Не, так не пойдёт. Нужна скидка хотя бы {pct}%, иначе не сходится.",
    "Отлично поработали, правда. Передай команде =)","Давай так: ты готовишь {thing_ru}, я закрываю юристов."])
DMI_EN = dict(open=["Hi {Name},","{Name},","Hi,",""], close=["Best,\nDmitry","Thanks,\nDmitry","D.",""],
  body=["Thanks, got it. I will come back on the {thing} by {day}.","Works for us. Please send the {thing} and we sign this week.",
    "We can do {pct}% on the {thing}, not more. Let me know.","Not ready to commit on the {thing} yet. Need {n} more days with the numbers.",
    "Can we move the call to {day}? Same time.","Short version: yes on the pilot, no on exclusivity.",
    "Please loop in our lawyer on the {thing}, she is in copy.","I looked at the {thing}. Two questions, both about pricing. Call {day}?",
    "Happy to intro you to {name}. Send me two lines I can forward.","The {thing} is delayed on our side, sorry. New date is {day}.",
    "Agreed. Let's keep it to {n} people on the call.","Got the {thing}, thanks. Numbers look right this time."])
# Lena: formal German Sie, "Hallo Frau/Herr", "Viele Grüße\nLena Brandt"; English polite with exclamation.
LENA_DE = dict(open=["Hallo Frau {Last},","Hallo Herr {Last},","Liebe {First},","Guten Tag Frau {Last},","Hallo {First},"],
  close=["Viele Grüße\nLena Brandt","Herzliche Grüße\nLena","Beste Grüße\nLena Brandt","Viele Grüße\nLena"],
  body=["vielen Dank für Ihre Nachricht. Ich habe mir {thing_de} angesehen und melde mich bis {day_de} mit Anmerkungen.",
    "das passt gut, {day_de} um 10 Uhr ist bei mir frei. Ich schicke gleich eine Einladung.",
    "leider schaffe ich es am {day_de} nicht. Wäre {day_de} am Vormittag auch möglich?",
    "anbei finden Sie {thing_de} in der überarbeiteten Fassung. Die Änderungen habe ich gelb markiert.",
    "kurze Rückfrage: Sollen wir {thing_de} noch vor dem Launch abstimmen oder reicht es danach?",
    "ich würde vorschlagen, dass wir {thing_de} erst einmal klein testen und dann entscheiden.",
    "danke für die schnelle Rückmeldung! Ich passe {thing_de} entsprechend an und sende es Ihnen {day_de}.",
    "ehrlich gesagt bin ich mir bei {thing_de} noch nicht sicher. Können wir dazu kurz telefonieren?",
    "die Zahlen für {thing_de} liegen jetzt vor: rund {pct} Prozent über dem Vormonat. Details gern im Termin.",
    "ich habe {thing_de} an die Agentur weitergeleitet und rechne bis {day_de} mit einer Antwort.",
    "das Budget reicht dafür aus meiner Sicht nicht. Ich habe zwei Alternativen skizziert, siehe unten.",
    "wunderbar, dann machen wir es so. Ich kümmere mich um {thing_de}.",
    "entschuldigen Sie die späte Antwort, die Woche war voll. {thing_de} bekommen Sie bis {day_de}.",
    "nur zur Sicherheit: Der Termin am {day_de} bleibt bestehen, richtig?"])
LENA_EN = dict(open=["Hi {First},","Hello {First},","Dear {First},"], close=["Best regards,\nLena","Kind regards,\nLena Brandt","Many thanks!\nLena"],
  body=["thank you for getting back to me so quickly! I will revise the {thing} and send it over by {day}.",
    "that works well for me. Shall we say {day} at 10?","unfortunately I cannot make {day}. Would {day} morning work instead?",
    "please find the updated {thing} attached. I marked my changes in yellow.","just to double-check: do you need the {thing} before the launch or after?",
    "I would suggest we test the {thing} on a small scale first and decide afterwards.","to be honest I am not sure about the {thing} yet. Could we have a short call?",
    "the numbers for the {thing} are in: about {pct} percent above last month.","sorry for the late reply, it has been a busy week. You will have the {thing} by {day}.",
    "wonderful, let's do it that way. I will take care of the {thing}."])

def compose(r, pool, person, n_body=None):
    first, last = person[0].split()[0], person[0].split()[-1]
    ru = {"Anna":"Аня","Tom":"Том","Priya":"Прия","Jonas":"Йонас","Sofia":"Соня","Chen":"Чен","Olga":"Оля","Marc":"Марк","Igor":"Игорь","Katrin":"Катрин","Sam":"Сэм","Nina":"Нина"}[first]
    o = r.choice(pool["open"]).replace("{Name}", first if pool is not MAYA else first.lower()).replace("{Name_ru}", ru).replace("{First}", first).replace("{Last}", last)
    k = n_body or r.choice([1,1,2,2,3])
    bodies = [fill(r, b) for b in r.sample(pool["body"], k)]
    if pool in (DMI_EN,) : bodies = [b for b in bodies]
    c = r.choice(pool["close"])
    if pool in (LENA_DE, LENA_EN, DMI_EN, DMI_RU):
        body = ("\n\n".join(bodies) if r.random() < .5 else " ".join(b if i == 0 or pool in (LENA_DE, LENA_EN) and False else b for i, b in enumerate(bodies)))
        if pool in (LENA_DE, LENA_EN):   # sentence after greeting starts lowercase in German style only for first
            pass
        elif True:
            pass
        parts = [x for x in (o, body, c) if x]
        return "\n\n".join(parts)
    body = "\n\n".join(bodies) if r.random() < .4 else " ".join(bodies)
    parts = [x for x in (o, body, c) if x]
    return ("\n".join(parts[:2]) + ("\n\n" + parts[2] if len(parts) > 2 else "")) if o else "\n\n".join(parts)

# ------------------------------------------------------------------ mbox
def qp(s): return quopri.encodestring(s.encode("utf-8")).decode("ascii")
def b64(s): return "\n".join(textwrap.wrap(base64.b64encode(s.encode("utf-8")).decode(), 76))
def hdr(s):
    try: s.encode("ascii"); return s
    except UnicodeEncodeError: return Header(s, "utf-8").encode()
def addr(name, a): return formataddr((hdr(name) if not name.isascii() else name, a))
def esc_from(body): return "\n".join((">" + l) if l.startswith("From ") or (l.startswith(">") and l.lstrip(">").startswith("From ")) else l for l in body.split("\n"))
def html_par(text): return "".join(f"<div>{l}</div>" if l else "<div><br></div>" for l in text.split("\n"))
def esc(t): return t.replace("&","&amp;").replace("<","&lt;").replace(">","&gt;")

QH = {"en": lambda d, n, a: f"On {d.strftime('%a, %b')} {d.day}, {d.year} at {d.strftime('%I:%M %p').lstrip('0')} {n} <{a}> wrote:",
      "ru": lambda d, n, a: f"{['пн','вт','ср','чт','пт','сб','вс'][d.weekday()]}, {d.day} {['янв.','февр.','мар.','апр.','мая','июн.','июл.','авг.','сент.','окт.','нояб.','дек.'][d.month-1]} {d.year} г. в {d.strftime('%H:%M')}, {n} <{a}>:",
      "de": lambda d, n, a: f"Am {['Mo.','Di.','Mi.','Do.','Fr.','Sa.','So.'][d.weekday()]}, {d.day}. {['Jan.','Feb.','März','Apr.','Mai','Juni','Juli','Aug.','Sept.','Okt.','Nov.','Dez.'][d.month-1]} {d.year} um {d.strftime('%H:%M')} Uhr schrieb {n} <{a}>:"}
SIGS = {"maya": "Maya Okafor\nStaff Engineer, Tessera\n+44 20 7946 0958", "dmitry": "Dmitry Sokolov\nCEO, Parus Labs\nt.me/dsokolov | +7 916 555-01-42",
        "lena": "Lena Brandt\nBrandt Kommunikation\nTel. +49 30 5550 1234\nwww.brandt-kommunikation.example"}

def mbox(p, pools, n, ui, sent_label, whole=False, apple=0.15, outlook=0.0):
    r, msgs = p.r, []
    def emit(frm, to, subj, d, labels, ctype, body, extra=""):
        mid = f"<CA{r.getrandbits(80):x}@mail.gmail.com>"
        h = [f"From {r.getrandbits(60)}@xxx {d.strftime('%a %b %d %H:%M:%S +0000 %Y')}", f"X-GM-THRID: {r.getrandbits(60)}",
             f"X-Gmail-Labels: {hdr(labels)}", "MIME-Version: 1.0", f"Date: {format_datetime(d)}", f"Message-ID: {mid}",
             f"Subject: {hdr(subj)}", f"From: {frm}", f"To: {to}"] + ([extra] if extra else []) + [ctype, "", esc_from(body), ""]
        msgs.append("\n".join(h))
    def multipart(plain, html, enc="quoted-printable"):
        b = f"000000000000{r.getrandbits(40):x}"
        e = (lambda s: qp(s)) if enc == "quoted-printable" else b64
        return (f'Content-Type: multipart/alternative; boundary="{b}"',
                f'--{b}\nContent-Type: text/plain; charset="UTF-8"\nContent-Transfer-Encoding: {enc}\n\n{e(plain)}\n\n--{b}\nContent-Type: text/html; charset="UTF-8"\nContent-Transfer-Encoding: {enc}\n\n{e(html)}\n\n--{b}--')
    me = addr(p.name, p.emails[0])
    for i in range(n):
        lang = r.choice(list(pools)); pool = pools[lang]
        person = r.choice(PEOPLE); d = p.tick()
        text = compose(r, pool, person)
        theirs = fill(r, r.choice({"en": THEIRS_EN, "ru": THEIRS_RU, "de": THEIRS_DE}[lang]))
        theirs_full = f"Hi {p.name.split()[0]},\n\n{theirs}\n\nRegards,\n{person[0]}"
        subj = fill(r, {"en":"{thing}","ru":"{thing_ru}","de":"{thing_de}"}[lang]).capitalize()
        kind = r.random(); to = addr(*person)
        labels = sent_label + r.choice(["", ",Important", ",Opened"]) if not whole else sent_label + "," + ("Важные,Открытые" if ui=="ru" else "Opened")
        dq = d - timedelta(hours=r.randint(1, 40))
        sig = r.random() < 0.3
        if kind < 0.07:      # things that are not the author's writing
            what = r.choice(["cal", "auto", "fwd", "self"])
            if what == "cal":
                emit(me, to, "Accepted: Sync @ Tue Mar 4, 2025 10am - 10:30am (CET)", d, labels, 'Content-Type: text/plain; charset="UTF-8"', f"{p.name} has accepted this invitation.\n\nInvitation from Google Calendar: https://calendar.google.com/calendar/\nYou are receiving this email because you are an attendee.")
            elif what == "auto":
                t = "I am out of office until Monday and will reply when I am back."
                emit(me, to, "Automatic reply: " + subj, d, labels, 'Content-Type: text/plain; charset="UTF-8"', t)
            elif what == "fwd":
                note = {"en":"fyi, see below","ru":"Посмотри плз, ниже переписка","de":"zur Info, siehe unten"}[lang]
                p.own("gmail", "email", note); p.other(theirs)
                body = f"{note}\n\n---------- Forwarded message ---------\nFrom: {person[0]} <{person[1]}>\nDate: {format_datetime(dq)}\nSubject: {subj}\nTo: {p.name} <{p.emails[0]}>\n\n\n{theirs_full}"
                ct, bb = multipart(wrap78(body), f'<div dir="ltr">{esc(note)}<br><br><div class="gmail_quote gmail_quote_container"><div dir="ltr" class="gmail_attr">---------- Forwarded message ---------<br>From: <strong class="gmail_sendername" dir="auto">{person[0]}</strong> <span dir="auto">&lt;<a href="mailto:{person[1]}">{person[1]}</a>&gt;</span><br>Date: {format_datetime(dq)}<br>Subject: {esc(subj)}<br>To: {p.name} &lt;{p.emails[0]}&gt;<br></div><br><br>{html_par(esc(theirs_full))}</div></div>')
                emit(me, to, "Fwd: " + subj, d, labels, ct, bb)
            else:
                emit(me, me, "note to self", d, labels, 'Content-Type: text/plain; charset="UTF-8"', "buy milk, renew passport")
            continue
        p.own("gmail", "email", text); p.other(theirs)
        own_plain = text + (f"\n\n-- \n{SIGS[p.key]}" if sig else "")
        own_html = html_par(esc(text)) + (f'<div><br></div><span class="gmail_signature_prefix">-- </span><br><div dir="ltr" class="gmail_signature">{html_par(esc(SIGS[p.key]))}</div>' if sig else "")
        if sig: p.other(SIGS[p.key].split("\n")[1])
        if kind < 0.07 + apple:      # phone: plain only, format=flowed, Apple quote header
            m = {"en": "Sent from my iPhone", "ru": "Отправлено с iPhone", "de": "Von meinem iPhone gesendet"}[lang]
            ah = {"en": f"On {dq.day} {dq.strftime('%b %Y')}, at {dq.strftime('%H:%M')}, {person[0]} <{person[1]}> wrote:",
                  "ru": f"{dq.day} {['янв.','февр.','марта','апр.','мая','июня','июля','авг.','сент.','окт.','нояб.','дек.'][dq.month-1]} {dq.year} г., в {dq.strftime('%H:%M')}, {person[0]} <{person[1]}> написал(а):",
                  "de": f"Am {dq.strftime('%d.%m.%Y')} um {dq.strftime('%H:%M')} schrieb {person[0]} <{person[1]}>:"}[lang]
            flowed = "\n".join(" \n".join(textwrap.wrap(par, 72)) if par else "" for par in text.split("\n"))
            body = f"{flowed}\n\n{m}\n\n> {ah}\n> \n" + "\n".join("> " + l for l in ("\ufeff" + theirs_full).split("\n"))
            enc = "base64" if lang != "en" else "quoted-printable"
            emit(me, to, "Re: " + subj, d, labels, f'Content-Type: text/plain; charset=utf-8; format=flowed\nContent-Transfer-Encoding: {enc}', b64(body) if enc == "base64" else qp(body), "X-Mailer: iPhone Mail (22D82)")
        elif kind < 0.07 + apple + outlook:   # Outlook-style: html, no blockquote, header block
            L = {"en": ("From","Sent","To","Subject"), "ru": ("От","Отправлено","Кому","Тема"), "de": ("Von","Gesendet","An","Betreff")}[lang]
            hb = f'<div style="border:none;border-top:solid #E1E1E1 1.0pt;padding:3.0pt 0cm 0cm 0cm"><p class="MsoNormal"><b>{L[0]}:</b> {person[0]} &lt;{person[1]}&gt;<br><b>{L[1]}:</b> {dq.strftime("%A, %B %d, %Y %I:%M %p")}<br><b>{L[2]}:</b> {p.name} &lt;{p.emails[0]}&gt;<br><b>{L[3]}:</b> {esc(subj)}</p></div>'
            html = f'<html><head><style>p.MsoNormal{{margin:0cm}}</style></head><body lang="EN-US"><div class="WordSection1">' + "".join(f'<p class="MsoNormal">{esc(l) or "&nbsp;"}</p>' for l in text.split("\n")) + '<p class="MsoNormal">&nbsp;</p>' + hb + "".join(f'<p class="MsoNormal">{esc(l) or "&nbsp;"}</p>' for l in theirs_full.split("\n")) + "</div></body></html>"
            plain = f"{text}\n\n{L[0]}: {person[0]} <{person[1]}>\n{L[1]}: {dq.strftime('%A, %B %d, %Y %I:%M %p')}\n{L[2]}: {p.name} <{p.emails[0]}>\n{L[3]}: {subj}\n\n{theirs_full}"
            if r.random() < .5:
                emit(me, to, "RE: " + subj, d, labels, 'Content-Type: text/html; charset="utf-8"\nContent-Transfer-Encoding: quoted-printable', qp(html))
            else:
                ct, bb = multipart(plain, html); emit(me, to, "RE: " + subj, d, labels, ct, bb)
        elif kind < 0.55 + apple:     # gmail reply with quote
            qh = QH[ui](dq, person[0], person[1])
            quote_plain = "\n".join(("> " + l).rstrip() for l in wrap78(theirs_full).split("\n"))
            plain = wrap78(own_plain) + "\n\n" + wrap78(qh) + "\n\n" + quote_plain
            html = f'<div dir="ltr">{own_html}</div><br><div class="gmail_quote gmail_quote_container"><div dir="ltr" class="gmail_attr">{esc(qh).replace(person[1], f"""<a href="mailto:{person[1]}">{person[1]}</a>""")}<br></div><blockquote class="gmail_quote" style="margin:0px 0px 0px 0.8ex;border-left:1px solid rgb(204,204,204);padding-left:1ex">{html_par(esc(theirs_full))}</blockquote></div>'
            ct, bb = multipart(plain, html, "base64" if lang == "ru" and r.random() < .5 else "quoted-printable")
            emit(me, to, "Re: " + subj, d, labels, ct, bb)
        else:                 # new message; sometimes html-only with nested divs
            if r.random() < 0.15:
                lines = text.split("\n")
                html = f'<div dir="ltr">{esc(lines[0])}' + "".join(f"<div>{esc(l)}</div>" if l else "<div><br></div>" for l in lines[1:]) + "</div>"
                emit(me, to, subj, d, labels, 'Content-Type: text/html; charset="UTF-8"\nContent-Transfer-Encoding: quoted-printable', qp(html))
            else:
                ct, bb = multipart(wrap78(own_plain), f'<div dir="ltr">{own_html}</div>')
                emit(me, to, subj, d, labels, ct, bb)
        if whole and r.random() < 0.8:     # the incoming message is in a whole-mailbox export too
            inbox = {"ru": "Входящие,Важные,Открытые", "en": "Inbox,Important,Opened", "de": "Posteingang,Geöffnet"}[ui]
            ct, bb = multipart(wrap78(theirs_full), f'<div dir="ltr">{html_par(esc(theirs_full))}</div>')
            emit(to, me, subj, dq, inbox, ct, bb)
    if whole:
        for i in range(12):
            emit("LinkedIn <notifications-noreply@linkedin.com>", me, "You appeared in 9 searches this week", p.tick(), "Inbox,Category Social,Unread", 'Content-Type: text/plain; charset="UTF-8"', "See who is looking at your profile.")
        emit(me, addr(*PEOPLE[0]), "draft idea", p.tick(), {"ru":"Черновики","en":"Drafts","de":"Entwürfe"}[ui], 'Content-Type: text/plain; charset="UTF-8"', "half written thought that was never sent")
        p.other("half written thought that was never sent")
    path = p.dir / ("All mail Including Spam and Trash.mbox" if whole else "Sent.mbox")
    path.write_text("\n".join(msgs), encoding="utf-8"); return path

# ------------------------------------------------------------------ chats
PROMPTS = ["why does my {thing} test hang on CI but not locally", "rewrite this to be shorter and keep the numbers", "what's the difference between a mutex and a semaphore, briefly",
    "ok but what if the {thing} has {n} million rows", "no, simpler. assume i know nothing about it", "give me three names for a tool that does {thing}",
    "is it normal that the {thing} takes {n} minutes to build?", "explain it again but with an example", "thanks that worked", "hm that's wrong, the second step fails with a timeout",
    "how do i tell {name} politely that the {thing} is late", "summarise the tradeoffs in a table", "what would you check first", "can you make it less formal",
    "compare postgres and sqlite for the {thing}", "that's too long", "continue", "i don't get the part about retries", "ok and how would i test that",
    "which one would you pick and why, one paragraph"]
PROMPTS_RU = ["как вежливо отказать инвестору, не закрывая дверь", "сократи в два раза и оставь цифры", "почему {thing_ru} может стоить так дорого",
    "нет, проще. как для бабушки", "дай три варианта названия", "а если клиентов будет в {n} раз больше?", "спасибо, сработало", "это неправда, во втором пункте ошибка",
    "переведи на английский, деловой тон", "что бы ты проверил в первую очередь", "сделай менее формально", "объясни ещё раз на примере", "слишком длинно",
    "как посчитать юнит-экономику для подписки", "сравни два оффера, таблицей", "ок, а как это проверить"]
ASSIST = "Certainly! Here is a comprehensive overview. It's important to note that there are several key factors to consider when navigating this landscape."
def uuid(r): return "%08x-%04x-%04x-%04x-%012x" % (r.getrandbits(32), r.getrandbits(16), r.getrandbits(16), r.getrandbits(16), r.getrandbits(48))
def claude_export(p, n, pool):
    r, convs = p.r, []
    p.other(ASSIST[:60])
    for c in range(n // 4):
        msgs = []
        for k in range(4):
            d = p.tick(); text = fill(r, r.choice(pool)); iso = d.strftime("%Y-%m-%dT%H:%M:%S.%f") + "Z"
            if r.random() < 0.08:
                text = "fix this\n```python\ndef f(x):\n    return x+1\n```"
            else:
                p.own("claude", "chat", text)
            msgs.append({"uuid": uuid(r), "text": text, "content": [{"start_timestamp": iso, "stop_timestamp": iso, "flags": None, "type": "text", "text": text, "citations": []}], "sender": "human", "created_at": iso, "updated_at": iso, "attachments": [], "files": []})
            msgs.append({"uuid": uuid(r), "text": ASSIST, "content": [{"type": "thinking", "thinking": "user wants x", "summaries": []}, {"type": "text", "text": ASSIST, "citations": []}, {"type": "tool_use", "name": "artifacts", "input": {"content": "hello"}}], "sender": "assistant", "created_at": iso, "updated_at": iso, "attachments": [], "files": []})
        convs.append({"uuid": uuid(r), "name": "Chat %d" % c, "summary": "", "created_at": msgs[0]["created_at"], "updated_at": msgs[-1]["created_at"], "account": {"uuid": uuid(r)}, "chat_messages": msgs})
    convs.append({"uuid": uuid(r), "name": "", "summary": "", "created_at": "2024-01-01T00:00:00.000000Z", "updated_at": "2024-01-01T00:00:00.000000Z", "account": {"uuid": uuid(r)}, "chat_messages": [{"uuid": uuid(r), "text": "", "content": [], "sender": "human", "created_at": "2024-01-01T00:00:00.000000Z", "updated_at": "2024-01-01T00:00:00.000000Z", "attachments": [{"file_name": "paste.txt", "file_size": 20, "file_type": "txt", "extracted_content": "pasted attachment body that the user did not type"}], "files": []}]})
    p.other("pasted attachment body")
    (p.dir / "claude").mkdir(exist_ok=True)
    (p.dir / "claude" / "conversations.json").write_text(json.dumps(convs, ensure_ascii=False), encoding="utf-8")
    (p.dir / "claude" / "users.json").write_text(json.dumps([{"uuid": uuid(r), "full_name": p.name, "email_address": p.emails[0]}]), encoding="utf-8")
    (p.dir / "claude" / "projects.json").write_text("[]", encoding="utf-8")

def chatgpt_export(p, n, pool):
    r, convs = p.r, []
    for c in range(n // 3):
        mapping, parent = {}, None
        def node(msg):
            nonlocal parent
            nid = uuid(r); mapping[nid] = {"id": nid, "message": msg, "parent": parent, "children": []}
            if parent: mapping[parent]["children"].append(nid)
            parent = nid
            if msg: msg["id"] = nid
        node(None)
        node({"author": {"role": "system", "name": None, "metadata": {}}, "create_time": None, "content": {"content_type": "text", "parts": [""]}, "status": "finished_successfully", "metadata": {"is_visually_hidden_from_conversation": True}})
        node({"author": {"role": "user", "name": None, "metadata": {}}, "create_time": None, "content": {"content_type": "user_editable_context", "user_profile": "The user provided the following information about themselves: founder", "user_instructions": "be brief"}, "status": "finished_successfully", "metadata": {"is_visually_hidden_from_conversation": True}})
        for k in range(3):
            d = p.tick(); text = fill(r, r.choice(pool))
            if r.random() < 0.1:
                content = {"content_type": "multimodal_text", "parts": [{"content_type": "image_asset_pointer", "asset_pointer": "file-service://file-abc", "size_bytes": 1000, "width": 10, "height": 10}, text]}
            else:
                content = {"content_type": "text", "parts": [text]}
            p.own("chatgpt", "chat", text)
            node({"author": {"role": "user", "name": None, "metadata": {}}, "create_time": d.timestamp(), "update_time": None, "content": content, "status": "finished_successfully", "end_turn": None, "weight": 1.0, "metadata": {}, "recipient": "all"})
            node({"author": {"role": "assistant", "name": None, "metadata": {}}, "create_time": d.timestamp() + 3, "content": {"content_type": "text", "parts": [ASSIST]}, "status": "finished_successfully", "end_turn": True, "weight": 1.0, "metadata": {"model_slug": "gpt-5"}, "recipient": "all"})
        convs.append({"title": "Chat %d" % c, "create_time": 1.7e9, "update_time": 1.7e9, "mapping": mapping, "moderation_results": [], "current_node": parent, "conversation_id": uuid(r), "id": uuid(r), "is_archived": False, "default_model_slug": "gpt-5"})
    (p.dir / "chatgpt").mkdir(exist_ok=True)
    half = len(convs) // 2    # newer exports split conversations over numbered files
    (p.dir / "chatgpt" / "conversations-000.json").write_text(json.dumps(convs[:half], ensure_ascii=False), encoding="utf-8")
    (p.dir / "chatgpt" / "conversations-001.json").write_text(json.dumps(convs[half:], ensure_ascii=False), encoding="utf-8")
    (p.dir / "chatgpt" / "user.json").write_text(json.dumps({"id": "user-x", "email": p.emails[0]}), encoding="utf-8")

# ------------------------------------------------------------------ LinkedIn
def linkedin_export(p, pools, own_name, n_msg, n_com, n_post, as_zip, complete=True):
    r = p.r; files = {}
    buf = io.StringIO(); w = csv.writer(buf, lineterminator="\n")
    w.writerow(["CONVERSATION ID","CONVERSATION TITLE","FROM","SENDER PROFILE URL","TO","RECIPIENT PROFILE URLS","DATE","SUBJECT","CONTENT","FOLDER","ATTACHMENTS","IS MESSAGE DRAFT","IS CONVERSATION DRAFT"])
    for i in range(n_msg):
        lang = r.choice(list(pools)); pool = pools[lang]; person = r.choice(PEOPLE); d = p.tick()
        conv = "2-" + base64.b64encode(("%s-%d" % (person[1], i // 3)).encode()).decode()
        theirs = fill(r, r.choice({"en": THEIRS_EN, "ru": THEIRS_RU, "de": THEIRS_DE}[lang])); p.other(theirs)
        url = "https://www.linkedin.com/in/" + person[0].lower().replace(" ", "-")
        w.writerow([conv, "", person[0], url, own_name, "https://www.linkedin.com/in/me", (d - timedelta(hours=2)).strftime("%Y-%m-%d %H:%M:%S UTC"), "", theirs, "INBOX", "", "No", "No"])
        text = compose(r, pool, person, 1) if r.random() < .7 else compose(r, pool, person)
        p.own("linkedin", "dm", text)
        w.writerow([conv, "", own_name, "https://www.linkedin.com/in/me", person[0], url, d.strftime("%Y-%m-%d %H:%M:%S UTC"), "", text, "INBOX", "", "No", "No"])
    d = p.tick()
    w.writerow(["2-sponsored", "", "LinkedIn Member", "", own_name, "", d.strftime("%Y-%m-%d %H:%M:%S UTC"), "Exclusive invitation", "<p>Hi there,</p><p>I'd love to tell you about our platform.</p>", "INBOX", "", "No", "No"])
    w.writerow(["2-draft", "", own_name, "", "Anna Lee", "", d.strftime("%Y-%m-%d %H:%M:%S UTC"), "", "unfinished draft message never sent", "INBOX", "", "Yes", "No"])
    p.other("unfinished draft message never sent"); p.other("love to tell you about our platform")
    files["messages.csv"] = buf.getvalue()
    if complete:
        COM = {"en": ["Agree with most of this, but the {thing} part only works above a certain size.", "We tried the same with our {thing}. Took {n} months longer than planned, still worth it.",
                      "Congrats {name}! Well deserved.", "Good write-up. One thing I'd add: the \"quick win\" on the {thing} is rarely quick.", "Hard disagree, respectfully. The {thing} is not the bottleneck, people are.",
                      "Saving this, thanks.", "This matches what we saw: about {pct}% drop after the {thing} change, then recovery in a month."],
               "ru": ["Согласен почти со всем, но про {thing_ru} это работает только на большом масштабе.", "Поздравляю! Заслуженно.", "Мы делали так же, вышло на {n} месяца дольше, но оно того стоило.",
                      "Хороший разбор. Добавлю: \"быстрая победа\" с {thing_ru} редко бывает быстрой.", "Сохранил, спасибо."],
               "de": ["Stimme größtenteils zu, aber {thing_de} funktioniert so nur ab einer gewissen Größe.", "Herzlichen Glückwunsch! Sehr verdient.", "Danke fürs Teilen, das deckt sich mit unserer Erfahrung.",
                      "Guter Beitrag. Ergänzung: Der \"Quick Win\" bei {thing_de} ist selten schnell.", "Das sehe ich anders: Nicht {thing_de} ist der Engpass, sondern die Abstimmung."]}
        lines = ["Date,Link,Message"]      # LinkedIn writes this file with backslash-escaped quotes
        for i in range(n_com):
            lang = r.choice(list(pools)); text = fill(r, r.choice(COM[lang])) + (" " + fill(r, r.choice(COM[lang])) if r.random() < .5 else ""); d = p.tick()
            p.own("linkedin", "comment", text)
            lines.append(f'{d.strftime("%Y-%m-%d %H:%M:%S")},https://www.linkedin.com/feed/update/urn%3Ali%3Aactivity%3A{r.getrandbits(62)},"{text.replace(chr(34), chr(92)+chr(34))}"')
        files["Comments.csv"] = "\n".join(lines) + "\n"
        POST = {"en": [["We shipped the {thing} last week.", "It took {n} months, twice the plan. Three things I would do differently:", "1. Start with the boring version.\n2. Put one person in charge.\n3. Measure before arguing.", "Happy to share details if useful."],
                       ["Hiring: one senior engineer for the {thing}.", "Small team, real users, no slides.", "Write to me directly."]],
                "ru": [["Запустили {thing_ru}.", "Ушло {n} месяца, вдвое больше плана. Что бы я сделал иначе:", "1. Начал бы со скучной версии.\n2. Назначил одного ответственного.\n3. Сначала мерил, потом спорил.", "Если интересно, расскажу подробнее."],
                       ["Ищем человека на {thing_ru}.", "Маленькая команда, живые клиенты, без презентаций.", "Пишите в личку."]],
                "de": [["Wir haben {thing_de} letzte Woche abgeschlossen.", "Es hat {n} Monate gedauert, doppelt so lange wie geplant. Drei Dinge würde ich anders machen:", "1. Mit der einfachen Version anfangen.\n2. Eine Person verantwortlich machen.\n3. Erst messen, dann diskutieren.", "Bei Interesse teile ich gern Details."],
                       ["Ich suche Unterstützung für {thing_de}.", "Kleines Team, echte Kunden, keine Folien.", "Schreiben Sie mir gern direkt."]]}
        lines = ["Date,ShareLink,ShareCommentary,SharedUrl,MediaUrl,Visibility"]   # paragraphs are separated by "\n" between doubled quotes
        for i in range(n_post):
            lang = r.choice(list(pools)); paras = [fill(r, x) for x in r.choice(POST[lang])]; d = p.tick()
            text = "\n\n".join(paras); p.own("linkedin", "post", text)
            cell = '""\n""\n""'.join(x.replace("\n", '""\n""').replace('"', '""') if False else x.replace('"', '""').replace("\n", '""\n""') for x in paras)
            lines.append(f'{d.strftime("%Y-%m-%d %H:%M:%S")},https://www.linkedin.com/feed/update/urn%3Ali%3Ashare%3A{r.getrandbits(62)},"{cell}",,,MEMBER_NETWORK')
        files["Shares.csv"] = "\n".join(lines) + "\n"
        files["Connections.csv"] = "Notes:\n\"When exporting your connection data, you may notice that some of the email addresses are missing.\"\n\nFirst Name,Last Name,URL,Email Address,Company,Position,Connected On\nAnna,Lee,https://www.linkedin.com/in/anna-lee,,Northwind,CTO,04 Mar 2024\n"
        files["Profile.csv"] = f"First Name,Last Name,Maiden Name,Address,Birth Date,Headline,Summary,Industry,Zip Code,Geo Location,Twitter Handles,Websites,Instant Messengers\n{own_name.split()[0]},{own_name.split()[-1]},,,,Founder,\"Summary text written long ago that is a profile, not a message.\",,,,,,\n"
        files["Invitations.csv"] = f"From,To,Sent At,Message,Direction,inviterProfileUrl,inviteeProfileUrl\nTom Baker,{own_name},\"3/4/24, 10:12 AM\",\"Hi, I'd like to join your network.\",INCOMING,,\n"
        p.other("like to join your network")
    if as_zip:
        path = p.dir / ("Complete_LinkedInDataExport_03-04-2025.zip" if complete else "Basic_LinkedInDataExport_03-04-2025.zip")
        with zipfile.ZipFile(path, "w") as z:
            for k, v in files.items(): z.writestr(k, v)
    else:
        path = p.dir / "linkedin"; path.mkdir(exist_ok=True)
        for k, v in files.items(): (path / k).write_text(v, encoding="utf-8")
    return path

# ------------------------------------------------------------------ Telegram
TG_RU = ["ок", "да, давай", "щас гляну", "не, не успею сегодня", "скинь плз ссылку", "ахах, ну да", "буду через {n} минут", "а кто-нибудь смотрел {thing_ru}?", "я за", "давай завтра, сегодня завал",
    "понял, спасибо", "слушай, а что с {thing_ru}? всё ещё ждём?", "норм, берём", "перезвоню через час", "ну такое =)", "это точно не к нам", "ща", "договорились, в {day_ru} в 11",
    "можешь плз глянуть {thing_ru} до вечера", "не понял вопрос, набери", "я бы подождал до {day_ru}", "гениально =)", "жесть. ладно, разберёмся", "цифры в табличке, вкладка два", "+", "спс"]
TG_DE = ["passt, bis gleich", "ich schau es mir heute Abend an", "kannst du mir den Link schicken?", "haha ja genau", "bin in {n} Minuten da", "lieber {day_de}, heute ist voll", "alles klar, danke dir!",
    "hast du {thing_de} schon gesehen?", "ruf dich später an", "super, machen wir so", "oh nein. ok, das kriegen wir hin", "bin dabei", "steht in der Tabelle, zweiter Reiter", "schaffe ich leider nicht",
    "perfekt :)", "kurze Frage: wer kümmert sich um {thing_de}?", "ok", "danke!!", "ja klar", "muss ich nachschauen, Moment", "schick ich dir gleich", "wollen wir {day_de} zusammen essen?"]
def telegram_export(p, pool, n, display, full, lang):
    r = p.r; uid = 100000000 + r.randint(1, 899999999)
    theirs_pool = {"ru": THEIRS_RU, "de": THEIRS_DE}[lang]
    def chat(name, kind, cid, count, others):
        msgs, mid = [], 1000
        msgs.append({"id": mid, "type": "service", "date": p.tick().strftime("%Y-%m-%dT%H:%M:%S"), "date_unixtime": "1", "actor": others[0][0], "actor_id": "user%d" % others[0][1], "action": "create_group" if "group" in kind else "joined_telegram", "text": "", "text_entities": []})
        for i in range(count):
            mid += 1; d = p.tick(); base = {"id": mid, "type": "message", "date": d.strftime("%Y-%m-%dT%H:%M:%S"), "date_unixtime": str(int(d.timestamp()))}
            who = r.random()
            if who < 0.45:
                o = r.choice(others); t = fill(r, r.choice(theirs_pool)); p.other(t)
                msgs.append({**base, "from": o[0], "from_id": "user%d" % o[1], "text": t, "text_entities": [{"type": "plain", "text": t}]})
            else:
                t = fill(r, r.choice(pool)); x = r.random(); m = {**base, "from": display, "from_id": "user%d" % uid}
                if x < 0.06:
                    ft = "Forwarded text from a channel that the user did not write at all"; p.other(ft)
                    m.update({"forwarded_from": "Some Channel", "text": ft, "text_entities": [{"type": "plain", "text": ft}]})
                elif x < 0.10:
                    m.update({"media_type": "sticker", "sticker_emoji": "👍", "file": "(File not included. Change data exporting settings to download.)", "text": "", "text_entities": []})
                elif x < 0.14:
                    m.update({"via_bot": "@gif", "text": "funny gif caption from a bot", "text_entities": []}); p.other("funny gif caption from a bot")
                elif x < 0.22:      # link entity: text is a list
                    full_t = t + " https://example.com/doc/%d" % mid
                    m.update({"text": [t + " ", {"type": "link", "text": "https://example.com/doc/%d" % mid}], "text_entities": [{"type": "plain", "text": t + " "}, {"type": "link", "text": "https://example.com/doc/%d" % mid}]})
                    p.own("telegram", "dm", full_t)
                else:
                    if r.random() < 0.15 and len(msgs) > 2: m["reply_to_message_id"] = msgs[-2]["id"]
                    if r.random() < 0.1: m["edited"] = m["date"]; m["edited_unixtime"] = m["date_unixtime"]
                    m.update({"text": t, "text_entities": [{"type": "plain", "text": t}]}); p.own("telegram", "dm", t)
                msgs.append(m)
        return {"name": name, "type": kind, "id": cid, "messages": msgs}
    o = [(n_, 200000000 + i) for i, (n_, _) in enumerate(PEOPLE)]
    (p.dir / "telegram").mkdir(exist_ok=True)
    if full:
        chats = [chat(o[i][0], "personal_chat", o[i][1], n // 5, [o[i]]) for i in range(3)]
        chats.append(chat("Команда", "private_supergroup", 1500000001, n // 3, o[3:7]))
        chats.append({"name": "Saved Messages", "type": "saved_messages", "id": uid, "messages": [{"id": 1, "type": "message", "date": "2024-01-01T10:00:00", "date_unixtime": "1", "from": display, "from_id": "user%d" % uid, "text": "wifi password 12345 note to self", "text_entities": []}]})
        chats.append({"name": "BotFather", "type": "bot_chat", "id": 93372553, "messages": [{"id": 1, "type": "message", "date": "2024-01-01T10:00:00", "date_unixtime": "1", "from": display, "from_id": "user%d" % uid, "text": "/newbot", "text_entities": [{"type": "bot_command", "text": "/newbot"}]}]})
        chats.append({"name": "Новости", "type": "public_channel", "id": 1400000001, "messages": [{"id": 1, "type": "message", "date": "2024-01-01T10:00:00", "date_unixtime": "1", "from": "Новости", "from_id": "channel1400000001", "text": "Channel post", "text_entities": []}]})
        p.other("wifi password 12345"); p.other("/newbot")
        data = {"about": "Here is the data you requested.", "personal_information": {"user_id": uid, "first_name": display.split()[0], "last_name": display.split()[-1], "phone_number": "+7 916 555 01 42", "username": "@dsokolov", "bio": ""},
                "profile_pictures": [], "contacts": {"about": "", "list": []}, "frequent_contacts": {"about": "", "list": []}, "chats": {"about": "This page lists all chats from this export.", "list": chats}, "left_chats": {"about": "", "list": []}}
        (p.dir / "telegram" / "result.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    else:
        for i in range(2):
            c = chat(o[i][0], "personal_chat", o[i][1], n // 2, [o[i]])
            (p.dir / "telegram" / o[i][0].split()[0].lower()).mkdir(exist_ok=True)
            (p.dir / "telegram" / o[i][0].split()[0].lower() / "result.json").write_text(json.dumps(c, ensure_ascii=False, indent=1), encoding="utf-8")

# ------------------------------------------------------------------ X
XP = ["the {thing} is the new microservices: everyone has one, nobody knows why", "{n} years in and i still google how to undo a git commit", "hot take: most {thing} problems are naming problems",
    "deploy friday. what could go wrong", "spent the day deleting code. best day this month", "if your {thing} needs a diagram to explain, it needs a rewrite",
    "TIL postgres can do that natively. {n} hours of my life back", "nobody: \nme at 2am: what if the {thing} was a queue", "reading old PRs is archaeology with worse lighting",
    "we cut the {thing} from {n} seconds to under one. the fix was an index. it's always an index", "unpopular opinion: the {thing} was fine", "new laptop, same bugs"]
XR = ["ha, same here", "which version though?", "we hit this too, the {thing} was the culprit", "disagree, but i see why you'd think that", "this is the way", "did you try turning the {thing} off?",
    "congrats!! huge", "source?", "no way that's {n}x faster, show the benchmark", "been saying this for years", "ok that's actually clever", "worked for us until about {n}k users"]
def x_archive(p, n):
    r = p.r; me = "1234567890"; tweets, notes = [], []
    def tw(text, d, **kw):
        t = {"edit_info": {"initial": {"editTweetIds": ["1"], "editableUntil": "2025-01-01T00:00:00.000Z", "editsRemaining": "5", "isEditEligible": True}}, "retweeted": False, "source": "<a href=\"https://mobile.twitter.com\" rel=\"nofollow\">Twitter Web App</a>",
             "entities": {"hashtags": [], "symbols": [], "user_mentions": [], "urls": []}, "display_text_range": ["0", str(len(text))], "favorite_count": "3", "id_str": str(r.getrandbits(60)), "truncated": False, "retweet_count": "0", "id": "0",
             "created_at": d.strftime("%a %b %d %H:%M:%S +0000 %Y"), "favorited": False, "full_text": text, "lang": "en"}
        t["id"] = t["id_str"]; t.update(kw); tweets.append({"tweet": t}); return t
    for i in range(n):
        d = p.tick(); x = r.random()
        if x < 0.35:
            t = fill(r, r.choice(XP)) + ("" if r.random() < .6 else " " + fill(r, r.choice(XR))); p.own("x", "xpost", t)
            full = t.replace("&", "&amp;") + (" https://t.co/AbCd%04d" % i if r.random() < .2 else "")
            tw(full, d)
        elif x < 0.75:
            t = fill(r, r.choice(XR)) + ("" if r.random() < .5 else ". " + fill(r, r.choice(XP))); p.own("x", "xreply", t)
            h = r.choice(["someone", "dev_anna", "tombaker"]); tw("@%s %s" % (h, t), d, in_reply_to_status_id_str=str(r.getrandbits(60)), in_reply_to_user_id_str="99", in_reply_to_screen_name=h, in_reply_to_status_id="1", in_reply_to_user_id="99")
        elif x < 0.85:     # a thread: replies to yourself are posts, not replies
            a = fill(r, r.choice(XP)) + " a thread:"; first = tw(a, d); p.own("x", "xpost", a)
            b = "1/ " + fill(r, r.choice(XP)); p.own("x", "xpost", b)
            tw(b, d, in_reply_to_status_id_str=first["id_str"], in_reply_to_user_id_str=me, in_reply_to_screen_name="mayaok", in_reply_to_status_id=first["id_str"], in_reply_to_user_id=me)
        elif x < 0.95:
            tw("RT @bigaccount: someone else's viral post that the user only reposted", d); p.other("viral post that the user only reposted")
        else:
            long = "\n\n".join(fill(r, t_) + "." for t_ in r.sample(XP, 6)) + "\n\nthat's it, that's the post."
            p.own("x", "post", long)
            notes.append({"noteTweet": {"noteTweetId": str(r.getrandbits(60)), "updatedAt": d.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "lifecycle": {"value": "3", "name": "Active", "originalName": "ACTIVE", "annotations": {}}, "createdAt": d.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
                          "core": {"styletags": [], "urls": [], "text": long, "mentions": [], "cashtags": [], "hashtags": []}}})
            tw(long[:270] + "… https://t.co/NoTe%04d" % i, d)      # the same post, cut short, is in tweets.js too
    half = len(tweets) // 2
    path = p.dir / "twitter-2025-03-04-abc123.zip"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("Your archive.html", "<html></html>")
        z.writestr("data/account.js", "window.YTD.account.part0 = " + json.dumps([{"account": {"email": p.emails[0], "createdVia": "web", "username": "mayaok", "accountId": me, "createdAt": "2015-01-01T00:00:00.000Z", "accountDisplayName": p.name}}], indent=2))
        z.writestr("data/tweets.js", "window.YTD.tweets.part0 = " + json.dumps(tweets[:half], indent=2, ensure_ascii=False))
        z.writestr("data/tweets-part1.js", "window.YTD.tweets.part1 = " + json.dumps(tweets[half:], indent=2, ensure_ascii=False))
        z.writestr("data/note-tweet.js", "window.YTD.note_tweet.part0 = " + json.dumps(notes, indent=2, ensure_ascii=False))
        z.writestr("data/deleted-tweets.js", "window.YTD.deleted_tweets.part0 = " + json.dumps([{"tweet": {"id_str": "5", "full_text": "a deleted tweet that should stay deleted", "created_at": "Tue Mar 04 09:12:44 +0000 2025"}}]))
        z.writestr("data/like.js", "window.YTD.like.part0 = " + json.dumps([{"like": {"tweetId": "1", "fullText": "a liked tweet by somebody else entirely"}}]))
        z.writestr("data/direct-messages.js", "window.YTD.direct_messages.part0 = []")
    p.other("a deleted tweet that should stay deleted"); p.other("a liked tweet by somebody else")
    return path

# ------------------------------------------------------------------ GitHub
COMMITS = ["fix retry loop in {thing}\n\nthe backoff was reset on every attempt, so it never backed off.", "{thing}: drop the second cache", "make {thing} tests deterministic\n\nseed the rng, freeze the clock. no more friday flakes.",
    "add index for {thing} lookups", "rename confusing flag in {thing}", "{thing}: handle empty input\n\nused to crash with a KeyError. now returns nothing, which is what callers expect.",
    "stop logging secrets in {thing} (oops)", "speed up {thing} by batching writes\n\n{n}x fewer round trips on the import path.", "remove dead code around {thing}", "document why {thing} is not async",
    "{thing}: fail loudly on bad config", "tighten timeout for {thing} calls", "split {thing} into two modules", "fix off-by-one in {thing} pagination", "cover the {thing} edge case with a test"]
def github_export(p, n):
    r = p.r; repo = p.dir / "code" / "tessera-api"; repo.mkdir(parents=True)
    env = dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null")
    def git(*a, **e): subprocess.run(["git", "-C", str(repo), "-c", "commit.gpgsign=false", *a], check=True, capture_output=True, env={**env, **e})
    git("init", "-q", "-b", "main")
    for i in range(n):
        d = p.tick().strftime("%Y-%m-%dT%H:%M:%S+00:00"); x = r.random()
        (repo / "f.txt").write_text(str(i))
        git("add", "-A")
        if x < 0.6:
            msg = fill(r, r.choice(COMMITS)).replace(" ", "-", 0); a = (p.name, p.emails[r.randrange(len(p.emails))]); p.own("github", "dev", msg)
        elif x < 0.75:
            msg = "Refactor the request pipeline for clarity\n\nThis commit comprehensively restructures the pipeline.\n\n🤖 Generated with [Claude Code](https://claude.com/claude-code)\n\nCo-Authored-By: Claude <noreply@anthropic.com>"; a = (p.name, p.emails[0])
        elif x < 0.85:
            msg = "teammate commit that the user did not write %d" % i; a = ("Tom Baker", "tom@bakerlabs.com")
        elif x < 0.92:
            msg = "Bump requests from 2.31.0 to 2.32.0"; a = ("dependabot[bot]", "49699333+dependabot[bot]@users.noreply.github.com")
        else:
            msg = fill(r, r.choice(COMMITS)); a = ("maya-ok", "12345+maya-ok@users.noreply.github.com"); p.own("github", "dev", msg)   # committed through the web UI with the noreply address
        git("commit", "-q", "-m", msg, GIT_AUTHOR_NAME=a[0], GIT_AUTHOR_EMAIL=a[1], GIT_COMMITTER_NAME=a[0], GIT_COMMITTER_EMAIL=a[1], GIT_AUTHOR_DATE=d, GIT_COMMITTER_DATE=d)
    p.other("teammate commit that the user did not write"); p.other("comprehensively restructures")
    (p.dir / "github").mkdir()
    prs = []
    for i in range(14):
        title = fill(r, r.choice(COMMITS)).split("\n")[0]; body = fill(r, "what: " + r.choice(MAYA["body"]) + "\n\nwhy: " + r.choice(MAYA["body"]) + "\n\ntested on staging.")
        if i % 5 == 4: body = "<!-- Please describe your change -->\n" + body + "\r\n\r\n- [x] tests\r\n- [ ] docs"
        p.own("github", "dev", None)
        prs.append({"url": f"https://api.github.com/repos/tessera/api/issues/{i+10}", "repository_url": "https://api.github.com/repos/tessera/api", "html_url": f"https://github.com/tessera/api/pull/{i+10}", "id": 2000 + i, "node_id": "PR_kw%d" % i, "number": i + 10,
                    "title": title, "user": {"login": "maya-ok", "id": 12345, "type": "User"}, "labels": [], "state": "closed", "comments": 2, "created_at": p.tick().strftime("%Y-%m-%dT%H:%M:%SZ"), "author_association": "MEMBER",
                    "pull_request": {"url": "x", "merged_at": None}, "body": body if i != 3 else None, "score": 1.0})
    (p.dir / "github" / "prs.jsonl").write_text("\n".join(json.dumps(x) for x in prs) + "\n", encoding="utf-8")
    revs = []
    REV = ["nit: this name lies, it's not a list", "can we not swallow the exception here?", "why {n}? magic number, pull it out", "this will n+1 on the {thing} page", "lgtm, one question below", "this branch is never hit afaict", "prefer early return here", "tests?", "same as above", "nice, much simpler than before", "does this hold when the {thing} is empty?", "leftover debug print"]
    for i in range(16):
        revs.append({"url": "x", "pull_request_review_id": 900 + i, "id": 3000 + i, "node_id": "PRRC_%d" % i, "diff_hunk": "@@ -1,3 +1,4 @@\n def f():\n-    pass\n+    return 1", "path": "a.py", "user": {"login": "maya-ok", "type": "User"},
                     "body": fill(r, r.choice(REV)), "created_at": p.tick().strftime("%Y-%m-%dT%H:%M:%SZ"), "html_url": f"https://github.com/tessera/api/pull/{i}#discussion_r{i}", "pull_request_url": "https://api.github.com/repos/tessera/api/pulls/1"})
        p.own("github", "dev", None)
    (p.dir / "github" / "reviews-api.jsonl").write_text("\n".join(json.dumps(x) for x in revs) + "\n", encoding="utf-8")
    return repo

def text_export(p):
    d = p.dir / "posts"; d.mkdir()
    for i in range(6):
        t = "\n\n".join(fill(p.r, x) for x in p.r.choice([LENA_DE["body"], LENA_EN["body"]])[i:i+3])
        t = t[0].upper() + t[1:]
        (d / f"newsletter-{i}.md").write_text(t + "\n", encoding="utf-8"); p.own("text", "post", t)

def finish(p, cfg):
    (OUT / p.key / "truth.json").write_text(json.dumps({"own": p.truth, "never": sorted(set(p.never))}, ensure_ascii=False, indent=1), encoding="utf-8")
    (OUT / p.key / "persona.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=1), encoding="utf-8")

# ------------------------------------------------------------------ personas
maya = P("maya", "Maya Okafor", ["maya@tessera.dev", "maya.okafor@gmail.com"], 11)
mbox(maya, {"en": MAYA}, 220, "en", "Sent", apple=0.2)
claude_export(maya, 120, PROMPTS); x_archive(maya, 160); github_export(maya, 70)
finish(maya, {"owner": "Maya Okafor", "own_emails": maya.emails, "own_names": ["Maya Okafor"], "about": "Staff engineer. English only. Lowercase, terse, signs 'cheers' or 'm'. Exported Sent mail only from Google Takeout, a Claude export, an X archive, a local clone and gh JSON files."})

dm = P("dmitry", "Дмитрий Соколов", ["dmitry@paruslabs.io"], 22)
mbox(dm, {"ru": DMI_RU, "en": DMI_EN}, 260, "ru", "Отправленные", whole=True, apple=0.12, outlook=0.12)
telegram_export(dm, TG_RU, 320, "Дмитрий Соколов", True, "ru")
linkedin_export(dm, {"ru": DMI_RU, "en": DMI_EN}, "Dmitry Sokolov", 60, 40, 24, True)
chatgpt_export(dm, 90, PROMPTS_RU)
finish(dm, {"owner": "Dmitry Sokolov", "own_emails": dm.emails, "own_names": ["Дмитрий Соколов", "Dmitry Sokolov"], "about": "Founder, writes Russian and English. Gmail interface in Russian, exported the WHOLE mailbox by mistake. Full Telegram export, complete LinkedIn archive (zip), ChatGPT export split over two numbered files."})

lena = P("lena", "Lena Brandt", ["lena@brandt-kommunikation.example"], 33)
mbox(lena, {"de": LENA_DE, "en": LENA_EN}, 200, "de", "Gesendet", apple=0.25, outlook=0.15)
telegram_export(lena, TG_DE, 120, "Lena", False, "de")
linkedin_export(lena, {"de": LENA_DE, "en": LENA_EN}, "Lena Brandt", 45, 30, 20, False)
text_export(lena)
finish(lena, {"owner": "Lena Brandt", "own_emails": lena.emails, "own_names": ["Lena Brandt", "Lena"], "about": "Marketing consultant, not technical. German (formal Sie) and English. Gmail interface in German, Sent only. Two single-chat Telegram exports, LinkedIn archive unzipped into a folder, newsletter texts as .md files."})
print({p.key: len(p.truth) for p in (maya, dm, lena)})
