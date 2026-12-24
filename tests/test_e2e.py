"""Regression tests for what the end-to-end rounds found. See docs/E2E.md."""
import contextlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.make_fixtures import build
from voiceforge import adapters, cli, compile as compiler, contrast, desk, evaluate, llm

ROOT = Path(__file__).parent.parent


def run(argv):
    """Exit code and everything printed, with no exception allowed to escape except SystemExit."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = cli.main(argv)
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else 1
            err.write(str(e.code))
    return code, out.getvalue() + err.getvalue()


class EndToEndFindings(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        build(cls.root)
        cls.cfg = ["--config", str(cls.root / "voiceforge.toml")]
        cls.records = ["--records", str(cls.root / "data/records.jsonl")]
        assert cli.main(["ingest", *cls.cfg, *cls.records, "--gmail", str(cls.root / "takeout.mbox")]) == 0
        cls.pack = cls.root / "packs/sam"
        assert cli.main(["pack", *cls.cfg, *cls.records, "--out", str(cls.pack)]) == 0

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_hard_mailbox(self):
        """Round 2: encodings, HTML bodies, quotes, forwards, attachments, answers between quoted lines."""
        box = self.root / "hard.mbox"
        subprocess.run([sys.executable, str(ROOT / "tests/hard_mail.py"), str(box)], check=True, capture_output=True)
        by = {r.subject: r for r in adapters.gmail_mbox(box, ["andy@example.com"])}
        self.assertEqual(len(by), 14)
        self.assertEqual(by["Re: call"].text, "Sure, works for me.")
        self.assertEqual(by["Re: contract"].reply_to, "please send the contract")              # the quote of an HTML-only mail is kept
        self.assertTrue(by["Re: contract"].text.endswith("Kind Regards,\nAndy Test"))
        self.assertTrue(by["Re: заявка"].text.startswith("Добрый день!"))                      # koi8-r, base64
        self.assertEqual(by["Re: ok"].text, "Спасибо, получил.")                                # windows-1251, quoted-printable
        self.assertEqual(by["RE: go?"].text, "Yes please go ahead")                             # Outlook header and phone signature removed
        self.assertEqual(by["Fwd: offer"].text, "fyi, see below")
        self.assertTrue(by["status"].text.startswith("From my side all good."))                 # a typed line that starts with "From "
        self.assertEqual((by["Re: plan"].text, by["Re: plan"].reply_to), ("Yes.\nStill 5k.", "Can you do Monday?\nAnd the budget?"))
        self.assertEqual(by["Re: bellen"].text, "Prima, tot morgen!")
        self.assertEqual(by["odd"].ts, "")                                                      # a broken date does not lose the message
        text = " ".join(r.text for r in by.values())
        for stranger in ("I am Kim", "a draft never sent", "hangouts chat line", "Our offer is 10k", "Should we go ahead"):
            self.assertNotIn(stranger, text)

    def test_skill_header_is_valid_yaml(self):
        """Round 6: a description with a colon must be quoted, or strict parsers reject the skill."""
        files = compiler.render(compiler.load_pack(self.pack))
        for text in (files["claude"]["voice-sam/SKILL.md"], files["grok-bot"]["SKILL.md"], files["instructions"]["cursor-rule.mdc"]):
            header = text.split("---")[1]
            desc = re.search(r"^description: (.+)$", header, re.M).group(1)
            self.assertTrue(desc.startswith('"') and isinstance(json.loads(desc), str))
        pack = compiler.load_pack(self.pack)
        pack["owner"] = 'Zoë O"Neil: the 2nd #1'
        desc = re.search(r"^description: (.+)$", compiler._frontmatter(pack), re.M).group(1)
        self.assertIn('Zoë O"Neil: the 2nd #1', json.loads(desc))
        try:
            import yaml
        except ImportError:
            return
        self.assertEqual(sorted(yaml.safe_load(compiler._frontmatter(pack).split("---")[1])), ["description", "name"])

    def test_bad_input_gives_a_message_not_a_traceback(self):
        """Round 7."""
        r = self.root
        (r / "broken.json").write_text("{broken", encoding="utf-8")
        (r / "weird.json").write_text('{"not": "an export"}', encoding="utf-8")
        (r / "bad.toml").write_text("not = [valid", encoding="utf-8")
        (r / "emptydir").mkdir(exist_ok=True)
        (r / "inbox.jsonl").write_text('{"draft":"a b c","final":"a b","register":"email","lang":"en"}\nnot json\n[1]\n', encoding="utf-8")
        rec = ["--records", str(r / "scratch.jsonl")]
        cases = [
            (["ingest", *self.cfg, *rec, "--gmail", str(r / "nope.mbox")], 1, "no such file or folder"),
            (["ingest", *self.cfg, *rec, "--chats", str(r / "broken.json")], 1, "not valid JSON"),
            (["ingest", *self.cfg, *rec, "--github", str(r / "broken.json")], 1, "not valid JSON"),
            (["ingest", *self.cfg, *rec, "--linkedin", str(r / "weird.json")], 1, "not a zip file"),
            (["ingest", *self.cfg, *rec, "--text", f"post={r / 'missing'}"], 1, "no such file or folder"),
            (["ingest", *self.cfg, *rec, "--chats", str(r / "weird.json")], 0, "0 records read. Nothing in it was recognised"),
            (["ingest", "--config", str(r / "bad.toml"), *rec, "--gmail", str(r / "takeout.mbox")], 1, "not valid TOML"),
            (["compile", "--pack", str(r / "emptydir")], 1, "no voice pack at"),
            (["eval", *self.cfg, "--pack", str(r / "emptydir"), "--model", "manual"], 1, "no voice pack at"),
            (["check", "--pack", str(self.pack), "--register", "email", str(r / "missing.txt")], 1, "no such file or folder"),
            (["lens", "compile", "--lens", str(r / "emptydir")], 1, "no lens at"),
            (["markers", "--file", str(r / "broken.json")], 1, "not valid JSON"),
            (["contrast", *self.cfg, "--pack", str(self.pack), "--model", "ghost"], 1, "no [models.ghost]"),
        ]
        for argv, code, needle in cases:
            got, text = run(argv)
            self.assertEqual(got, code, argv)
            self.assertIn(needle, text, argv)
        self.assertFalse((r / "nope.mbox").exists())                                            # a missing mailbox is not created
        copy = r / "packs/learn"
        shutil.copytree(self.pack, copy)
        got, text = run(["learn", *self.cfg, "--pack", str(copy), "--inbox", str(r / "inbox.jsonl")])
        self.assertEqual(got, 0)
        self.assertIn("1 new pairs", text)
        self.assertIn("2 inbox lines are not a JSON object and were skipped", text)
        self.assertIn("inbox.jsonl line 2: not json", text)                                      # the skipped lines are shown

    def test_model_answers(self):
        """Round 4: what a real model sends back is not always the bare form asked for."""
        expect = {"B": "B", "A.": "A", "**B**": "B", "I think the answer is A": "A", "Answer: b": "B", "B, because A is too formal": "B",
                  "Text A sounds like an AI, so the person wrote B.": None, "A is the AI one": None, "The second one": None, "": None}
        self.assertEqual({k: evaluate.pick(k) for k in expect}, expect)
        self.assertEqual((contrast.a("email"), contrast.a("post")), ("an email", "a post"))
        self.assertIn("You will see an email written in", contrast.brief_prompt({"text": "x", "reply_to": ""}, "email", "en"))
        same = {"name": "c", "provider": "command", "command": ["sh", "-c", "cat >/dev/null; echo 'Authentication error: not signed in'"]}
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(RuntimeError) as ctx:                                        # a program that fails but exits cleanly
                llm.run([llm.job(str(n), f"prompt {n}") for n in range(4)], same, d, "s", quiet=True)
            self.assertIn("every call returned the same text", str(ctx.exception))
            self.assertEqual(llm._load(Path(d) / "s.responses.jsonl"), [])                      # and nothing of it is kept for the next run
            letter = dict(same, command=["sh", "-c", "cat >/dev/null; echo B"])
            self.assertEqual(set(llm.run([llm.job(str(n), f"prompt {n}") for n in range(4)], letter, d, "j", quiet=True).values()), {"B"})   # short answers may repeat

    def test_desk_run_resumes_in_one_folder(self):
        """Round 4: a desk run that waits for answers must find them again."""
        items = [{"id": "m1", "text": "Hi Sam, did the contract reach you?", "sender": "Tom", "subject": "contract"}]
        out = self.root / "desk"
        with self.assertRaises(llm.Pending) as first:
            desk.run(self.pack, {}, "manual", [dict(i) for i in items], out)
        first.exception.responses.write_text(json.dumps({"id": "m1", "output": "question: did it arrive on your side?"}) + "\n", encoding="utf-8")
        res = desk.run(self.pack, {}, "manual", [dict(i) for i in items], out)
        self.assertEqual((res["questions"], len(list(out.iterdir()))), (1, 1))
        self.assertEqual(res["results"][0]["question"], "did it arrive on your side?")

    def test_readme_commands_exist(self):
        """Round 10: every command and flag the README shows is one the program accepts."""
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        helps = {}
        for line in re.findall(r"^(?:\( )?voiceforge +([a-z]+)((?: +[^\n#|]*)?)", readme, re.M):
            sub, rest = line
            if sub not in helps:
                got, text = run([sub, "--help"])
                self.assertEqual(got, 0, f"README shows an unknown command: {sub}")
                helps[sub] = text
            for flag in re.findall(r"(?<![\w-])(--[a-z][a-z-]+)", rest):
                self.assertIn(flag, helps[sub], f"README shows {flag} for {sub}, which the program does not have")
        self.assertGreaterEqual(len(helps), 14)

    def test_python_311_syntax(self):
        """Round 1: the package must compile on the oldest Python it claims to support."""
        py = shutil.which("python3.11")
        if not py:
            self.skipTest("python3.11 is not installed")
        files = [str(f) for f in sorted((ROOT / "voiceforge").glob("*.py"))]
        res = subprocess.run([py, "-m", "py_compile", *files], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr[-400:])


if __name__ == "__main__":
    unittest.main()
