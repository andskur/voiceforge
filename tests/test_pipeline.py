import json
import tempfile
import unittest
import zipfile
from collections import Counter
from pathlib import Path

from tests.make_fixtures import build
from voiceforge import check, cli, compile as compiler, pipeline, profile
from voiceforge.records import read_jsonl


class PipelineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        build(cls.root)
        r = cls.root
        cls.records, cls.pack, cls.out = r / "data/records.jsonl", r / "packs/sam", r / "out"
        base = ["--config", str(r / "voiceforge.toml"), "--records", str(cls.records)]
        assert cli.main(["ingest", *base, "--gmail", str(r / "takeout.mbox"), "--chats", str(r / "claude.json"), "--chats", str(r / "chatgpt.json"),
                         "--linkedin", str(r / "linkedin"), "--telegram", str(r / "telegram.json")]) == 0
        assert cli.main(["review", *base, "--out", str(r / "review.tsv")]) == 0
        assert cli.main(["pack", *base, "--out", str(cls.pack)]) == 0
        assert cli.main(["compile", "--pack", str(cls.pack), "--out", str(cls.out)]) == 0

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_ingest_sources_and_exclusions(self):
        recs = read_jsonl(self.records)
        by = Counter((r.source, r.register) for r in recs)
        self.assertEqual(by[("gmail", "email")], 59)          # 44 + 12 + 3 own; invite, self-note and received mail excluded
        self.assertEqual(by[("linkedin", "dm")], 30)
        self.assertEqual(by[("linkedin", "comment")], 14)
        self.assertEqual(by[("linkedin", "post")], 10)
        self.assertEqual(by[("telegram", "dm")], 36)           # forwarded message excluded
        self.assertEqual(by[("claude", "chat")], 25)
        self.assertEqual(by[("chatgpt", "chat")], 10)
        text = " ".join(r.text for r in recs)
        self.assertNotIn("must not be ingested", text)
        self.assertNotIn("must be skipped", text)
        self.assertNotIn("Could you confirm this for me", text)   # quoted history stripped from the body
        self.assertTrue(any("Could you confirm" in r.reply_to for r in recs))
        self.assertTrue(any(r.reply_to.startswith("привет, вопрос") for r in recs if r.source == "telegram"))
        self.assertFalse(any("@" in r.to for r in recs))          # recipients stored as hashes

    def test_flags(self):
        recs = read_jsonl(self.records)
        ai = next(r for r in recs if "finds you well" in r.text)
        self.assertIn("ai:em_dash", ai.flags)
        self.assertIn("ai:stock_opener", ai.flags)
        self.assertIn("after_cutoff", ai.flags)
        long_recent = next(r for r in recs if r.subject == "Update")
        self.assertEqual(long_recent.flags, ["after_cutoff"])
        short_recent = next(r for r in recs if r.subject == "Re: ok")
        self.assertEqual(short_recent.flags, [])                  # short recent mail is kept
        self.assertTrue(any("pasted" in r.flags for r in recs if r.source == "claude"))
        ru = [r for r in recs if r.lang == "ru" and r.register == "email"]
        self.assertEqual(len(ru), 12)
        self.assertFalse(any(r.flags for r in ru))

    def test_review_override_round_trip(self):
        cfg = pipeline.load_config(self.root / "voiceforge.toml")
        recs = pipeline.annotate(read_jsonl(self.records), cfg)
        target = next(r for r in recs if r.subject == "Update")
        path = self.root / "edit.tsv"
        pipeline.write_review(recs, path)
        lines = path.read_text(encoding="utf-8").splitlines()
        lines = [("y" + ln) if f"\t{target.id}\t" in ln else ln for ln in lines]
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        self.assertEqual(pipeline.apply_review(recs, path), 1)
        self.assertTrue(pipeline.kept(target))

    def test_pack_contents(self):
        manifest = json.loads((self.pack / "manifest.json").read_text(encoding="utf-8"))
        regs = {(r["register"], r["lang"]) for r in manifest["registers"]}
        self.assertTrue({("email", "en"), ("email", "ru"), ("dm", "en"), ("dm", "ru"), ("chat", "en"), ("comment", "en"), ("post", "en")} <= regs)
        st = json.loads((self.pack / "registers/email.en/stats.json").read_text(encoding="utf-8"))
        forms = {o["form"] for o in st["openers"]}
        self.assertIn("Hi {name},", forms)
        self.assertEqual(st["signoffs"][0]["form"], "Kind Regards, / Sam Rivers")
        self.assertEqual(st["marker_rates"]["em_dash"], 0)
        self.assertGreater(st["lowercase_i"], 0)
        held = (self.pack / "registers/email.en/heldout.jsonl").read_text(encoding="utf-8").splitlines()
        bank = (self.pack / "registers/email.en/examples.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertTrue(held and bank)
        self.assertFalse({json.loads(x)["id"] for x in held} & {json.loads(x)["id"] for x in bank})
        ru = json.loads((self.pack / "registers/email.ru/stats.json").read_text(encoding="utf-8"))
        self.assertEqual(ru["openers"][0]["form"], "Добрый день!")
        self.assertFalse(any("finds you well" in x for x in bank))

    def test_compiled_targets(self):
        skill = (self.out / "claude/voice-sam/SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(skill.startswith("---\nname: voice-sam\ndescription: "))
        self.assertLess(len(skill.split("---")[1]), 1100)
        self.assertIn("references/email.en.md", skill)
        ref = (self.out / "claude/voice-sam/references/email.en.md").read_text(encoding="utf-8")
        self.assertIn("Kind Regards,\nSam Rivers", ref)
        self.assertIn("- em dash: never appears", ref)
        with zipfile.ZipFile(self.out / "claude/voice-sam.skill") as z:
            self.assertIn("voice-sam/SKILL.md", z.namelist())
        grok = (self.out / "grok-bot/SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(grok.startswith("---\nname: voice-sam"))
        self.assertLessEqual(len(grok), 30000)
        self.assertIn("## Email, English", grok)
        self.assertIn("## Direct messages (LinkedIn, Telegram, Slack and similar), Russian", grok)
        generic = (self.out / "generic/system-prompt.md").read_text(encoding="utf-8")
        self.assertTrue(generic.startswith("# Writing as Sam Rivers"))
        core = skill.split("## Registers")[0]
        self.assertNotIn("\u2014", core)
        self.assertNotIn("\u2013", core)

    def test_check(self):
        pack = compiler.load_pack(self.pack)
        reg = next(r for r in pack["registers"] if (r["register"], r["lang"]) == ("email", "en"))
        good = "Hi Anna,\n\nThanks, will upload the address page tonight.\n\nKind Regards,\nSam Rivers"
        res = check.check(good, reg["stats"], reg["examples"])
        self.assertEqual(res["hard"], [])
        self.assertEqual(res["soft"], [])
        bad = ("Dear Anna,\n\nI hope this email finds you well \u2014 I wanted to reach out regarding the statement, ensuring the verification of the "
               "documentation proceeds, and providing the confirmation of the submission.\n\nWarm wishes,\nSam")
        res = check.check(bad, reg["stats"], reg["examples"])
        self.assertTrue(any("em_dash" in h for h in res["hard"]))
        self.assertTrue(any("stock_opener" in h for h in res["hard"]))
        self.assertTrue(any("sign-off" in s for s in res["soft"]))
        ru = check.check("Добрый день! Спасибо, документы получил, все хорошо.", reg["stats"])
        self.assertTrue(any(h.startswith("not in") for h in ru["hard"]))
        self.assertEqual(profile.opener("Good morning, Jelena,\n\nx"), "Good morning, {name},")
        self.assertEqual(profile.opener("Алексей, здравствуйте.\n\nx"), "{name}, здравствуйте.")


if __name__ == "__main__":
    unittest.main()
