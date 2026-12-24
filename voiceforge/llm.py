"""Model calls for the steps that need one (contrast, eval).

Every step is a list of jobs written to `<stage>.jobs.jsonl`. Answers land in
`<stage>.responses.jsonl`, one line per job, so a run can stop and resume.
A model is an entry under [models.<name>] in voiceforge.toml:

    provider = "anthropic"   Anthropic Messages API
    provider = "openai"      any OpenAI-compatible chat completions API
    provider = "responses"   an OpenAI-compatible Responses API
    provider = "command"     a local program: prompt on standard input, answer on standard output
    provider = "manual"      nobody is called: answer the jobs file by hand or with an agent

API keys are read from the environment variable named in `key_env`. They are
never read from the config file and never written to disk.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

MANUAL = {"provider": "manual", "family": "manual"}


class Pending(Exception):
    """Jobs are waiting for answers that this process cannot produce itself."""

    def __init__(self, stage: str, jobs: Path, responses: Path, n: int):
        self.stage, self.jobs, self.responses, self.n = stage, jobs, responses, n
        super().__init__(
            f"{n} {stage} job{'s' if n != 1 else ''} waiting in {jobs}\n"
            f"Answer each one (fields: system, prompt) and append one JSON line per job to {responses}:\n"
            '  {"id": "<job id>", "output": "<the answer text>"}\n'
            "Then run the same command again.")


def model(cfg: dict, name: str) -> dict:
    if name == "manual":
        return dict(MANUAL, name="manual")
    models = cfg.get("models") or {}
    if name not in models:
        known = ", ".join(sorted(models)) or "none"
        raise SystemExit(f"no [models.{name}] in the config (defined: {known}; 'manual' always works)")
    m = dict(models[name], name=name)
    m.setdefault("family", name)
    return m


def job(job_id: str, prompt: str, system: str = "", **meta) -> dict:
    h = hashlib.sha1((system + "\x00" + prompt).encode("utf-8")).hexdigest()[:12]
    return {"id": job_id, "h": h, **meta, "system": system, "prompt": prompt}


def clean(text: str) -> str:
    """Strip whitespace and one wrapping code fence."""
    t = (text or "").strip()
    m = re.match(r"^(```|~~~)[^\n]*\n(.*)\n\1\s*$", t, re.S)
    return m.group(2).strip() if m else t


def _plain_http(m: dict) -> None:
    """An API key and private messages must not cross a network unencrypted. Plain http is for a model on this machine only."""
    url = str(m.get("base_url", ""))
    if url.lower().startswith("http://") and not re.match(r"(?i)http://(localhost|127\.\d+\.\d+\.\d+|\[::1\])([:/]|$)", url):
        raise SystemExit(f"model {m['name']}: base_url {url} is plain http to another machine. The key and your messages would travel unencrypted. Use https.")


def _key(m: dict) -> str:
    _plain_http(m)
    env = m.get("key_env", "")
    key = os.environ.get(env, "") if env else ""
    if not key:
        raise SystemExit(f"model {m['name']}: set the API key in the environment variable {env or '(key_env is missing)'}")
    return key


def _post(url: str, headers: dict, body: dict, timeout: float, tries: int = 5) -> dict:
    data = json.dumps(body).encode("utf-8")
    for attempt in range(tries):
        req = urllib.request.Request(url, data=data, headers={"content-type": "application/json", **headers}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:300]
            if e.code in (408, 409, 429) or e.code >= 500:
                if attempt < tries - 1:
                    wait = e.headers.get("retry-after", "")
                    time.sleep(min(60.0, float(wait)) if wait.replace(".", "", 1).isdigit() else 1.5 * 2 ** attempt)
                    continue
            raise RuntimeError(f"HTTP {e.code} from {url}: {detail}") from None
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt < min(tries, 3) - 1:
                time.sleep(1.5 * 2 ** attempt)
                continue
            raise RuntimeError(f"cannot reach {url}: {e}") from None
    raise RuntimeError(f"no answer from {url}")


def _anthropic(m: dict, system: str, prompt: str) -> str:
    body = {"model": m["model"], "max_tokens": int(m.get("max_tokens", 1500)), "messages": [{"role": "user", "content": prompt}]}
    if system:
        body["system"] = system
    url = m.get("base_url", "https://api.anthropic.com").rstrip("/") + "/v1/messages"
    data = _post(url, {"x-api-key": _key(m), "anthropic-version": "2023-06-01"}, body, float(m.get("timeout", 300)))
    return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")


def _openai(m: dict, system: str, prompt: str) -> str:
    messages = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
    url = m.get("base_url", "https://api.openai.com/v1").rstrip("/") + "/chat/completions"
    data = _post(url, {"authorization": "Bearer " + _key(m)}, {"model": m["model"], "messages": messages}, float(m.get("timeout", 300)))
    return data["choices"][0]["message"].get("content") or ""


def _responses(m: dict, system: str, prompt: str) -> str:
    items = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
    url = m.get("base_url", "https://api.openai.com/v1").rstrip("/") + "/responses"
    data = _post(url, {"authorization": "Bearer " + _key(m)}, {"model": m["model"], "input": items}, float(m.get("timeout", 300)))
    if isinstance(data.get("output_text"), str):
        return data["output_text"]
    return "".join(c.get("text", "") for item in data.get("output", []) if item.get("type") == "message"
                   for c in item.get("content", []) if c.get("type") in ("output_text", "text"))


def _command(m: dict, system: str, prompt: str) -> str:
    """Runs in an empty folder so the program picks up no project files.
    {system_file} and {prompt_file} in the command are replaced by file paths.
    Without {system_file}, the system text is put in front of the prompt."""
    cmd = m.get("command")
    if not isinstance(cmd, list) or not cmd:
        raise SystemExit(f"model {m['name']}: 'command' must be a list, for example [\"claude\", \"-p\"]")
    with tempfile.TemporaryDirectory(prefix="voiceforge-") as d:
        sf, pf = Path(d) / "system.txt", Path(d) / "prompt.txt"
        sf.write_text(system, encoding="utf-8")
        pf.write_text(prompt, encoding="utf-8")
        joined = " ".join(cmd)
        argv = [a.replace("{system_file}", str(sf)).replace("{prompt_file}", str(pf)) for a in cmd]
        stdin = "" if "{prompt_file}" in joined else (prompt if ("{system_file}" in joined or not system) else system + "\n\n---\n\n" + prompt)
        work = Path(d) / "cwd"
        work.mkdir()
        res = subprocess.run(argv, input=stdin, capture_output=True, text=True, encoding="utf-8", timeout=float(m.get("timeout", 600)), cwd=work)
    if res.returncode != 0:
        raise RuntimeError(f"{argv[0]} exited with {res.returncode}: {res.stderr.strip()[:300]}")
    return res.stdout


PROVIDERS = {"anthropic": _anthropic, "openai": _openai, "responses": _responses, "command": _command}


def call(m: dict, system: str, prompt: str) -> str:
    fn = PROVIDERS.get(m.get("provider", ""))
    if not fn:
        raise SystemExit(f"model {m['name']}: unknown provider {m.get('provider')!r} (use {', '.join(PROVIDERS)} or manual)")
    return clean(fn(m, system, prompt))


def _load(path: Path) -> list[dict]:
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                raise SystemExit(f"{path}: a line is not valid JSON: {line[:80]}") from None
    return out


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def run(jobs: list[dict], m: dict, workdir, stage: str, quiet: bool = False) -> dict[str, str]:
    """Answer every job, reusing answers already on disk. Returns {job id: output}."""
    workdir = Path(workdir)
    jobs_path, resp_path = workdir / f"{stage}.jobs.jsonl", workdir / f"{stage}.responses.jsonl"
    by_id = {j["id"]: j for j in jobs}
    done: dict[str, str] = {}
    for r in _load(resp_path):
        j = by_id.get(r.get("id"))
        if j and r.get("h", j["h"]) == j["h"] and isinstance(r.get("output"), str) and r["output"].strip():
            done[j["id"]] = clean(r["output"])
    todo = [j for j in jobs if j["id"] not in done]
    if not todo:
        return done
    if m["provider"] == "manual":
        write_jsonl(jobs_path, todo)
        raise Pending(stage, jobs_path, resp_path, len(todo))
    write_jsonl(jobs_path, jobs)
    lock, errors = threading.Lock(), []
    resp_path.parent.mkdir(parents=True, exist_ok=True)

    def one(j):
        return j, call(m, j["system"], j["prompt"])

    with ThreadPoolExecutor(max_workers=max(1, int(m.get("parallel", 4)))) as pool, resp_path.open("a", encoding="utf-8") as fh:
        futures = [pool.submit(one, j) for j in todo]
        for n, fut in enumerate(as_completed(futures), 1):
            try:
                j, out = fut.result()
            except SystemExit:
                raise
            except Exception as e:  # noqa: BLE001  one failed call must not lose the others
                errors.append(str(e))
                if len(errors) >= 3 and len(errors) == n:      # nothing has worked yet: stop instead of failing every job slowly
                    for f in futures:
                        f.cancel()
                    break
                continue
            if not out:
                errors.append(f"empty answer for {j['id']}")
                continue
            with lock:
                done[j["id"]] = out
                fh.write(json.dumps({"id": j["id"], "h": j["h"], "model": m["name"], "output": out}, ensure_ascii=False) + "\n")
                fh.flush()
            if not quiet and (n % 10 == 0 or n == len(todo)):
                print(f"  {stage}: {n}/{len(todo)}", file=sys.stderr)
    fresh = [done[j["id"]] for j in todo if j["id"] in done]
    if len(fresh) >= 3 and len(set(fresh)) == 1 and len(fresh[0]) >= 20 and len({j["prompt"] for j in todo}) > 1:
        # One identical answer to different prompts is an error message from the program, not a model answer. Do not keep it.
        bad = {j["id"] for j in todo}
        write_jsonl(resp_path, [r for r in _load(resp_path) if r.get("id") not in bad])
        raise RuntimeError(f"{stage}: every call returned the same text, so nothing was saved. The text: {fresh[0][:200]}")
    if errors:
        raise RuntimeError(f"{stage}: {len(errors)} calls failed, {sum(1 for j in todo if j['id'] not in done)} of {len(todo)} still open "
                           f"(answers so far are saved, run again to continue). First error: {errors[0]}")
    return done


def size(jobs: list[dict]) -> tuple[int, int]:
    """Number of calls and characters sent, for the plan printed before a run."""
    return len(jobs), sum(len(j["system"]) + len(j["prompt"]) for j in jobs)
