import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from tests.make_fixtures import NAME, OWN, build
from voiceforge import adapters, cli, compile as compiler, embed, evaluate, learn, lens, markers, mcp
from voiceforge.retrieve import Bank

STUB = Path(__file__).with_name("stub_model.py")
DRAFT = ("Dear Anna,\n\nI hope this email finds you well! I wanted to confirm that Tuesday works perfectly for me. Please do not hesitate to send "
         "the invite at your earliest convenience.\n\nWarm regards,\nSam")
FINAL = "Hi Anna,\n\nYes, Tuesday works for me. Please send the invite.\n\nKind Regards,\nSam Rivers"


def git(repo, *args, **env):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, env={**os.environ, **env})


class RoadmapTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        r = cls.root = Path(cls.tmp.name)
        build(r)
        cls.inbox = r / "inbox" / "sam.jsonl"
        cls.env = mock.patch.dict(os.environ, {"VOICEFORGE_INBOX": str(r / "inbox")})
        cls.env.start()
        with (r / "voiceforge.toml").open("a", encoding="utf-8") as fh:
            fh.write(f'\n[models.stub]\nprovider = "command"\ncommand = [{json.dumps(sys.executable)}, {json.dumps(str(STUB))}, "{{system_file}}"]\nfamily = "grok"\nparallel = 8\n'
                     '\n[rules]\nalways = ["write dates as 3 March, never 03/03"]\nnever = ["the word synergy"]\nkeep = ["plz", "=)"]\n')
        repo = r / "repo"
        repo.mkdir()
        git(repo, "init", "-q")
        who = {"GIT_AUTHOR_NAME": NAME, "GIT_AUTHOR_EMAIL": OWN, "GIT_COMMITTER_NAME": NAME, "GIT_COMMITTER_EMAIL": OWN}
        msgs = [f"fix retry cap in sync worker ({n})\n\nretry was unbounded, now 5. logs the last error" for n in range(10)]
        msgs += ["add cache layer\n\nCo-Authored-By: Claude <noreply@anthropic.com>", "Merge branch main", "Bump deps"]
        for n, msg in enumerate(msgs):
            (repo / "f.txt").write_text(str(n))
            git(repo, "add", "-A")
            git(repo, "commit", "-q", "-m", msg, **who)
        (repo / "f.txt").write_text("other")
        git(repo, "commit", "-qam", "someone else's commit", GIT_AUTHOR_NAME="Other", GIT_AUTHOR_EMAIL="o@x.io", GIT_COMMITTER_NAME="Other", GIT_COMMITTER_EMAIL="o@x.io")
        cls.cfg, cls.pack, cls.out = ["--config", str(r / "voiceforge.toml")], r / "packs/sam", r / "out"
        base = [*cls.cfg, "--records", str(r / "data/records.jsonl")]
        assert cli.main(["ingest", *base, "--gmail", str(r / "takeout.mbox"), "--chats", str(r / "claude.json"), "--linkedin", str(r / "linkedin"),
                         "--telegram", str(r / "telegram.json"), "--x", str(r / "x"), "--github", str(repo), "--github", str(r / "github.jsonl"),
                         "--text", f"post={r / 'notes'}"]) == 0
        assert cli.main(["pack", *base, "--out", str(cls.pack)]) == 0
        assert cli.main(["contrast", *cls.cfg, "--pack", str(cls.pack), "--model", "stub", "--per-group", "2"]) == 0
        assert cli.main(["moves", *cls.cfg, "--pack", str(cls.pack), "--model", "stub"]) == 0
        for n in range(3):
            learn.log(cls.inbox, DRAFT.replace("Tuesday", ["Tuesday", "Friday", "Monday"][n]), FINAL.replace("Tuesday", ["Tuesday", "Friday", "Monday"][n]), "email", "en", "Can we meet?")
        learn.log(cls.inbox, FINAL, FINAL, "email", "en")                       # accepted as written
        learn.log(cls.inbox, "x y z", "x y", "fax", "en")                       # a register the pack does not have
        assert cli.main(["learn", *cls.cfg, "--pack", str(cls.pack)]) == 0
        assert cli.main(["compile", "--pack", str(cls.pack), "--out", str(cls.out)]) == 0
        cls.files = compiler.render(compiler.load_pack(cls.pack))

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()
        cls.tmp.cleanup()

    def test_new_sources(self):
        x = list(adapters.x_archive(self.root / "x"))
        self.assertEqual((sum(r.register == "xpost" for r in x), sum(r.register == "xreply" for r in x)), (14, 12))
        self.assertFalse(any("t.co" in r.text or r.text.startswith("@") or r.text.startswith("RT ") for r in x))
        self.assertTrue(x[0].ts.startswith("2025-10-01T20:19"))
        commits = list(adapters.github(self.root / "repo", [OWN], [NAME]))
        self.assertEqual(len(commits), 11)                                      # merge, bump and the other author are out
        ai = [c for c in commits if c.flags]
        self.assertEqual((len(ai), ai[0].flags, "Co-Authored" in ai[0].text), (1, ["ai:coauthored"], False))
        items = list(adapters.github(self.root / "github.jsonl", [], []))
        self.assertEqual(sorted({i.to_kind for i in items}), ["pr", "review"])
        self.assertEqual(len(items), 12)                                        # the bot is out
        notes = list(adapters.text_files(f"post={self.root / 'notes'}"))
        self.assertEqual([n.text for n in notes], ["first note typed by hand", "second note, also by hand", "third note"])
        groups = {(r["register"], r["lang"]) for r in compiler.load_pack(self.pack)["registers"]}
        self.assertTrue({("xpost", "en"), ("xreply", "en"), ("dev", "en")} <= groups)
        recs = [json.loads(x) for x in (self.root / "data/records.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertTrue(any(r["flags"] == ["ai:coauthored"] for r in recs))     # the flag survives annotate and sets the commit aside
        bank = (self.pack / "registers/dev.en/examples.jsonl").read_text(encoding="utf-8")
        self.assertNotIn("add cache layer", bank)

    def test_learning(self):
        L = json.loads((self.pack / "learned.json").read_text(encoding="utf-8"))["email.en"]
        self.assertEqual((L["pairs"], L["changed"]), (4, 3))
        rules = {r["rule"]: r["count"] for r in L["rules"]}
        self.assertEqual(rules["shortened"], 3)
        self.assertEqual(rules["removed: stock_opener"], 3)
        self.assertIn("greeting: Dear {name}, -> Hi {name},", rules)
        self.assertTrue(any("hope this email finds" in c["phrase"] or "finds you well" in c["phrase"] for c in L["cut"]))
        self.assertNotIn("fax.en", json.loads((self.pack / "learned.json").read_text(encoding="utf-8")))
        ref = self.files["claude"]["voice-sam/references/email.en.md"]
        self.assertIn("Learned from the author's edits (4 drafts logged, 3 changed):", ref)
        self.assertIn("The author cuts drafts down. Write shorter than feels complete. (3 of 3 edited drafts)", ref)
        self.assertEqual(ref.count("### Correction "), 3)
        self.assertIn("Earlier draft from this skill:", ref)
        bank = (self.pack / "registers/email.en/examples.jsonl").read_text(encoding="utf-8")
        self.assertNotIn("Yes, Friday works for me", bank)                      # an edited text never enters the bank
        self.assertTrue("### Correction 1" in self.files["grok-bot"]["SKILL.md"])   # corrections come before default pairs in the budget
        before = (self.pack / "edits.jsonl").read_text(encoding="utf-8")
        self.assertEqual(cli.main(["learn", *self.cfg, "--pack", str(self.pack)]), 0)
        self.assertEqual((self.pack / "edits.jsonl").read_text(encoding="utf-8"), before)   # the same inbox twice adds nothing
        self.assertGreater(learn.edit_share(DRAFT, FINAL), 0.4)
        self.assertEqual(learn.edit_share(FINAL, FINAL), 0)
        self.assertEqual(cli.main(["learn", *self.cfg, "--pack", str(self.pack), "--model", "stub"]), 0)   # a model explains each edit
        row = json.loads((self.pack / "registers/email.en/corrections.jsonl").read_text(encoding="utf-8").splitlines()[0])
        self.assertTrue(row["why"].startswith("The author skips the stock opener"))

    def test_moves_and_house_rules(self):
        moves = (self.pack / "registers/email.en/moves.md").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(moves), 2)                                         # the two lines with three real citations
        self.assertTrue(moves[0].startswith("- Declining:") and moves[0].endswith("(seen in 3 messages)"))
        skill = self.files["claude"]["voice-sam/SKILL.md"]
        self.assertIn("How the author makes common moves:", self.files["claude"]["voice-sam/references/email.en.md"])
        for needle in ("## House rules", "- Always: write dates as 3 March, never 03/03", "- Never: the word synergy", '"plz", "=)"', "## Learn", "- **Learn**:",
                       "python scripts/voice.py examples", "python scripts/voice.py log"):
            self.assertIn(needle, skill)
        grok = self.files["grok-bot"]["SKILL.md"]
        self.assertIn("Print one line of JSON", grok)
        self.assertNotIn("scripts/voice.py", grok)                              # a Bot cannot be told to run a script it does not have
        self.assertLessEqual(len(grok), 30000)                                  # the budget covers the whole file, header included

    def test_other_targets(self):
        card = self.files["card"]["card.md"]
        self.assertLessEqual(len(card), 1501)
        self.assertIn("Write as Sam Rivers.", card)
        self.assertIn("em dash", card)
        self.assertNotIn("@", card)
        self.assertEqual(card, self.files["chatgpt"]["custom-instructions.md"])
        project = self.files["chatgpt"]["project-instructions.md"]
        self.assertIn("Open the uploaded file voice-sam.md", project)
        self.assertNotIn("### Example", project)
        self.assertIn("### Example 1", self.files["chatgpt"]["knowledge/voice-sam.md"])
        block = self.files["instructions"]["AGENTS.md"]
        self.assertTrue(block.startswith("<!-- voiceforge:start voice-sam -->") and block.rstrip().endswith("<!-- voiceforge:end -->"))
        self.assertIn("commit messages, pull request descriptions", block)
        self.assertIn("use the skill `voice-sam`", block)
        self.assertTrue(self.files["instructions"]["cursor-rule.mdc"].startswith('---\ndescription: "Write as Sam Rivers"\nalwaysApply: true\n---'))
        msgs = json.loads(self.files["api"]["messages.json"])
        self.assertEqual([m["role"] for m in msgs["email.en"][:4]], ["user", "assistant", "user", "assistant"])
        self.assertTrue(any(m["content"].startswith("Reply to this email:") for m in msgs["email.en"]))
        self.assertNotIn("### Example", self.files["api"]["system.md"])
        pack = compiler.load_pack(self.pack)
        self.assertIn("Earlier turns", compiler.system_text(pack, "api", "email", "en", self.files))
        self.assertIn("### Example 1", compiler.system_text(pack, "chatgpt", "email", "en", self.files))
        for target in ("claude", "grok-bot", "generic", "chatgpt", "card", "instructions", "api"):
            self.assertTrue((self.out / target).is_dir(), target)

    def test_portable_build(self):
        out = self.root / "portable"
        self.assertEqual(cli.main(["compile", "--pack", str(self.pack), "--out", str(out), "--portable"]), 0)
        ref = (out / "claude/voice-sam/references/email.en.md").read_text(encoding="utf-8")
        examples = ref.split("Real messages (")[1]
        self.assertIn("Hi {name},", examples)
        self.assertNotIn("Hi Anna,", examples)
        self.assertNotIn("In reply to:", ref)                                   # other people's text is gone
        self.assertIn("Sam Rivers", examples)                                   # the owner's own name stays
        self.assertEqual(compiler.scrub("call me on +31 6 31 08 36 81 or mail a.b@x.io, see https://x.io/p ok. Ref 4417, met Jelena on Monday"),
                         "call me on {number} or mail {email}, see {link} ok. Ref {number}, met {name} on Monday")
        self.assertEqual(compiler.scrub("скинь ссылку плиз"), "скинь ссылку плиз")              # a short line is not a greeting
        self.assertEqual(compiler.scrub("Hello Jelena,\n\nok"), "Hello {name},\n\nok")
        data = json.loads((out / "claude/voice-sam/scripts/data/email.en.json").read_text(encoding="utf-8"))
        self.assertFalse(any(e["reply_to"] for e in data["examples"]))

    def test_skill_scripts_stand_alone(self):
        with zipfile.ZipFile(self.out / "claude/voice-sam.skill") as z:
            names = z.namelist()
            z.extractall(self.root / "unzipped")
        self.assertTrue({"voice-sam/SKILL.md", "voice-sam/scripts/voice.py", "voice-sam/scripts/vf/check.py", "voice-sam/scripts/vf/data/markers.json",
                         "voice-sam/scripts/data/email.en.json"} <= set(names))
        script = self.root / "unzipped/voice-sam/scripts/voice.py"
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"} | {"VOICEFORGE_INBOX": str(self.root / "inbox2")}
        run = lambda *a, stdin="": subprocess.run([sys.executable, str(script), *a], input=stdin, capture_output=True, text=True, env=env, cwd=self.root / "unzipped")
        res = run("examples", "--register", "email", "--lang", "en", "--situation", "did you sign the contract?", "-k", "3")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout.count("The author wrote:"), 3)
        self.assertIn("contract", res.stdout.split("--- 2 ---")[0])             # the closest message comes first
        good = run("check", "--register", "email", "--lang", "en", "-", stdin=FINAL)
        bad = run("check", "--register", "email", "--lang", "en", "-", stdin=DRAFT.replace("well!", "well \u2014"))
        self.assertEqual((good.returncode, bad.returncode), (0, 1))
        self.assertIn("em_dash", bad.stdout)
        (self.root / "d.txt").write_text(DRAFT)
        (self.root / "f.txt").write_text(FINAL)
        res = run("log", "--register", "email", "--draft-file", str(self.root / "d.txt"), "--final-file", str(self.root / "f.txt"))
        self.assertEqual(res.returncode, 0, res.stderr)
        row = json.loads((self.root / "inbox2/sam.jsonl").read_text(encoding="utf-8"))
        self.assertEqual((row["register"], row["final"]), ("email", FINAL))
        self.assertEqual(run("examples", "--register", "fax").returncode, 1)

    def test_install(self):
        proj = self.root / "proj"
        self.assertEqual(cli.main(["install", "--pack", str(self.pack), "--host", "cursor", "--host", "grok-build", "--project", str(proj),
                                   "--instructions", str(proj / "AGENTS.md")]), 0)
        self.assertTrue((proj / ".cursor/skills/voice-sam/SKILL.md").exists())
        self.assertTrue((proj / ".grok/skills/voice-sam/scripts/voice.py").exists())
        (proj / "AGENTS.md").write_text("# Project rules\n\nkeep this line\n\n" + (proj / "AGENTS.md").read_text(encoding="utf-8"), encoding="utf-8")
        self.assertEqual(compiler.install_block(self.pack, proj / "AGENTS.md"), "updated")
        text = (proj / "AGENTS.md").read_text(encoding="utf-8")
        self.assertEqual((text.count("voiceforge:start"), "keep this line" in text), (1, True))
        with mock.patch.dict(os.environ, {"HOME": str(self.root / "home")}):
            path = compiler.install(self.pack, "claude-code")
        self.assertEqual(path, self.root / "home/.claude/skills/voice-sam")
        with self.assertRaises(SystemExit):
            compiler.install(self.pack, "nowhere")

    def test_mcp_server(self):
        box = self.root / "mcp-inbox.jsonl"
        lines = [
            {"jsonrpc": "2.0", "id": 0, "method": "server/discover", "params": {}},
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "voice_context", "arguments": {"register": "email", "situation": "please sign the contract", "k": 3}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "voice_check", "arguments": {"register": "email", "text": DRAFT.replace("well!", "well \u2014")}}},
            {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "voice_log", "arguments": {"register": "email", "draft": DRAFT, "final": FINAL}}},
            {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "voice_context", "arguments": {"register": "fax"}}},
            {"jsonrpc": "2.0", "id": 7, "method": "initialize", "params": {"protocolVersion": "1999-01-01"}},
        ]
        out = io.StringIO()
        mcp.serve(self.pack, box, io.StringIO("\n".join(json.dumps(x) for x in lines) + "\nnot json\n"), out)
        res = [json.loads(x) for x in out.getvalue().splitlines()]
        by = {r["id"]: r for r in res}
        self.assertEqual(len(res), 9)                                           # the notification gets no answer
        self.assertEqual(by[0]["error"]["code"], -32601)                        # newer clients fall back to initialize on this
        self.assertEqual(by[1]["result"]["protocolVersion"], "2025-06-18")
        self.assertEqual(by[7]["result"]["protocolVersion"], mcp.VERSIONS[0])
        self.assertEqual([t["name"] for t in by[2]["result"]["tools"]], ["voice_context", "voice_check", "voice_log"])
        ctx = by[3]["result"]["content"][0]["text"]
        self.assertEqual((by[3]["result"]["isError"], ctx.count("### Example ")), (False, 3))
        for needle in ("## House rules", "Measured profile:", "### Correction 1", "contract"):
            self.assertIn(needle, ctx)
        self.assertIn("em_dash", by[4]["result"]["content"][0]["text"])
        self.assertIn("logged pair", by[5]["result"]["content"][0]["text"])
        self.assertEqual(json.loads(box.read_text(encoding="utf-8"))["final"], FINAL)
        self.assertTrue(by[6]["result"]["isError"])
        self.assertIn("email.en", by[6]["result"]["content"][0]["text"])
        self.assertEqual(by[None]["error"]["code"], -32700)
        proc = subprocess.run([sys.executable, "-m", "voiceforge.cli", "mcp", "--pack", str(self.pack)], input=json.dumps(lines[1]) + "\n" + json.dumps(lines[3]) + "\n",
                              capture_output=True, text=True, cwd=Path(__file__).parent.parent)
        self.assertEqual([json.loads(x)["id"] for x in proc.stdout.splitlines()], [1, 2])   # only protocol messages on standard output

    def test_retrieval(self):
        bank = Bank([{"id": "1", "text": "Yes, Tuesday works for me.", "reply_to": "Can we meet on Tuesday?"},
                     {"id": "2", "text": "A signed contract is in the attachments.", "reply_to": "Please send the contract"}, {"id": "3", "text": "Got it, thanks.", "reply_to": ""}])
        self.assertEqual(bank.nearest("could you sign the contract and send it back", 1)[0]["id"], "2")
        self.assertEqual([e["id"] for e in bank.nearest("", 2)], ["1", "2"])

    def test_lens(self):
        import random
        rnd, words = random.Random(5), "the river ran slow past the mill and nobody in town could say when it last flooded but old men remembered so they said".split()
        paras = ["And so it was that " + " ".join(rnd.choice(words) for _ in range(rnd.randint(50, 90))) + ". " + "Then it rained." * (i % 2) for i in range(36)]
        book = self.root / "book.html"
        book.write_text("<html><body><h1>Chapter One</h1>" + "".join(f"<p>{p}</p>" for p in paras) + "</body></html>", encoding="utf-8")
        root = self.root / "lenses"
        args = ["lens", "build", *self.cfg, "--name", "mill", "--author", "A. Writer", "--genre", "novel", "--source", str(book), "--model", "stub", "--root", str(root)]
        self.assertEqual(cli.main(args), 0)
        L = lens.load(root / "mill")
        self.assertEqual((L["distribution"], L["passages"]), ("private", 36))
        self.assertEqual(L["devices"].count("\n") + 1, 5)                       # the line that repeated the source was dropped
        self.assertNotIn("Moving between points", L["devices"])
        self.assertFalse((root / "mill/work").exists())                         # no passage stays on disk in the lens
        self.assertTrue(all(len(f.split()) <= 6 for f in L["fragments"]))
        stored = "".join(p.read_text(encoding="utf-8", errors="ignore") for p in (root / "mill").iterdir() if p.suffix != ".bin")
        self.assertFalse(any(p[:100] in stored for p in paras))
        self.assertEqual(cli.main(["lens", "compile", "--lens", str(root / "mill"), "--out", str(self.out)]), 0)
        skill = (self.out / "lens/lens-mill/SKILL.md").read_text(encoding="utf-8")
        for needle in ("name: lens-mill", "Never quote A. Writer.", "Never sign as A. Writer", "Keep every fact", "## Measured shape", "## Devices", "in copyright", "scripts/overlap.py"):
            self.assertIn(needle, skill)
        self.assertNotIn("scripts/overlap.py", (self.out / "lens/lens-mill.md").read_text(encoding="utf-8"))
        copied, mine = self.root / "copied.txt", self.root / "mine.txt"
        copied.write_text("My own opening line. " + " ".join(paras[4].split()[6:22]) + " and my own ending.")
        mine.write_text("Every word here is mine and repeats nothing from that book at any length, I am quite sure of it.")
        self.assertEqual(cli.main(["lens", "check", "--lens", str(root / "mill"), "--file", str(copied)]), 1)
        self.assertEqual(cli.main(["lens", "check", "--lens", str(root / "mill"), "--file", str(mine)]), 0)
        script = self.out / "lens/lens-mill/scripts/overlap.py"
        self.assertEqual([subprocess.run([sys.executable, str(script), str(f)], capture_output=True).returncode for f in (copied, mine)], [1, 0])
        self.assertEqual(cli.main([*args[:4], "--name", "pd", "--author", "B", "--source", str(book), "--root", str(root), "--public-domain", "--fragment-words", "0"]), 0)
        pd = lens.load(root / "pd")
        self.assertEqual((pd["distribution"], pd["fragments"], pd["devices"]), ("public domain", [], ""))
        with self.assertRaises(SystemExit):
            lens.read_source(self.root / "x.docx")

    def test_eval_extras_and_gate(self):
        args = ["eval", *self.cfg, "--pack", str(self.pack), "--model", "stub", "--targets", "grok-bot,chatgpt,card"]
        self.assertEqual(cli.main([*args, "--run", "one"]), 0)
        res = json.loads((self.pack / "eval/one/results.json").read_text(encoding="utf-8"))
        arms = res["arms"]
        self.assertEqual(arms["real"]["same_words"], 100)
        self.assertGreater(arms["grok-bot"]["same_words"], arms["default"]["same_words"])
        self.assertGreaterEqual(arms["real"]["classed_real"], 90)
        self.assertLessEqual(arms["default"]["classed_real"], 10)
        self.assertGreater(arms["grok-bot"]["classed_real"], 50)
        self.assertGreater(arms["default"]["marker_distance"], arms["grok-bot"]["marker_distance"] + 5)
        report = (self.pack / "eval/one/results.md").read_text(encoding="utf-8")
        for needle in ("Same words as real", "Marker distance", "Classed as real", "| chatgpt |", "| card |"):
            self.assertIn(needle, report)
        self.assertTrue((self.pack / "eval/one/rows.jsonl").exists())
        self.assertEqual(cli.main([*args, "--run", "one", "--gate", "one"]), 0)             # a run does not regress against itself
        better = json.loads(json.dumps(res))
        better["arms"]["grok-bot"].update(hard_share=0, gap_closed=arms["grok-bot"]["gap_closed"] + 40)
        (self.pack / "eval/better").mkdir()
        (self.pack / "eval/better/results.json").write_text(json.dumps(better), encoding="utf-8")
        self.assertEqual(cli.main([*args, "--run", "one", "--gate", "better"]), 4)
        self.assertTrue(any("gap closed" in w for w in evaluate.gate(res, better)))
        self.assertEqual(cli.main([*args, "--run", "one", "--gate", "missing"]), 2)

    def test_embedding_column(self):
        fake = lambda texts: [[1.0, 0.0] if "finds you well" in t or "\u2014" in t else [0.0, 1.0] for t in texts]
        cfg = self.root / "embed.toml"
        cfg.write_text((self.root / "voiceforge.toml").read_text(encoding="utf-8") + '\n[eval]\nembedding = "fake/style"\n', encoding="utf-8")
        args = ["eval", "--config", str(cfg), "--pack", str(self.pack), "--model", "stub", "--targets", "grok-bot", "--limit", "3"]
        with mock.patch.object(embed, "encoder", lambda name: fake):
            self.assertEqual(cli.main([*args, "--run", "emb"]), 0)
        res = json.loads((self.pack / "eval/emb/results.json").read_text(encoding="utf-8"))
        self.assertEqual((res["embedding"], res["arms"]["real"]["embedding"], res["arms"]["default"]["embedding"]), ("fake/style", 1.0, 0.0))
        self.assertEqual(res["arms"]["grok-bot"]["embedding_gap"], 100)
        self.assertIn("Embedding score (gap closed)", (self.pack / "eval/emb/results.md").read_text(encoding="utf-8"))
        with mock.patch.object(embed, "encoder", lambda name: None):
            self.assertEqual(cli.main([*args, "--run", "noemb"]), 0)
        self.assertIn("not installed", (self.pack / "eval/noemb/results.md").read_text(encoding="utf-8"))

    def test_marker_base(self):
        self.assertEqual(markers.validate(), [])
        bad = self.root / "bad-markers.json"
        bad.write_text(json.dumps({"version": "9", "markers": [{"id": "a", "kind": "robot", "level": "lexical", "lang": "en", "evidence": "corpus", "source": "s", "note": "n",
                                                               "last_verified": "2026-12", "pattern": "("}, {"id": "a"}], "dropped": [{"id": "old"}]}), encoding="utf-8")
        self.assertEqual(cli.main(["markers", "--file", str(bad)]), 1)
        self.assertEqual(markers.validate(), [])                                 # the command leaves the marker base in use untouched
        markers.use(str(bad))
        try:
            problems = " | ".join(markers.validate())
        finally:
            markers.use(None)
        for needle in ("'updated' is missing", "a: kind must be one of", "pattern does not compile", "id is used twice", "dropped entry old"):
            self.assertIn(needle, problems)
        own = self.root / "own-markers.json"
        data = json.loads((Path(markers.__file__).parent / "data/markers.json").read_text(encoding="utf-8"))
        data["version"] = "own-1"
        own.write_text(json.dumps(data), encoding="utf-8")
        markers.use(str(own))
        try:
            self.assertEqual(markers.load()["version"], "own-1")
            self.assertEqual(cli.main(["markers", "--file", str(own)]), 0)
        finally:
            markers.use(None)
        self.assertNotEqual(markers.load()["version"], "own-1")


if __name__ == "__main__":
    unittest.main()
