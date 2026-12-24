import json
import os
import sys
import tempfile
import unittest
from email.message import EmailMessage
from pathlib import Path
from unittest import mock

from tests.make_fixtures import NAME, OWN, build
from voiceforge import adapters, cli, compile as compiler, desk, mcp, pipeline, workspace
from voiceforge.records import Record, hash_id

STUB = Path(__file__).with_name("stub_model.py")
ROOT = Path(__file__).parent.parent


def mail(sender, subject, body, mid):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"], m["Message-ID"] = sender, OWN, subject, mid
    m.set_content(body)
    return m.as_bytes()


class FakeIMAP:
    """Stands in for imaplib.IMAP4_SSL. Records every command so the tests can see what the desk did to the mailbox."""
    log: list = []
    inbox = [
        mail("Tom <tom@valley.io>", "documents", "Hi Sam,\n\nCould you confirm you got the documents?\n\nTom", "<1@valley.io>"),
        mail("Anna <anna@shop.nl>", "rate", "Hi Sam, what is your rate for March?", "<2@shop.nl>"),
        mail("Tom <tom@valley.io>", "REDRAFT please", "Please answer this one, REDRAFT.", "<3@valley.io>"),
        mail("Bank <bank@gpb.ru>", "заявка", "Добрый день! Ваше обращение принято, ждем документы от вас.", "<4@gpb.ru>"),
        mail("GitHub <noreply@github.com>", "[repo] new issue", "A notification that must be skipped.", "<5@github.com>"),
        mail(f"{NAME} <{OWN}>", "note", "my own mail must be skipped", "<6@example.com>"),
    ]

    def __init__(self, host, port, ssl_context=None):
        FakeIMAP.verified = ssl_context is not None and ssl_context.verify_mode.name == "CERT_REQUIRED"
        FakeIMAP.log.append(("connect", host, port))

    def login(self, user, password):
        FakeIMAP.log.append(("login", user, len(password)))

    def select(self, folder, readonly=False):
        FakeIMAP.log.append(("select", folder, readonly))
        return "OK", [b"6"]

    def search(self, charset, *criteria):
        FakeIMAP.log.append(("search", criteria))
        return "OK", [b"1 2 3 4 5 6"]

    def fetch(self, num, what):
        FakeIMAP.log.append(("fetch", what))
        return "OK", [(b"x", FakeIMAP.inbox[int(num) - 1]), b")"]

    def list(self):
        return "OK", [b'(\\HasNoChildren) "/" "INBOX"', b'(\\HasNoChildren \\Drafts) "/" "[Gmail]/Concepten"']

    def append(self, folder, flags, when, raw):
        FakeIMAP.log.append(("append", folder, flags, raw))
        return "OK", []

    def logout(self):
        FakeIMAP.log.append(("logout",))


class DeskTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        r = cls.root = Path(cls.tmp.name)
        build(r)
        with (r / "voiceforge.toml").open("a", encoding="utf-8") as fh:
            fh.write(f'\n[models.stub]\nprovider = "command"\ncommand = [{json.dumps(sys.executable)}, {json.dumps(str(STUB))}, "{{system_file}}"]\nparallel = 8\n'
                     '\n[desk.mailboxes.personal]\nuser = "sam@example.com"\npassword_env = "VF_TEST_IMAP"\n')
        cls.cfg, cls.pack = ["--config", str(r / "voiceforge.toml")], r / "packs/sam"
        base = [*cls.cfg, "--records", str(r / "data/records.jsonl")]
        assert cli.main(["ingest", *base, "--gmail", str(r / "takeout.mbox"), "--telegram", str(r / "telegram.json"), "--x", str(r / "x")]) == 0
        assert cli.main(["review", *base, "--out", str(r / "review.tsv")]) == 0
        assert cli.main(["pack", *base, "--out", str(cls.pack)]) == 0

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_queue_file_to_page(self):
        queue = self.root / "queue.jsonl"
        rows = [{"text": "Hi Sam, could you confirm you got the documents?", "sender": "Tom", "subject": "documents", "recipient": "tom@valley.io"},
                {"text": "Hi Sam, what is your rate for March?", "sender": "Anna", "subject": "rate"},
                {"text": "Hi Sam, what is your rate for March?", "sender": "Anna", "subject": "rate, with a note", "note": "900 a day, fine for March"},
                {"text": "ок, когда пришлешь?", "register": "dm"}, {"text": "a fax", "register": "fax"}, {"text": "   "}]
        queue.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in rows), encoding="utf-8")
        out = self.root / "desk1"
        self.assertEqual(cli.main(["desk", *self.cfg, "--pack", str(self.pack), "--model", "stub", "--queue", str(queue), "--out", str(out)]), 0)
        run = next(out.iterdir())
        res = [json.loads(x) for x in (run / "drafts.jsonl").read_text(encoding="utf-8").splitlines()]
        by = {r.get("subject") or r["register"]: r for r in res}
        self.assertEqual(len(res), 5)                                            # the empty row is dropped
        self.assertTrue(by["documents"]["draft"].startswith("Hi Tom,"))
        self.assertEqual((by["documents"]["hard"], by["documents"]["lang"]), ([], "en"))
        self.assertEqual((by["rate"]["draft"], by["rate"]["question"]), ("", "what day rate should i quote?"))   # no guess without the author
        self.assertIn("900 a day", by["rate, with a note"]["draft"])            # the author's note unlocks the draft
        self.assertEqual(by["dm"]["lang"], "ru")
        self.assertIn("no fax.", by["fax"]["skipped"])
        page = (run / "index.html").read_text(encoding="utf-8")
        self.assertEqual(page.count("<section>"), 5)
        for needle in ("Needs you first: what day rate should i quote?", "Copy feedback line", "Nothing on this page sends anything", "Hi Tom,"):
            self.assertIn(needle, page)
        self.assertNotIn("http", page.replace("http-equiv", ""))                # the page loads nothing from the network
        self.assertFalse(list(run.glob("*.jobs.jsonl")))
        hostile = desk.page([{"id": "x", "register": "email", "lang": "en", "text": "<script>alert(1)</script>", "subject": "<b>s</b>", "draft": "</textarea><script>x</script>",
                              "hard": [], "soft": []}], {"owner": "Sam"})
        self.assertNotIn("<script>alert(1)</script>", hostile)                  # mail content cannot inject markup into the page
        self.assertNotIn("</textarea><script>x", hostile)

    def test_mailbox_fetch_redraft_and_save(self):
        FakeIMAP.log.clear()
        out = self.root / "desk2"
        args = ["desk", *self.cfg, "--pack", str(self.pack), "--model", "stub", "--mailbox", "personal", "--out", str(out)]
        with mock.patch.object(desk.imaplib, "IMAP4_SSL", FakeIMAP):
            with self.assertRaises(SystemExit):                                  # no password in the environment
                cli.main(args)
            with mock.patch.dict(os.environ, {"VF_TEST_IMAP": "app-password"}):
                self.assertEqual(cli.main(args), 0)
                kinds = [x[0] for x in FakeIMAP.log]
                self.assertNotIn("append", kinds)                                # without --save-drafts the mailbox is only read
                self.assertIn(("select", "INBOX", True), FakeIMAP.log)          # opened read-only
                self.assertTrue(all(x[1] == "(BODY.PEEK[])" for x in FakeIMAP.log if x[0] == "fetch"))   # nothing is marked as read
                self.assertIn("X-GM-RAW", next(x for x in FakeIMAP.log if x[0] == "search")[1])
                res = [json.loads(x) for x in (next(out.iterdir()) / "drafts.jsonl").read_text(encoding="utf-8").splitlines()]
                self.assertEqual([r["subject"] for r in res], ["documents", "rate", "REDRAFT please", "заявка"])   # the notification and own mail are out
                redo = res[2]
                self.assertEqual((redo["redrafted"], redo["hard"]), (True, []))  # the first draft failed the check, the second passed
                self.assertTrue(res[3]["draft"].startswith("Добрый день!"))
                self.assertEqual(res[0]["recipient"], "tom@valley.io")
                FakeIMAP.log.clear()
                self.assertEqual(cli.main([*args, "--save-drafts", "--out", str(self.root / "desk3")]), 0)
        saved = [x for x in FakeIMAP.log if x[0] == "append"]
        self.assertEqual(len(saved), 3)                                          # the open question is not saved as a draft
        self.assertTrue(all(x[1] == '"[Gmail]/Concepten"' and x[2] == "\\Draft" for x in saved))   # the Drafts folder is found by its flag, whatever its name
        first = saved[0][3].decode("utf-8")
        for needle in ("To: tom@valley.io", "Subject: Re: documents", "In-Reply-To: <1@valley.io>", "References: <1@valley.io>", "Hi Tom,"):
            self.assertIn(needle, first)
        self.assertFalse(any("smtp" in str(x).lower() or "send" in str(x[0]).lower() for x in FakeIMAP.log))

    def test_recipient_forms(self):
        recs = [Record(id=str(n), source="gmail", register="email", ts="2025-01-01", text=f"Hey,\n\nsee you {n}\n\nCheers,\nSam", to=hash_id("mila@studio.org"), to_kind="studio.org")
                for n in range(4)]
        recs += [Record(id=f"b{n}", source="gmail", register="email", ts="2025-01-01", text=f"Hi Tom,\n\nnoted {n}.\n\nKind Regards,\nSam Rivers", to=hash_id(f"p{n}@corp.com"), to_kind="corp.com")
                 for n in range(9)]
        rc = pipeline.recipients(recs)
        self.assertEqual(rc["usual"], {"opener": "Hi {name},", "signoff": "Kind Regards, / Sam Rivers"})     # the sign-off keeps its name line
        self.assertEqual(rc["people"][hash_id("mila@studio.org")], {"n": 4, "opener": "Hey,", "opener_n": 4, "signoff": "Cheers, / Sam", "signoff_n": 4})
        self.assertNotIn("corp.com", rc["kinds"])                                # the usual forms are not repeated per kind
        self.assertNotIn("mila", json.dumps(rc))                                 # no address is stored
        note = compiler.recipient_note(rc, " Mila@Studio.org ")
        self.assertIn('opens with "Hey," (4 of 4) and closes with "Cheers, / Sam"', note)
        self.assertEqual(compiler.recipient_note(rc, "Mila <mila@studio.org>"), note)             # a name in front of the address is fine
        self.assertEqual(compiler.recipient_note(rc, "nobody@nowhere.io"), "")
        stored = json.loads((self.pack / "registers/email.en/recipients.json").read_text(encoding="utf-8"))
        self.assertTrue(stored["people"])
        pack = compiler.load_pack(self.pack)
        reg = next(r for r in pack["registers"] if (r["register"], r["lang"]) == ("email", "en"))
        self.assertIn("To this recipient", mcp.context(pack, reg, "documents", "anna@shop.nl"))
        self.assertNotIn("To this recipient", mcp.context(pack, reg, "documents", ""))

    def test_small_things(self):
        review = (self.root / "review.tsv").read_text(encoding="utf-8").splitlines()
        self.assertEqual(review[0].split("\t")[4], "provenance")
        kinds = {ln.split("\t")[4] for ln in review[1:]}
        self.assertEqual(kinds, {"typed", "AI-drafted", "unknown"})
        (self.root / "x/data/note-tweet.js").write_text('window.YTD.note_tweet.part0 = ' + json.dumps([{"noteTweet": {"noteTweetId": "9", "createdAt": "2025-10-10T10:00:00.000Z",
                                                        "core": {"text": "a long post typed in the long post editor, well past the usual limit"}}}]), encoding="utf-8")
        notes = [r for r in adapters.x_archive(self.root / "x") if r.id == hash_id("x-note", "9")]
        self.assertEqual((notes[0].register, notes[0].ts), ("post", "2025-10-10T10:00:00"))
        ws = self.root / "ws"
        self.assertEqual(cli.main(["init", str(ws), "--owner", "Sam Rivers"]), 0)
        self.assertIn('owner = "Sam Rivers"', (ws / "voiceforge.toml").read_text(encoding="utf-8"))
        ignore = (ws / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("/exports/", ignore)
        self.assertNotIn("/packs/\n", ignore)                                    # the workspace keeps packs under version control
        self.assertTrue((ws / "inbox").is_dir() and (ws / ".git").exists())
        self.assertEqual(workspace.init(ws), [])                                 # a second run changes nothing
        self.assertEqual((ROOT / "voiceforge.example.toml").read_text(encoding="utf-8"), (ROOT / "voiceforge/data/voiceforge.example.toml").read_text(encoding="utf-8"))
        licence = (ROOT / "LICENSE").read_text(encoding="utf-8")
        self.assertTrue(licence.startswith("MIT License") and "Andrew Skurlatov" in licence)


if __name__ == "__main__":
    unittest.main()
