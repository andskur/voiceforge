"""Builds small synthetic exports for all four sources. No real data."""
from __future__ import annotations

import csv
import json
import mailbox
import random
from email.message import EmailMessage
from email.utils import format_datetime
from datetime import datetime, timedelta, timezone
from pathlib import Path

OWN, NAME = "sam@example.com", "Sam Rivers"
PEOPLE = [("Anna", "anna@shop.nl"), ("Tom", "tom@valley.io"), ("Jelena", "jelena@relo.nl"), ("David", "david@corp.com"), ("Mila", "mila@studio.org")]
BODIES = [
    "Thanks for the answer.\n\nI have just uploaded bank statement with my name and address.",
    "Booked a slot for next Wednesday, 17:00.\n\nLooking forward to speaking to you!",
    "A signed contract is in the attachments.",
    "Sure, i can also share a working contract if you need it.",
    "Sorry again for the delayed response.\n\nIt would be great to have a call next week and discuss it.",
    "Please let me know if you can see the attachments in this email.",
    "Want to confirm the appointment for the following Monday. Also, it seems like i need an address where we will meet =)",
    "Thanks for your help!\n\nPlease let me know if you find them.",
    "I have sent the payment a few days ago. Could you please let me know if everything is okay?",
    "Got it, thanks. Will check today and come back to you.",
    "Yes, Tuesday works for me. Please send the invite.",
    "Not sure this fits us right now. Let's talk again in March.",
]
RU = ["Спасибо, жду", "Да, как только соберу, пришлю документы.", "Простите за долгую паузу, отвечу завтра.", "Хорошо, давайте созвонимся в среду.",
      "Получил, спасибо. Посмотрю сегодня.", "Нет, так не подойдет, давайте иначе.", "Договорились, пришлите счет.", "Понял, проверю и вернусь."]
DMS = ["hey, got a minute?", "sounds good, let's do it", "will send it tonight", "thanks, that helps a lot", "not sure, need to check with the team",
       "ok, makes sense", "can you share the doc?", "yes, works for me", "let's sync tomorrow morning", "done, check please", "hm, i would do it differently"]
TG = ["ок, сделаю", "да, давай завтра", "спасибо!", "не уверен, надо проверить", "скинь ссылку плиз", "готово, глянь", "ну такое, я бы сделал иначе",
      "понял", "давай созвон в 11", "ага, вижу", "щас посмотрю", "норм, беру"]
XP = ["shipped the new sync worker today, 3x faster on cold start", "hot take: most retries hide a bug you should fix instead",
      "we cut the cache layer and latency went down. sometimes less is more", "writing the postmortem first changes how you run the incident"]
XR = ["yes, same here", "we tried that, did not scale past 10 nodes", "good point, will test", "not sure, depends on the queue depth"]
ASKS = ["make it shorter please", "no, i meant the second option", "ok now add tests for this", "why it fails on empty input?", "rewrite without the last part",
        "good, lets continue with the next step", "can you explain what this function does", "stop, first a plan", "use go instead of python here", "show me only the diff"]


