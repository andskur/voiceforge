"""A small MCP server over standard input and output, standard library only.

Three tools, as in the architecture: get voice context for a task, check a text,
log a draft with the text that was kept. It speaks the initialize-based MCP
protocol (versions 2024-11-05 to 2025-11-25). Clients on the 2026 revision
probe with `server/discover`, get "method not found", and fall back to
`initialize`, as that revision's compatibility rule says.

Nothing listens on a network port. The pack is read from disk on every call.
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

from . import __version__, check as checker, learn
from .compile import _house, _register_block, load_pack, recipient_note
from .retrieve import Bank

VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
_REG = {"register": {"type": "string", "description": "email, dm, comment, post, chat, xpost, xreply or dev"},
        "lang": {"type": "string", "description": "Language code of the text, for example en or ru", "default": "en"}}
TOOLS = [
    {"name": "voice_context", "description": "Get what is needed to draft in the author's voice: measured profile, rules learned from edits, "
     "corrected drafts, default-against-real pairs and the author's real messages closest to the situation. Call before drafting anything the author will send.",
     "inputSchema": {"type": "object", "properties": {**_REG, "situation": {"type": "string", "description": "The message being answered, or a line on what the text is about"},
                                                     "recipient": {"type": "string", "description": "Email address of the person being written to, if known"},
                                                     "k": {"type": "integer", "description": "Number of real messages to return", "default": 5}}, "required": ["register"]}},
    {"name": "voice_check", "description": "Check a draft against the author's measured baseline. Returns hard and soft findings. It never rewrites.",
     "inputSchema": {"type": "object", "properties": {**_REG, "text": {"type": "string"}}, "required": ["register", "text"]}},
    {"name": "voice_log", "description": "Record a draft and the text the author kept after editing it, so the next build of the voice pack learns from the edit.",
     "inputSchema": {"type": "object", "properties": {**_REG, "draft": {"type": "string"}, "final": {"type": "string"},
                                                     "reply_to": {"type": "string", "description": "The message that was being answered, if any"}}, "required": ["register", "draft", "final"]}},
]


class ToolError(Exception):
    pass


def _reg(pack: dict, args: dict) -> dict:
    register, lang = str(args.get("register", "")), str(args.get("lang") or "en")
    reg = next((r for r in pack["registers"] if r["register"] == register and r["lang"] == lang), None)
    if not reg:
        raise ToolError(f"the pack has no {register}.{lang} register. Available: " + ", ".join(f"{r['register']}.{r['lang']}" for r in pack["registers"]))
    return reg


def context(pack: dict, reg: dict, situation: str = "", recipient: str = "", k: int = 5) -> str:
    """Everything needed to draft one text: house rules, the recipient's forms, the profile, pairs and the closest real messages."""
    reg = copy.copy(reg)
    shown = {t["id"] for t in reg["contrast"]}
    reg["examples"] = Bank([e for e in reg["examples"] if e["id"] not in shown]).nearest(situation, max(1, min(12, k)))
    note = recipient_note(reg.get("recipients") or {}, recipient)
    return (f"Write as {pack['owner']}. Imitate how the real messages are written, never what they say. Take facts only from the thread and the author.\n\n"
            + _house(pack) + (note + "\n\n" if note else "") + _register_block(reg, None, None, 2, compact=True))


def call(pack_dir, inbox, name: str, args: dict) -> str:
    pack = load_pack(pack_dir)
    if name == "voice_context":
        return context(pack, _reg(pack, args), str(args.get("situation") or ""), str(args.get("recipient") or ""), int(args.get("k") or 5))
    if name == "voice_check":
        reg = _reg(pack, args)
        if not str(args.get("text") or "").strip():
            raise ToolError("voice_check needs the draft in `text`")
        res = checker.check(str(args.get("text") or ""), reg["stats"], reg["examples"])
        return json.dumps({"hard": res["hard"], "soft": res["soft"], "metrics": res["metrics"]}, ensure_ascii=False, indent=1)
    if name == "voice_log":
        reg = _reg(pack, args)
        try:
            row = learn.log(inbox or learn.inbox_path(pack["name"]), str(args.get("draft") or ""), str(args.get("final") or ""),
                            reg["register"], reg["lang"], str(args.get("reply_to") or ""))
        except ValueError as e:
            raise ToolError(str(e)) from None
        return f"logged pair {row['id']}. It is used the next time `voiceforge learn` and `voiceforge compile` run."
    raise ToolError(f"unknown tool {name}")


def handle(pack_dir, inbox, msg: dict) -> dict | None:
    mid, method, params = msg.get("id"), msg.get("method", ""), msg.get("params") or {}
    if mid is None:                                        # a notification: never answered
        return None
    ok = lambda result: {"jsonrpc": "2.0", "id": mid, "result": result}
    if method == "initialize":
        asked = params.get("protocolVersion")
        return ok({"protocolVersion": asked if asked in VERSIONS else VERSIONS[0], "capabilities": {"tools": {}},
                   "serverInfo": {"name": "voiceforge", "version": __version__},
                   "instructions": "Call voice_context before drafting, voice_check on the draft, and voice_log once the author shows what was sent."})
    if method == "ping":
        return ok({})
    if method == "tools/list":
        return ok({"tools": TOOLS})
    if method == "tools/call":
        try:
            text, bad = call(pack_dir, inbox, str(params.get("name", "")), params.get("arguments") or {}), False
        except ToolError as e:
            text, bad = str(e), True
        except Exception as e:  # noqa: BLE001  a broken pack must not kill the server
            text, bad = f"voiceforge failed: {e}", True
        return ok({"content": [{"type": "text", "text": text}], "isError": bad})
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"method not found: {method}"}}


def serve(pack_dir, inbox=None, stdin=None, stdout=None) -> int:
    stdin, stdout = stdin or sys.stdin, stdout or sys.stdout
    if not (Path(pack_dir) / "manifest.json").exists():
        print(f"no voice pack at {pack_dir}", file=sys.stderr)
        return 2
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
            out = handle(pack_dir, inbox, msg) if isinstance(msg, dict) else {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "invalid request"}}
        except json.JSONDecodeError:
            out = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        if out is not None:
            stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
            stdout.flush()
    return 0
