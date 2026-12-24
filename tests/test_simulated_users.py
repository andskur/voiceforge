"""Regression tests for what three simulated users found: exports in the vendors' real layouts, and first runs from the README.

Every fixture here is written by hand in the shape the vendor writes it. None of it is real data.
"""
import io
import json
import os
import tempfile
import textwrap
import unittest
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from voiceforge import adapters, check, clean, cli, compile as compiler, learn, llm, pipeline, profile
from voiceforge.records import Record, hash_id, lang_score

OWN = "sam@example.org"


def run(argv):
    out = io.StringIO()
    with redirect_stdout(out), redirect_stderr(out):
        try:
            code = cli.main(argv)
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else 1
            out.write(str(e.code))
    return code, out.getvalue()


def mbox(tmp, messages):
    parts = []
    for i, (headers, body) in enumerate(messages):
        parts.append(f"From {i}@xxx Tue Mar 04 09:12:44 +0000 2025\n{headers}\n\n{body}\n")
    p = Path(tmp) / "Sent.mbox"
    p.write_text("\n".join(parts), encoding="utf-8")
    return p


class Mail(unittest.TestCase):
    def read(self, headers, body, own=(OWN,)):
        with tempfile.TemporaryDirectory() as tmp:
            return list(adapters.gmail_mbox(mbox(tmp, [(headers, body)]), list(own)))

    def test_gmail_hard_wrapping_is_undone(self):
        long = "this is one paragraph that the author typed as a single line and that Gmail then broke at seventy-eight characters for the plain part."
        body = "\n".join(textwrap.wrap(long, 78)) + "\n\nsecond paragraph.\n\n" + "\n".join(textwrap.wrap(
            "On Tue, Mar 4, 2025 at 4:12 PM Anna Lee <anna.lee@northwind.example> wrote:", 78)) + "\n\n> Could you look?\n> Regards, Anna"
        r = self.read(f"X-Gmail-Labels: Sent\nFrom: Sam <{OWN}>\nTo: anna@x.example\nSubject: Re: a\nContent-Type: text/plain; charset=UTF-8", body)[0]
        self.assertEqual(r.text, long + "\n\nsecond paragraph.")
        self.assertEqual(r.reply_to, "Could you look?\nRegards, Anna")

    def test_short_lines_stay_lines(self):
        self.assertEqual(clean.unwrap("Hi Anna,\nyes.\n\n1. one\n2. two\n\nBest,\nSam"), "Hi Anna,\nyes.\n\n1. one\n2. two\n\nBest,\nSam")

    def test_format_flowed(self):
        r = self.read(f"From: {OWN}\nTo: a@x.example\nSubject: Re: a\nContent-Type: text/plain; charset=utf-8; format=flowed",
                      "first part of a sentence \nand its end.\nA real new line.\n\nVon meinem iPhone gesendet\n\n> Am 04.03.2025 um 10:00 schrieb A <a@x.example>:\n> \n> Hallo")[0]
        self.assertEqual(r.text, "first part of a sentence and its end.\nA real new line.")

    def test_html_only_mail_block_by_block(self):
        html = '<div dir="ltr">marc -<div>merged. ships friday.</div><div><br></div><div>thx</div></div>'
        r = self.read(f"From: {OWN}\nTo: a@x.example\nSubject: a\nContent-Type: text/html; charset=UTF-8", html)[0]
        self.assertEqual(r.text, "marc -\nmerged. ships friday.\n\nthx")

    def test_outlook_html_keeps_empty_lines_and_drops_the_quoted_block(self):
        html = ('<html><head><style>p{margin:0}</style></head><body><p class="MsoNormal">Hi Jonas,</p><p class="MsoNormal">&nbsp;</p><p class="MsoNormal">Got it.</p>'
                '<p class="MsoNormal">&nbsp;</p><div style="border-top:solid"><p class="MsoNormal"><b>Von:</b> Jonas &lt;j@x.example&gt;<br><b>Gesendet:</b> Montag<br>'
                '<b>An:</b> Sam &lt;sam@example.org&gt;<br><b>Betreff:</b> Budget</p></div><p class="MsoNormal">Hallo Sam, passt das?</p></body></html>')
        r = self.read(f"From: {OWN}\nTo: j@x.example\nSubject: RE: Budget\nContent-Type: text/html; charset=utf-8", html)[0]
        self.assertEqual(r.text, "Hi Jonas,\n\nGot it.")
        self.assertEqual(r.reply_to, "Hallo Sam, passt das?")                    # no An: or Betreff: line, no address of the author

    def test_localized_labels(self):
        head = "From: someone@else.example\nTo: a@x.example\nSubject: a\nContent-Type: text/plain; charset=UTF-8\nX-Gmail-Labels: "
        self.assertEqual(len(self.read(head + "=?UTF-8?B?0J7RgtC/0YDQsNCy0LvQtdC90L3Ri9C1?=", "typed by me")), 1)         # Отправленные
        self.assertEqual(len(self.read(head + "Gesendet", "typed by me")), 1)
        draft = f"From: {OWN}\nTo: a@x.example\nSubject: a\nContent-Type: text/plain; charset=UTF-8\nX-Gmail-Labels: "
        self.assertEqual(self.read(draft + "=?UTF-8?B?0KfQtdGA0L3QvtCy0LjQutC4?=", "never sent"), [])                        # Черновики
        self.assertEqual(self.read(draft + "=?UTF-8?Q?Entw=C3=BCrfe?=", "never sent"), [])

    def test_a_forward_has_no_message_being_answered(self):
        body = "fyi, see below\n\n---------- Forwarded message ---------\nFrom: A <a@x.example>\nDate: Mon\nSubject: s\nTo: Sam\n\nSomebody else's whole mail."
        r = self.read(f"From: {OWN}\nTo: b@x.example\nSubject: Fwd: s\nContent-Type: text/plain; charset=UTF-8", body)[0]
        self.assertEqual((r.text, r.reply_to), ("fyi, see below", ""))

    def test_nothing_matched_names_who_was_seen(self):
        adapters.NOTES.clear()
        self.assertEqual(self.read("From: other@x.example\nTo: b@x.example\nSubject: s\nContent-Type: text/plain", "hello"), [])
        self.assertIn("other@x.example (1)", adapters.NOTES[0])