def build(root) -> dict:
    rnd = random.Random(7)
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    box = mailbox.mbox(str(root / "takeout.mbox"))
    start = datetime(2024, 1, 10, 9, 0, tzinfo=timezone.utc)

    def mail(i, sender, to, subject, body, when, labels="Sent", html=False):
        m = EmailMessage()
        m["From"], m["To"], m["Subject"] = sender, to, subject
        m["Date"], m["Message-ID"], m["X-Gmail-Labels"] = format_datetime(when), f"<{i}@example.com>", labels
        if html:
            m.set_content("<html><body>" + "".join(f"<div>{ln}</div>" for ln in body.split("\n")) + "</body></html>", subtype="html")
        else:
            m.set_content(body)
        box.add(m)

    i = 0
    for k in range(44):                                    # clean English mail, 2024 and 2025
        name, addr = PEOPLE[k % len(PEOPLE)]
        greet = rnd.choice([f"Hi {name},", f"Hi {name},", f"Hello {name},", "Hi,"])
        body = f"{greet}\n\n{BODIES[k % len(BODIES)]}" + (f"\n\nRef {k}." if k >= len(BODIES) else "") + "\n\nKind Regards,\nSam Rivers"
        when = start + timedelta(days=14 * k)
        quoted = f"\n\nOn {when:%a, %b %d, %Y} at 10:34 AM {name} <{addr}> wrote:\n\n> Could you confirm this for me?\n> Thanks\n"
        mail(i, f"{NAME} <{OWN}>", f"{name} <{addr}>", "Re: documents", body + (quoted if k % 2 else ""), when, html=(k % 9 == 0)); i += 1
    for k in range(12):                                    # Russian mail
        body = f"Добрый день!\n\n{RU[k % len(RU)]}" + (f"\n\nНомер {k}." if k >= len(RU) else "") + "\n\nС уважением,\nСэм"
        mail(i, f"{NAME} <{OWN}>", "bank@gpb.ru", "Re: заявка", body + "\n\nпн, 4 мар. 2024 г. в 12:01, Банк <bank@gpb.ru>:\n\n> Ваше обращение принято.\n", start + timedelta(days=20 * k)); i += 1
    ai = ("Hi Tom,\n\nI hope this email finds you well \u2014 picking up our thread from October. It's not just a migration, it's a full redesign of the "
          "platform, leveraging robust automation across teams, and i wanted to share where we are and what happens next on our side before the "
          "end of this week so everybody has the same picture.\n\nBest,\nSam")
    mail(i, f"{NAME} <{OWN}>", "tom@valley.io", "Re: status", ai, datetime(2026, 11, 20, 9, 0, tzinfo=timezone.utc)); i += 1
    long_recent = "Hi Anna,\n\n" + " ".join(["Here is the long update on the project that covers every point in order."] * 6) + "\n\nBest,\nSam"
    mail(i, f"{NAME} <{OWN}>", "anna@shop.nl", "Update", long_recent, datetime(2026, 10, 2, 9, 0, tzinfo=timezone.utc)); i += 1
    mail(i, f"{NAME} <{OWN}>", "anna@shop.nl", "Re: ok", "Hi Anna,\n\nOk, done.\n\nKind Regards,\nSam Rivers", datetime(2026, 10, 3, 9, 0, tzinfo=timezone.utc)); i += 1
    mail(i, f"{NAME} <{OWN}>", "anna@shop.nl", "Invitation: sync @ Mon", "This event has been updated", start); i += 1
    mail(i, f"{NAME} <{OWN}>", OWN, "note to self", "remember the keys", start); i += 1
    mail(i, "Anna <anna@shop.nl>", OWN, "Hello", "Hi Sam, this is a received message and must not be ingested.", start, labels="Inbox"); i += 1
    box.flush(); box.close()

    claude = [{"uuid": f"c{n}", "name": "chat", "chat_messages": [
        {"uuid": f"c{n}-{j}", "sender": "human" if j % 2 == 0 else "assistant", "created_at": f"2025-06-{1 + n:02d}T10:{j:02d}:00Z",
         "text": ASKS[(n * 3 + j // 2) % len(ASKS)] + (f" (case {n}{j})" if j % 2 == 0 else " Sure, here is the answer.")} for j in range(6)]} for n in range(8)]
    claude[0]["chat_messages"].append({"uuid": "paste", "sender": "human", "created_at": "2025-06-01T11:00:00Z", "text": "fix this\n```go\nfunc main() {}\n```"})
    (root / "claude.json").write_text(json.dumps(claude), encoding="utf-8")
    gpt = [{"id": f"g{n}", "title": "t", "mapping": {f"m{j}": {"message": {"id": f"g{n}m{j}", "author": {"role": "user" if j % 2 == 0 else "assistant"},
           "create_time": 1735700000 + n * 1000 + j, "content": {"content_type": "text", "parts": [ASKS[(n + j) % len(ASKS)] + f" [{n}.{j}]"]}}} for j in range(4)}} for n in range(5)]
    (root / "chatgpt.json").write_text(json.dumps(gpt), encoding="utf-8")

    li = root / "linkedin"
    li.mkdir(exist_ok=True)
    with open(li / "messages.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["CONVERSATION ID", "CONVERSATION TITLE", "FROM", "SENDER PROFILE URL", "TO", "RECIPIENT PROFILE URLS", "DATE", "SUBJECT", "CONTENT", "FOLDER"])
        for n in range(30):
            conv, day = f"conv{n % 6}", f"2025-03-{1 + n % 27:02d} 1{n % 9}:00:00 UTC"
            w.writerow([conv, "", "Other Person", "", NAME, "", day, "", f"Hi Sam, question number {n}?", "INBOX"])
            w.writerow([conv, "", NAME, "", "Other Person", "", day.replace(":00:00", ":05:00"), "", DMS[n % len(DMS)] + (f" ({n})" if n >= len(DMS) else ""), "INBOX"])
    with open(li / "Comments.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh); w.writerow(["Date", "Link", "Message"])
        for n in range(14):
            w.writerow([f"2025-04-{1 + n:02d} 09:00:00", f"https://example.com/p/{n}", f"Agree with point {n}. We saw the same on our side, latency went down after we cut the cache layer."])
    with open(li / "Shares.csv", "w", encoding="utf-8", newline="") as fh:
        fh.write("Notes:\n\"Some shares may be missing.\"\n\n")
        w = csv.writer(fh); w.writerow(["Date", "ShareLink", "ShareCommentary", "SharedUrl", "MediaUrl", "Visibility"])
        for n in range(10):
            w.writerow([f"2025-05-{1 + n:02d} 08:00:00", f"https://example.com/s/{n}", f"We shipped release {n} this week.\n\nThree things went well and one did not. The one that did not was the rollout plan, and here is what i would change.", "", "", "MEMBER_NETWORK"])

    msgs, mid = [], 0
    for n in range(36):
        mid += 1; msgs.append({"id": mid, "type": "message", "date": f"2025-02-{1 + n % 27:02d}T12:{n % 60:02d}:00", "from": "Петр", "from_id": "user555", "text": f"привет, вопрос {n}?"})
        mid += 1; msgs.append({"id": mid, "type": "message", "date": f"2025-02-{1 + n % 27:02d}T12:{n % 60:02d}:30", "from": NAME, "from_id": "user111", "reply_to_message_id": mid - 1,
                               "text": [TG[n % len(TG)], {"type": "plain", "text": f" ({n})" if n >= len(TG) else ""}]})
    mid += 1; msgs.append({"id": mid, "type": "message", "date": "2025-02-28T10:00:00", "from": NAME, "from_id": "user111", "forwarded_from": "News", "text": "forwarded text must be skipped"})
    tg = {"personal_information": {"user_id": 111, "first_name": "Sam"}, "chats": {"list": [{"name": "Петр", "type": "personal_chat", "id": 42, "messages": msgs}]}}
    (root / "telegram.json").write_text(json.dumps(tg, ensure_ascii=False), encoding="utf-8")

    xs = [{"tweet": {"id_str": str(1000 + n), "created_at": f"Wed Oct {1 + n:02d} 20:19:24 +0000 2025", "full_text": XP[n % len(XP)] + f" v{n} https://t.co/abc{n}"}} for n in range(14)]
    xs += [{"tweet": {"id_str": str(2000 + n), "created_at": f"Thu Nov {1 + n:02d} 09:10:00 +0000 2025", "in_reply_to_status_id_str": "77", "in_reply_to_screen_name": "other",
                      "full_text": f"@other @third {XR[n % len(XR)]} ({n})"}} for n in range(12)]
    xs += [{"tweet": {"id_str": "3000", "created_at": "Thu Nov 20 09:10:00 +0000 2025", "full_text": "RT @someone: a repost that must be skipped"}}]
    (root / "x" / "data").mkdir(parents=True, exist_ok=True)
    (root / "x" / "data" / "tweets.js").write_text("window.YTD.tweets.part0 = " + json.dumps(xs), encoding="utf-8")

    gh = [{"node_id": f"PR{n}", "title": f"fix retry loop in sync worker {n}", "body": "retry was unbounded. cap it at 5 and log the last error\n\ntested on staging",
           "created_at": f"2025-07-{1 + n:02d}T10:00:00Z", "pull_request": {}, "user": {"login": "sam", "type": "User"}, "repository_url": "https://api.github.com/repos/sam/app"} for n in range(8)]
    gh += [{"node_id": f"RC{n}", "body": f"nit: this can be one query, no need for the loop ({n})", "created_at": f"2025-08-{1 + n:02d}T10:00:00Z", "diff_hunk": "@@",
            "user": {"login": "sam", "type": "User"}} for n in range(4)]
    gh += [{"node_id": "BOT", "title": "Bump deps", "body": "automated bump that must be skipped", "created_at": "2025-08-20T10:00:00Z", "user": {"login": "dependabot", "type": "Bot"}}]
    (root / "github.jsonl").write_text("".join(json.dumps(x) + "\n" for x in gh), encoding="utf-8")

    notes = root / "notes"
    notes.mkdir(exist_ok=True)
    (notes / "a.md").write_text("first note typed by hand\n\n---\n\nsecond note, also by hand", encoding="utf-8")
    (notes / "b.txt").write_text("third note", encoding="utf-8")

    (root / "voiceforge.toml").write_text(
        f'owner = "{NAME}"\nown_emails = ["{OWN}"]\nown_names = ["{NAME}"]\n\n[cutoff]\nemail = "2025-12-31"\nshort_words = 40\n\n[pack]\nname = "sam"\nmin_records = 8\ninline_budget = 30000\n', encoding="utf-8")
    return {"root": root}


if __name__ == "__main__":
    import sys
    build(sys.argv[1] if len(sys.argv) > 1 else "tests/tmp")
    print("fixtures written")
