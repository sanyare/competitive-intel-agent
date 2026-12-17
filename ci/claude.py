"""The only place that calls Claude (through the Claude Code program)."""
import json
import os
import shutil
import subprocess
import tempfile
import time

from ci import CIError

USAGE_KEYS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")


def _find():
    found = shutil.which("claude")
    if found:
        return found
    fallback = os.path.expanduser("~/.local/bin/claude")
    if os.path.exists(fallback):
        return fallback
    raise CIError("Claude Code is not installed.")


def ask(prompt, system, schema, model, max_usd, timeout=900):
    """One Claude call. Returns {"data", "cost_usd", "seconds", "model", "usage"}."""
    exe = _find()
    args = [exe, "-p", "--output-format", "json", "--json-schema", json.dumps(schema),
            "--tools", "", "--no-session-persistence", "--strict-mcp-config",
            "--setting-sources", "", "--system-prompt", system, "--model", model,
            "--max-budget-usd", str(max_usd)]
    start = time.monotonic()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run(args, input=prompt, capture_output=True, text=True,
                                  encoding="utf-8", timeout=timeout, cwd=tmp)
    except subprocess.TimeoutExpired:
        raise CIError("Claude took longer than %s seconds and was stopped." % timeout)
    except OSError as e:
        raise CIError("Claude Code could not be started: %s" % e)
    seconds = round(time.monotonic() - start, 1)
    out = proc.stdout or ""
    try:
        reply = json.loads(out)
    except ValueError:
        reply = None
    if not isinstance(reply, dict):
        raise CIError("Claude Code gave no readable reply: " + ((proc.stderr or "").strip() or out.strip())[:300])
    result = reply.get("result")
    result_text = result if isinstance(result, str) else ""
    subtype = str(reply.get("subtype") or "")
    if reply.get("api_error") == "no_credential" or "not logged in" in result_text.lower():
        raise CIError('Claude Code is not signed in. Open Terminal, run "claude", type /login, '
                      "then run this command again from Terminal.")
    if subtype == "error_max_budget_usd":
        cost = reply.get("total_cost_usd")
        raise CIError("Stopped at the cost limit of $%s. Spent $%s. Raise it with --max-cost, or lower --budget."
                      % (max_usd, "%.2f" % cost if isinstance(cost, (int, float)) else "unknown"))
    if reply.get("stop_reason") == "refusal":
        raise CIError("Claude declined to write this brief.")
    if reply.get("is_error") or subtype.startswith("error") or proc.returncode != 0:
        raise CIError(("Claude call failed: " + (result_text or subtype or "unknown error"))[:300])
    data = reply.get("structured_output")
    if not isinstance(data, dict):
        try:
            data = json.loads(result_text)
        except ValueError:
            data = None
    if not isinstance(data, dict):
        raise CIError("Claude's reply was not in the expected format.")
    usage = reply.get("usage") if isinstance(reply.get("usage"), dict) else {}
    models = reply.get("modelUsage")
    return {"data": data, "cost_usd": reply.get("total_cost_usd"), "seconds": seconds,
            "model": ", ".join(sorted(models)) if isinstance(models, dict) and models else model,
            "usage": {k: usage.get(k) for k in USAGE_KEYS}}
