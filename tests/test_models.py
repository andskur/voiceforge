import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

from tests.make_fixtures import build
from voiceforge import cli, compile as compiler, llm, pipeline
from voiceforge.style import Scorer

STUB = Path(__file__).with_name("stub_model.py")


class _Handler(BaseHTTPRequestHandler):
    seen: list = []
    flaky = {"left": 1}

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        _Handler.seen.append((self.path, dict(self.headers), body))
        if self.path == "/v1/messages":
            if _Handler.flaky["left"]:
                _Handler.flaky["left"] -= 1
                return self._send(429, {"error": "slow down"}, {"retry-after": "0"})
            ok = self.headers["x-api-key"] == "k1" and self.headers["anthropic-version"] and body["max_tokens"] > 0
            return self._send(200 if ok else 401, {"content": [{"type": "text", "text": "```\nfrom anthropic: " + body.get("system", "") + "\n```"}]})
        if self.path == "/v1/chat/completions":
            ok = self.headers["authorization"] == "Bearer k2"
            roles = [x["role"] for x in body["messages"]]
            return self._send(200 if ok else 401, {"choices": [{"message": {"content": "from chat: " + ",".join(roles)}}]})
        if self.path == "/v1/responses":
            return self._send(200, {"output": [{"type": "reasoning"}, {"type": "message", "content": [{"type": "output_text", "text": "from responses"}]}]})
        return self._send(400, {"error": "no such path"})

    def _send(self, code, obj, headers=None):
        data = json.dumps(obj).encode()
        self.send_response(code)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class ProvidersTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), _Handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        cls.env = mock.patch.dict(os.environ, {"VF_K1": "k1", "VF_K2": "k2"})
        cls.env.start()

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()
        cls.server.shutdown()
        cls.server.server_close()

    def test_anthropic_retries_and_strips_fence(self):
        m = {"name": "a", "provider": "anthropic", "model": "x", "key_env": "VF_K1", "base_url": self.base}
        self.assertEqual(llm.call(m, "SYS", "hello"), "from anthropic: SYS")

    def test_openai_compatible(self):
        m = {"name": "o", "provider": "openai", "model": "x", "key_env": "VF_K2", "base_url": self.base + "/v1"}
        self.assertEqual(llm.call(m, "SYS", "hello"), "from chat: system,user")
        self.assertEqual(llm.call(m, "", "hello"), "from chat: user")
        self.assertEqual(llm.call(dict(m, provider="responses"), "SYS", "hello"), "from responses")

    def test_errors(self):
        with self.assertRaises(SystemExit):
            llm.call({"name": "o", "provider": "openai", "model": "x", "key_env": "VF_MISSING", "base_url": self.base}, "", "x")
        with self.assertRaises(RuntimeError):
            llm.call({"name": "o", "provider": "openai", "model": "x", "key_env": "VF_K2", "base_url": self.base + "/nowhere"}, "", "x")
        with self.assertRaises(SystemExit):
            llm.model({"models": {}}, "ghost")

    def test_key_never_written(self):
        m = {"name": "o", "provider": "openai", "model": "x", "key_env": "VF_K2", "base_url": self.base + "/v1"}
        with tempfile.TemporaryDirectory() as d:
            jobs = [llm.job("a", "one"), llm.job("b", "two", "SYS")]
            before = len(_Handler.seen)
            self.assertEqual(set(llm.run(jobs, m, d, "s", quiet=True)), {"a", "b"})
            self.assertEqual(len(_Handler.seen) - before, 2)
            llm.run(jobs, m, d, "s", quiet=True)                       # everything is on disk: no new calls
            self.assertEqual(len(_Handler.seen) - before, 2)
            llm.run(jobs + [llm.job("c", "three")], m, d, "s", quiet=True)
            self.assertEqual(len(_Handler.seen) - before, 3)
            llm.run([llm.job("a", "one, changed")], m, d, "s", quiet=True)   # a changed prompt is asked again
            self.assertEqual(len(_Handler.seen) - before, 4)
            self.assertFalse(any("k2" in p.read_text() for p in Path(d).iterdir()))

    def test_command_and_manual(self):
        echo = [sys.executable, "-c", "import sys; print(sys.stdin.read())"]
        m = {"name": "c", "provider": "command", "command": echo}
        self.assertEqual(llm.call(m, "SYS", "ask"), "SYS\n\n---\n\nask")
        self.assertEqual(llm.call(m, "", "ask"), "ask")
        with tempfile.TemporaryDirectory() as d:
            jobs = [llm.job("a", "one"), llm.job("b", "two")]
            with self.assertRaises(llm.Pending) as ctx:
                llm.run(jobs, llm.model({}, "manual"), d, "s")
            self.assertEqual(ctx.exception.n, 2)
            ctx.exception.responses.write_text('{"id": "a", "output": "first"}\n', encoding="utf-8")
            with self.assertRaises(llm.Pending) as ctx:
                llm.run(jobs, llm.model({}, "manual"), d, "s")
            self.assertEqual([json.loads(x)["id"] for x in ctx.exception.jobs.read_text().splitlines()], ["b"])
            with ctx.exception.responses.open("a") as fh:
                fh.write('{"id": "b", "output": "second"}\n')
            self.assertEqual(llm.run(jobs, llm.model({}, "manual"), d, "s"), {"a": "first", "b": "second"})


class ContrastEvalTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        r = cls.root = Path(cls.tmp.name)
        build(r)
        with (r / "voiceforge.toml").open("a", encoding="utf-8") as fh:
            fh.write(f'\n[models.stub]\nprovider = "command"\ncommand = [{json.dumps(sys.executable)}, {json.dumps(str(STUB))}, "{{system_file}}"]\nfamily = "grok"\nparallel = 8\n')
        cls.cfg, cls.pack, cls.out = ["--config", str(r / "voiceforge.toml")], r / "packs/sam", r / "out"
        base = [*cls.cfg, "--records", str(r / "data/records.jsonl")]
        assert cli.main(["ingest", *base, "--gmail", str(r / "takeout.mbox"), "--chats", str(r / "claude.json"), "--chats", str(r / "chatgpt.json"),
                         "--linkedin", str(r / "linkedin"), "--telegram", str(r / "telegram.json")]) == 0
        assert cli.main(["pack", *base, "--out", str(cls.pack)]) == 0
        cls.bare = r / "packs/bare"
        shutil.copytree(cls.pack, cls.bare)                              # a copy with no model output yet
        assert cli.main(["contrast", *cls.cfg, "--pack", str(cls.pack), "--model", "stub"]) == 0
        assert cli.main(["compile", "--pack", str(cls.pack), "--out", str(cls.out)]) == 0
        assert cli.main(["eval", *cls.cfg, "--pack", str(cls.pack), "--model", "stub", "--targets", "grok-bot,claude", "--judge", "stub", "--run", "first"]) == 0
        cls.res = json.loads((cls.pack / "eval/first/results.json").read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def _rows(self, rel):
        return [json.loads(x) for x in (self.pack / rel).read_text(encoding="utf-8").splitlines()]

    def test_contrast_pairs(self):
        rows = self._rows("registers/email.en/contrast.jsonl")
        self.assertEqual(len(rows), 4)
        bank = {r["id"] for r in self._rows("registers/email.en/examples.jsonl")}
        held = {r["id"] for r in self._rows("registers/email.en/heldout.jsonl")}
        self.assertTrue({r["id"] for r in rows} <= bank)
        self.assertFalse({r["id"] for r in rows} & held)
        t = rows[0]
        self.assertEqual(t["family"], "grok")
        self.assertIn("finds you well", t["default"])
        self.assertIn("stock_opener", t["default_markers"])
        self.assertTrue(t["why"].startswith("The author"))
        self.assertGreater(t["default_words"], t["real_words"])
        self.assertTrue(any(r["reply_to"] for r in rows))                 # replies come first
        ru = self._rows("registers/email.ru/contrast.jsonl")[0]
        self.assertIn("Надеюсь", ru["default"])
        self.assertNotIn("em_dash", ru["default_markers"])                # an em dash is ordinary punctuation in Russian

    def test_contrast_in_targets(self):
        grok = (self.out / "grok-bot/SKILL.md").read_text(encoding="utf-8")
        self.assertIn("Default draft. Do not write like this:", grok)
        self.assertLessEqual(len(grok), 31500)
        ref = (self.out / "claude/voice-sam/references/email.en.md").read_text(encoding="utf-8")
        self.assertEqual(ref.count("### Contrast "), 4)
        for t in self._rows("registers/email.en/contrast.jsonl"):
            self.assertEqual(ref.count(t["real"].strip()), 1)             # shown in its pair, not again as a plain example
        for h in self._rows("registers/email.en/heldout.jsonl"):
            self.assertNotIn(h["text"].strip(), ref)

    def test_family_preference_and_repack(self):
        work = self.root / "packs/fam"
        shutil.copytree(self.pack, work)
        path = work / "registers/email.en/contrast.jsonl"
        rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
        extra = dict(rows[0], family="claude", default="Dear Anna,\n\nCLAUDE DEFAULT TEXT\n\nBest,\nSam")
        ghost = dict(rows[0], id="not-in-the-bank", default="GHOST")
        path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows + [extra, ghost]), encoding="utf-8")
        files = compiler.render(compiler.load_pack(work))
        self.assertIn("CLAUDE DEFAULT TEXT", files["claude"]["voice-sam/references/email.en.md"])
        self.assertNotIn("CLAUDE DEFAULT TEXT", files["grok-bot"]["SKILL.md"])
        self.assertNotIn("GHOST", json.dumps(files))
        self.assertEqual(files["claude"]["voice-sam/references/email.en.md"].count("### Contrast "), 4)   # one pair per record

    def test_eval_numbers(self):
        arms = self.res["arms"]
        self.assertEqual(list(arms), ["real", "default", "grok-bot", "claude"])
        n = self.res["records"]
        self.assertGreaterEqual(n, 10)
        self.assertTrue(all(a["n"] == n for a in arms.values()))
        self.assertEqual(arms["default"]["hard_share"], 100)
        self.assertLess(arms["grok-bot"]["hard_share"], 30)
        self.assertGreater(arms["real"]["style"], arms["default"]["style"] + 0.1)
        self.assertGreater(arms["grok-bot"]["gap_closed"], 50)
        self.assertGreater(arms["default"]["length_ratio"], 2)
        self.assertLess(arms["grok-bot"]["length_ratio"], 1.5)
        self.assertEqual(arms["default"]["taken_for_author"], 0)          # the judge always spots the stock draft
        self.assertEqual(arms["default"]["judged"], n)
        self.assertIn("email.en", self.res["groups"])
        self.assertIn(["too long", n], [list(x) for x in self.res["failures"]["default"]])

    def test_eval_files(self):
        run = self.pack / "eval/first"
        report = (run / "results.md").read_text(encoding="utf-8")
        self.assertIn("| default, no voice material |", report)
        self.assertIn("| grok-bot |", report)
        self.assertNotIn("\u2014", report)
        key = json.loads((run / "blind-key.json").read_text(encoding="utf-8"))
        self.assertEqual(len(key), self.res["records"])
        self.assertEqual((run / "blind.md").read_text(encoding="utf-8").count("## Pair "), len(key))
        drafts = self._rows("eval/first/drafts.jsonl")
        self.assertEqual({d["arm"] for d in drafts}, {"real", "default", "grok-bot", "claude"})
        jobs = self._rows("eval/first/draft.jobs.jsonl")
        self.assertTrue(all(j["system"] == "" for j in jobs if j["arm"] == "default"))
        self.assertTrue(all("Writing as Sam Rivers" in j["system"] for j in jobs if j["arm"] != "default"))
        held = [h["text"].strip() for g in (self.pack / "registers").iterdir() for h in
                [json.loads(x) for x in (g / "heldout.jsonl").read_text(encoding="utf-8").splitlines()]]
        self.assertFalse(any(h in j["system"] or h in j["prompt"] for j in jobs for h in held if len(h.split()) >= 8))

    def test_eval_resume_dry_run_and_installed(self):
        run = self.pack / "eval/first"
        before = (run / "draft.responses.jsonl").read_text(encoding="utf-8")
        args = ["eval", *self.cfg, "--pack", str(self.pack), "--model", "stub"]
        self.assertEqual(cli.main([*args, "--targets", "grok-bot,claude", "--judge", "stub", "--run", "first"]), 0)
        self.assertEqual((run / "draft.responses.jsonl").read_text(encoding="utf-8"), before)     # nothing asked twice
        self.assertEqual(cli.main([*args, "--targets", "generic", "--run", "dry", "--dry-run"]), 0)
        self.assertFalse((self.pack / "eval/dry").exists())
        self.assertEqual(cli.main([*args, "--targets", "installed", "--baseline-from", "first", "--run", "second"]), 0)
        res = json.loads((self.pack / "eval/second/results.json").read_text(encoding="utf-8"))
        self.assertEqual(list(res["arms"]), ["real", "default", "installed"])
        self.assertEqual(res["arms"]["default"]["n"], res["records"])
        jobs = self._rows("eval/second/draft.jobs.jsonl")
        self.assertTrue(all(j["arm"] == "installed" and j["system"] == "" and j["prompt"].startswith("Use your voice skill voice-sam") for j in jobs))
        with self.assertRaises(SystemExit):
            cli.main([*args, "--targets", "nonsense"])

    def test_manual_round_trip(self):
        args = ["contrast", *self.cfg, "--pack", str(self.bare), "--model", "manual", "--per-group", "1"]
        work = self.bare / "work/contrast/manual"
        for stage in ("brief", "draft", "explain"):
            self.assertEqual(cli.main(args), 3)                            # waits for answers
            jobs = [json.loads(x) for x in (work / f"{stage}.jobs.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertTrue(jobs)
            (work / f"{stage}.responses.jsonl").write_text("".join(json.dumps({"id": j["id"], "output": f"{stage} answer"}) + "\n" for j in jobs), encoding="utf-8")
        self.assertEqual(cli.main(args), 0)
        row = json.loads((self.bare / "registers/email.en/contrast.jsonl").read_text(encoding="utf-8").splitlines()[0])
        self.assertEqual((row["family"], row["default"], row["why"], row["brief"]), ("manual", "draft answer", "explain answer", "brief answer"))

    def test_leak_guard_and_style(self):
        from voiceforge import evaluate
        pack = compiler.load_pack(self.pack)
        reg = next(r for r in pack["registers"] if r["heldout"] and r["heldout"][0]["words"] >= 8)
        reg["examples"].append(reg["heldout"][0])
        items = evaluate._items(pack, 10)
        self.assertTrue(evaluate._leaks(pack, items, compiler.render(pack)))
        s = Scorer(["Hi Anna,\n\nGot it, thanks. Will check today.\n\nKind Regards,\nSam Rivers", "Hi Tom,\n\nYes, Tuesday works for me.\n\nKind Regards,\nSam Rivers"])
        mine = s.score("Hi Mila,\n\nThanks, will send it today.\n\nKind Regards,\nSam Rivers")
        stock = s.score("Dear Mila,\n\nI hope this email finds you well \u2014 I wanted to reach out regarding the documents.\n\nWarm regards,\nSam")
        self.assertGreater(mine, stock + 0.15)
        self.assertEqual(s.score(""), 0.0)


if __name__ == "__main__":
    unittest.main()