class Exports(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_chatgpt_turn_with_a_picture(self):
        conv = [{"id": "c", "mapping": {"n": {"message": {"id": "m", "author": {"role": "user"}, "create_time": 1.7e9,
                "content": {"content_type": "multimodal_text", "parts": [{"content_type": "image_asset_pointer"}, "what is on this picture"]}}},
                "u": {"message": {"id": "u", "author": {"role": "user"}, "content": {"content_type": "user_editable_context", "user_profile": "about me"}}}}}]
        (self.tmp / "c.json").write_text(json.dumps(conv))
        self.assertEqual([r.text for r in adapters.chat_export(self.tmp / "c.json")], ["what is on this picture"])

    def test_linkedin_quoting_and_drafts(self):
        d = self.tmp / "li"
        d.mkdir()
        (d / "Comments.csv").write_text('Date,Link,Message\n2024-02-11 09:21:13,https://l.example/1,"Good, but the \\"quick win\\" is rarely quick, I think"\n')
        (d / "Shares.csv").write_text('Date,ShareLink,ShareCommentary,SharedUrl,MediaUrl,Visibility\n2024-01-05 10:00:00,https://l.example/2,"We shipped.""\n""\n""1. one""\n""2. two",,,MEMBER_NETWORK\n')
        (d / "messages.csv").write_text("CONVERSATION ID,CONVERSATION TITLE,FROM,SENDER PROFILE URL,TO,RECIPIENT PROFILE URLS,DATE,SUBJECT,CONTENT,FOLDER,ATTACHMENTS,IS MESSAGE DRAFT\n"
                                        "1,,Sam Rivers,,A,,2024-01-01 10:00:00 UTC,,sent one,INBOX,,No\n1,,Sam Rivers,,A,,2024-01-01 11:00:00 UTC,,never sent,INBOX,,Yes\n")
        got = {r.register: r.text for r in adapters.linkedin(d, ["Sam Rivers"])}
        self.assertEqual(got, {"comment": 'Good, but the "quick win" is rarely quick, I think', "post": "We shipped.\n\n1. one\n2. two", "dm": "sent one"})
        adapters.NOTES.clear()
        list(adapters.linkedin(d, ["Samuel"]))
        self.assertIn("Sam Rivers (1)", adapters.NOTES[0])

    def x_zip(self):
        tw = lambda text, **kw: {"tweet": {"id_str": str(abs(hash(text))), "full_text": text, "created_at": "Tue Mar 04 09:12:44 +0000 2025", **kw}}
        long = "a long post " * 30
        p = self.tmp / "x.zip"
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("data/account.js", 'window.YTD.account.part0 = [{"account": {"accountId": "7"}}]')
            z.writestr("data/tweets.js", "window.YTD.tweets.part0 = " + json.dumps([tw("first post"), tw("RT @a: not mine"), tw(long[:250] + "… https://t.co/abc")]))
            z.writestr("data/tweets-part1.js", "window.YTD.tweets.part1 = " + json.dumps([
                tw("@me 2/ more of my thread", in_reply_to_status_id_str="1", in_reply_to_user_id_str="7"), tw("@bob agreed", in_reply_to_status_id_str="2", in_reply_to_user_id_str="9")]))
            z.writestr("data/note-tweet.js", "window.YTD.note_tweet.part0 = " + json.dumps([{"noteTweet": {"noteTweetId": "5", "createdAt": "2025-03-04T09:00:00.000Z", "core": {"text": long}}}]))
            z.writestr("data/like.js", 'window.YTD.like.part0 = [{"like": {"fullText": "not mine"}}]')
        return p, long

    def test_x_part_files_threads_and_long_posts(self):
        p, long = self.x_zip()
        got = sorted((r.register, r.text) for r in adapters.x_archive(p))
        self.assertEqual(got, sorted([("post", long.strip()), ("xpost", "first post"), ("xpost", "@me 2/ more of my thread"), ("xreply", "agreed")]))
        with zipfile.ZipFile(p) as z:
            z.extractall(self.tmp / "x")
        one_file = sorted((r.register, r.text) for r in adapters.x_archive(self.tmp / "x" / "data" / "tweets.js"))
        self.assertEqual(one_file, got)                                           # one file of the archive brings its neighbours

    def test_telegram_folder_and_text_files(self):
        d = self.tmp / "chat"
        d.mkdir()
        (d / "result.json").write_text(json.dumps({"name": "A", "type": "personal_chat", "id": 1, "messages": [
            {"id": 1, "type": "message", "date": "2025-01-01T10:00:00", "from": "Sam", "from_id": "user1", "text": ["see ", {"type": "link", "text": "https://x.example"}]}]}))
        self.assertEqual([r.text for r in adapters.telegram(d, ["Sam"])], ["see https://x.example"])
        (self.tmp / "p.md").write_text("an old newsletter")
        self.assertEqual([r.ts for r in adapters.text_files(f"post={self.tmp / 'p.md'}")], [""])      # no date, so no cut-off applies
        with self.assertRaises(SystemExit):
            list(adapters.text_files(f"newsletter={self.tmp / 'p.md'}"))


class Language(unittest.TestCase):
    def test_short_messages_take_the_language_of_their_chat(self):
        chat = hash_id("chat")
        texts = ["я посмотрю договор завтра и отвечу", "щас гляну https://example.com/doc/1", "ок", "ok", "+", "спс"]
        recs = [Record(id=str(i), source="telegram", register="dm", ts="", text=t, to=chat) for i, t in enumerate(texts)]
        recs += [Record(id="c", source="linkedin", register="comment", ts="", text="Congrats tom! Well deserved.", to="x")]
        recs += [Record(id=f"r{i}", source="linkedin", register="comment", ts="", text="Согласен почти со всем, хороший разбор", to=f"y{i}") for i in range(3)]
        got = {r.text: r.lang for r in pipeline.annotate(recs, pipeline.load_config(None))}
        for t in texts:
            self.assertEqual(got[t], "ru", t)
        self.assertEqual(got["Congrats tom! Well deserved."], "en")              # Latin words are not Russian, whatever surrounds them

    def test_german(self):
        for t in ("ich schau es mir heute Abend an", "kannst du mir den Link schicken?", "Herzlichen Glückwunsch! Sehr verdient.", "passt, bis gleich"):
            self.assertEqual(lang_score(t)[0], "de", t)
        self.assertEqual(lang_score("that works for me, thanks")[0], "en")


EMAILS_DE = [f"Hallo Frau Weber,\n\nvielen Dank. Ich melde mich bei Ihnen bis Tag {i}.\n\nHerzliche Grüße\nLena" for i in range(20)] + \
            [f"Liebe Anna,\n\ndas passt gut für Sie, Termin {i} steht.\n\nBeste Grüße\nLena Brandt" for i in range(20)]
EMAILS_EN = [f"hey anna,\ncan't do day {i}, sorry. i'll send the API notes after.\n\ncheers, m" for i in range(20)] + \
            [f"merged. the Q3 change {i} goes out with the deploy.\n\nthx" for i in range(20)]


class Profile(unittest.TestCase):
    def test_forms_are_counted_from_the_authors_own_text(self):
        st = profile.stats(EMAILS_DE, "de", "email")
        self.assertEqual({o["form"] for o in st["openers"]}, {"Hallo Frau {name},", "Liebe {name},"})
        self.assertEqual({o["form"] for o in st["signoffs"]}, {"Herzliche Grüße / Lena", "Beste Grüße / Lena Brandt"})
        self.assertEqual(st["no_final_period"], 0)
        self.assertEqual(st["address"], {"formal": 40, "informal": 0})
        self.assertIn("Never du", profile.render(st, "email"))
        en = profile.stats(EMAILS_EN, "en", "email")
        self.assertEqual({o["form"] for o in en["signoffs"]}, {"cheers, m", "thx"})
        self.assertIn("hey {name},", {o["form"] for o in en["openers"]})          # as typed, lower case
        self.assertIn("an em dash", en["never_typed"])

    def test_last_lines_of_posts_are_not_sign_offs(self):
        posts = [f"We shipped thing {i}.\n\nIt took a while.\n\nWrite to me directly." for i in range(12)]
        self.assertEqual([o["form"] for o in profile.stats(posts, "en", "post")["signoffs"]], ["(none)"])

    def test_paragraphs_are_counted(self):
        self.assertEqual(profile.stats(["Hi Tom,\n\none.\n\ntwo.\n\nthree.\n\nBest,\nSam"] * 10, "en", "email")["paragraphs"], 3)


class Check(unittest.TestCase):
    def test_address_marks_and_case(self):
        de = profile.stats(EMAILS_DE, "de", "email")
        res = check.check("Hallo Frau Weber,\n\nkannst du mir das bis morgen schicken? Ich warte auf dich.\n\nHerzliche Grüße\nLena", de, [])
        self.assertTrue(any("informally (du)" in h for h in res["hard"]))
        en = profile.stats(EMAILS_EN, "en", "email")
        res = check.check("I cannot make Tuesday — sorry. Thursday after two works for me, I will bring the numbers.", en, [])
        soft = " | ".join(res["soft"])
        for needle in ("an em dash", "capital letter", 'capital "I"', "no contractions"):
            self.assertIn(needle, soft)
        self.assertEqual(check.check("hey anna,\ncan't do friday, sorry. i'll ping you after.\n\ncheers, m", en, [])["soft"], [])

    def test_the_authors_own_stock_sentence_is_not_a_copy(self):
        st = profile.stats(EMAILS_EN, "en", "email")
        sentence = "thank you for your message, I have looked at the offer and will come back to you with notes by the end of the week."
        twice = [{"text": sentence + f" {i}"} for i in range(2)]
        self.assertFalse(any("copies" in h for h in check.check(sentence, st, twice)["hard"]))
        self.assertTrue(any("copies 2" in h for h in check.check(sentence, st, twice[:1])["hard"]))           # nearly the whole draft is one example
        part = check.check("hi tom, " + " ".join(sentence.split()[:14]) + " and then something entirely different follows here, about another matter altogether, at length.", st, twice[:1])
        self.assertFalse(any("copies" in h for h in part["hard"]))
        self.assertTrue(any("shares 14 words" in x for x in part["soft"]))                                    # a stock sentence is a note, not a failure


class Portable(unittest.TestCase):
    def pack(self, texts, lang):
        return {"owner": "Lena Brandt", "name": "lena", "registers": [{"register": "email", "lang": lang, "stats": {"learned": {}, "phrases": [{"phrase": "tell anna politely", "count": 3}]},
                "profile": 'Repeated phrases: "tell anna politely".', "examples": [{"id": str(i), "text": t, "reply_to": "their words"} for i, t in enumerate(texts)],
                "heldout": [], "contrast": [], "corrections": [], "recipients": {"people": {"abc": {}}, "kinds": {"northwind.example": {}}}}]}

    def test_names_go_terms_and_german_nouns_stay(self):
        en = self.pack(["Hi Anna,\n\nthe API keys and the Q3 report are with Priya. +1 to what anna said, call me on +44 20 7946 0958.\n\nBest,\nLena", "Hi Priya,\n\nok.\n\nLena"], "en")
        out = compiler.portable(en)["registers"][0]
        text = out["examples"][0]["text"]
        self.assertEqual(text, "Hi {name},\n\nthe API keys and the Q3 report are with {name}. +1 to what {name} said, call me on {number}.\n\nBest,\nLena")
        self.assertEqual((out["examples"][0]["reply_to"], out["recipients"]), ("", {}))
        self.assertNotIn("anna", out["profile"] + json.dumps(out["stats"]))
        de = self.pack(["Hallo Frau Weber,\n\nvielen Dank für Ihre Nachricht. Ich habe mir das Angebot angesehen und melde mich bei Ihnen.\n\nViele Grüße\nLena"], "de")
        self.assertEqual(compiler.portable(de)["registers"][0]["examples"][0]["text"],
                         "Hallo Frau {name},\n\nvielen Dank für Ihre Nachricht. Ich habe mir das Angebot angesehen und melde mich bei Ihnen.\n\nViele Grüße\nLena")

    def test_a_name_that_is_also_a_word(self):
        texts = [f"Том, привет.\n\nСкинь плз отчёт {i} в том виде, как есть." for i in range(4)] + ["Привет, Аня!\n\nпередай ане спасибо"]
        out = compiler.portable(self.pack(texts, "ru"))["registers"][0]["examples"]
        self.assertIn("в том виде", out[0]["text"])                              # the word stays, the greeting name goes
        self.assertTrue(out[0]["text"].startswith("{name}, привет."))

    def test_domain_forms_need_several_people_and_no_webmail(self):
        mk = lambda n, addr, dom, text: Record(id=f"{addr}{n}", source="gmail", register="email", ts="", text=text, to=hash_id(addr), to_kind=dom)
        recs = [mk(n, "nina@outlook.com", "outlook.com", f"Нина, привет.\n\nок {n}\n\nОбнимаю =)") for n in range(8)]
        recs += [mk(n, "one@corp.example", "corp.example", f"Dear Tom,\n\nnoted {n}.\n\nRegards,\nSam") for n in range(8)]
        recs += [mk(n, f"p{n}@firm.example", "firm.example", f"Hi,\n\nfine {n}.\n\nSam") for n in range(20)]
        rc = pipeline.recipients(recs)
        self.assertEqual(rc["kinds"], {})                                         # one person is not a domain, and outlook.com is nobody's company
        note = compiler.recipient_note(rc, "Nina Roth <NINA@outlook.com>")
        self.assertIn('closes with "Обнимаю =)"', note)
        self.assertIn("(8 of 8)", note)


class Commands(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.old = os.getcwd()
        os.chdir(self.tmp)
        self.addCleanup(os.chdir, self.old)

    def test_outside_a_workspace(self):
        for cmd in ("ingest", "review", "pack"):
            code, text = run([cmd])
            self.assertEqual(code, 1, cmd)
            self.assertIn("Run the command inside your workspace folder", text)
        self.assertEqual(list(self.tmp.iterdir()), [])                             # nothing is left behind

    def test_a_first_run_with_the_config_not_filled_in_then_corrected(self):
        run(["init", "ws", "--owner", "Sam Rivers"])
        os.chdir("ws")
        cfg = Path("voiceforge.toml").read_text()
        self.assertIn('own_names = ["Sam Rivers"]', cfg)
        self.assertIn('name = "sam"', cfg)
        self.assertNotIn("Copy to voiceforge.toml", cfg)
        box = mbox(".", [(f"X-Gmail-Labels: Sent\nFrom: {OWN}\nTo: {OWN}\nSubject: note\nContent-Type: text/plain", "buy milk, renew the passport"),
                         (f"X-Gmail-Labels: Sent\nFrom: {OWN}\nTo: a@x.example\nSubject: s\nContent-Type: text/plain", "a real message to someone else")])
        code, text = run(["ingest", "--gmail", str(box)])
        self.assertIn("still has the placeholder address", text)
        self.assertIn("2 new records", text)
        Path("voiceforge.toml").write_text(cfg.replace("you@example.com", OWN))
        code, text = run(["ingest", "--gmail", str(box)])
        self.assertIn("1 records from an earlier ingest of the same files are no longer read and were removed", text)
        self.assertNotIn("buy milk", Path("data/records.jsonl").read_text())
        self.assertEqual(run(["ingest"])[0], 2)

    def test_review_says_what_it_did_not_understand(self):
        recs = [Record(id="a", source="text", register="post", ts="", text="one two three")]
        Path("review.tsv").write_text("keep\tid\nja\ta\nmaybe\ta\n", encoding="utf-8")
        self.assertEqual(pipeline.apply_review(recs, "review.tsv"), 1)
        self.assertTrue(recs[0].keep)
        self.assertEqual(pipeline.IGNORED, ["line 3: 'maybe'"])

    def test_learn_reads_what_people_paste(self):
        inbox = Path("in.jsonl")
        inbox.write_text('Here is the line: {"register": "email", "lang": "en", "draft": "a b", "final": "a"}\n```json\n{\n  "register": "email",\n  "lang": "en",\n'
                         '  "draft": "c d",\n  "final": "c"\n}\n```\nnot json at all\n', encoding="utf-8")
        bad = []
        rows = learn._load(inbox, bad)
        self.assertEqual([r["draft"] for r in rows], ["a b", "c d"])
        self.assertEqual(bad, ["in.jsonl line 10: not json at all"])
        Path("inbox").mkdir()
        self.assertIn(Path("inbox") / "sam.jsonl", learn.inbox_paths("sam"))        # the workspace inbox is read without an environment variable

    def test_keys_do_not_travel_over_plain_http(self):
        with self.assertRaises(SystemExit) as e:
            llm._key({"name": "m", "base_url": "http://api.example.com/v1", "key_env": "X"})
        self.assertIn("plain http", str(e.exception))
        os.environ["VF_TEST_KEY"] = "k"
        self.assertEqual(llm._key({"name": "m", "base_url": "http://localhost:11434/v1", "key_env": "VF_TEST_KEY"}), "k")


if __name__ == "__main__":
    unittest.main()


class ThreeUsers(unittest.TestCase):
    """The simulated users' whole exports, read back and compared with what each of them typed, text for text."""

    @classmethod
    def setUpClass(cls):
        import shutil
        import subprocess
        import sys
        if not shutil.which("git"):
            raise unittest.SkipTest("git is needed to build the simulated clone")
        cls.tmp = tempfile.TemporaryDirectory()
        subprocess.run([sys.executable, str(Path(__file__).parent / "simulated" / "gen.py"), cls.tmp.name], check=True, capture_output=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def user(self, key):
        from collections import Counter
        root = Path(self.tmp.name) / key
        who, e = json.loads((root / "persona.json").read_text()), root / "exports"
        emails, names = who["own_emails"], who["own_names"]
        recs = [r for f in sorted(e.glob("*.mbox")) for r in adapters.gmail_mbox(f, emails)]
        recs += [r for f in sorted(e.glob("claude/conversations*.json")) + sorted(e.glob("chatgpt/conversations*.json")) for r in adapters.chat_export(f)]
        recs += [r for f in sorted(e.glob("*LinkedIn*.zip")) + ([e / "linkedin"] if (e / "linkedin").is_dir() else []) for r in adapters.linkedin(f, names)]
        recs += [r for f in sorted(e.glob("telegram/**/result.json")) for r in adapters.telegram(f, names)]
        recs += [r for f in sorted(e.glob("twitter-*.zip")) for r in adapters.x_archive(f)]
        recs += [r for f in sorted(e.glob("code/*")) + sorted(e.glob("github/*.jsonl")) for r in adapters.github(f, emails, names)]
        if (e / "posts").is_dir():
            recs += list(adapters.text_files(f"post={e / 'posts'}"))
        truth = json.loads((root / "truth.json").read_text())
        norm = lambda t: "\n".join(" ".join(ln.split()) for ln in t.strip().split("\n"))
        got, want = Counter(), Counter()
        for r in recs:
            if "ai:coauthored" not in r.flags and not (r.source == "claude" and "pasted" in r.flags):
                got[(r.source, r.register, norm(r.text))] += 1
        for t in truth["own"]:
            if t["text"] is not None:
                want[(t["source"], t["register"], norm(t["text"]))] += 1
        kept = [r for r in recs if "ai:coauthored" not in r.flags]
        leaks = [n for n in truth["never"] for r in kept if norm(n) in norm(r.text)]
        return got, want, leaks

    def check(self, key, skip=()):
        got, want, leaks = self.user(key)
        missing = [k for k in (want - got) if k[0] not in skip]
        extra = [k for k in (got - want) if k[0] not in skip]
        self.assertEqual(missing[:3], [], f"{key}: typed by the user and not read")
        self.assertEqual(extra[:3], [], f"{key}: read, and not what the user typed")
        self.assertEqual(leaks[:3], [], f"{key}: other people's text in the corpus")

    def test_dmitry_whole_mailbox_russian_interface(self):
        self.check("dmitry")

    def test_lena_german_interface(self):
        self.check("lena")

    def test_maya_engineer(self):
        self.check("maya", skip=("github",))      # commits under the web editor's noreply address need the config, see the note test above
