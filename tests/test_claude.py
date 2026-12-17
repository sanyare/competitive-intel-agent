import json
import subprocess
import unittest
from unittest import mock

from ci import CIError, claude
from ci.brief import SCHEMA, SYSTEM
from helpers import NOT_SIGNED_IN, Proc, claude_stdout, reply_for


def call(stdout, returncode=0, stderr="", exc=None, **kw):
    seen = {}

    def run(args, **k):
        seen["args"], seen["kw"] = args, k
        if exc:
            raise exc
        return Proc(stdout, returncode, stderr)
    with mock.patch("ci.claude.subprocess.run", run), mock.patch("ci.claude.shutil.which", return_value="/x/claude"):
        try:
            r = claude.ask("PROMPT TEXT", SYSTEM, SCHEMA, "claude-opus-5-5", 2.0, **kw)
            return r, None, seen
        except CIError as e:
            return None, str(e), seen


class Ask(unittest.TestCase):
    def test_A7_arguments_exact(self):
        r, err, seen = call(claude_stdout(reply_for([])))
        self.assertIsNone(err)
        self.assertEqual(seen["args"], ["/x/claude", "-p", "--output-format", "json", "--json-schema", json.dumps(SCHEMA),
                                        "--tools", "", "--no-session-persistence", "--strict-mcp-config",
                                        "--setting-sources", "", "--system-prompt", SYSTEM, "--model", "claude-opus-5-5",
                                        "--max-budget-usd", "2.0"])
        kw = seen["kw"]
        self.assertEqual(kw["input"], "PROMPT TEXT")
        self.assertNotIn("PROMPT TEXT", " ".join(seen["args"]))
        self.assertNotIn("shell", kw)
        self.assertEqual((kw["timeout"], kw["encoding"], kw["text"], kw["capture_output"]), (900, "utf-8", True, True))
        from ci import ROOT
        self.assertNotIn(str(ROOT), kw["cwd"])

    def test_result_fields(self):
        r, _, _ = call(claude_stdout(reply_for([])))
        self.assertEqual(r["data"], reply_for([]))
        self.assertEqual(r["cost_usd"], 0.5)
        self.assertEqual(r["model"], "claude-opus-5-5")
        self.assertEqual(r["usage"], {"input_tokens": 1, "output_tokens": 2, "cache_read_input_tokens": 3,
                                      "cache_creation_input_tokens": 4})
        self.assertIsInstance(r["seconds"], float)

    def test_empty_model_usage_falls_back_to_requested(self):
        r, _, _ = call(claude_stdout(reply_for([]), modelUsage={}))
        self.assertEqual(r["model"], "claude-opus-5-5")
        r, _, _ = call(claude_stdout(reply_for([]), modelUsage={"b": {}, "a": {}}))
        self.assertEqual(r["model"], "a, b")

    def test_result_string_json_fallback(self):
        out = claude_stdout(None, structured_output=None, result=json.dumps(reply_for([])))
        r, err, _ = call(out)
        self.assertEqual(r["data"], reply_for([]))

    def test_cost_missing_is_none(self):
        d = json.loads(claude_stdout(reply_for([])))
        del d["total_cost_usd"]
        r, _, _ = call(json.dumps(d))
        self.assertIsNone(r["cost_usd"])

    def test_E16_failure_messages(self):
        signed_out = 'Claude Code is not signed in. Open Terminal, run "claude", type /login, then run this command again from Terminal.'
        cases = {
            "not signed in (real fixture)": (call(NOT_SIGNED_IN, 1)[1], signed_out),
            "not logged in text only": (call(claude_stdout(None, structured_output=None, result="NOT LOGGED IN", is_error=True), 1)[1], signed_out),
            "E17 is_error with subtype success": (call(claude_stdout(None, structured_output=None, result="boom", is_error=True), 0)[1],
                                                  "Claude call failed: boom"),
            "budget": (call(claude_stdout(None, structured_output=None, subtype="error_max_budget_usd",
                                          is_error=True, total_cost_usd=2.1), 1)[1],
                       "Stopped at the cost limit of $2.0. Spent $2.10. Raise it with --max-cost, or lower --budget."),
            "refusal": (call(claude_stdout(None, stop_reason="refusal"))[1], "Claude declined to write this brief."),
            "error subtype": (call(claude_stdout(None, structured_output=None, subtype="error_during_execution"))[1],
                              "Claude call failed: error_during_execution"),
            "nonzero exit": (call(claude_stdout(reply_for([])), 3)[1], "Claude call failed: success"),
            "not JSON": (call("garbage", 0, "some stderr")[1], "Claude Code gave no readable reply: some stderr"),
            "JSON but a list": (call("[1]")[1], "Claude Code gave no readable reply: [1]"),
            "empty stdout": (call("", 1, "")[1], "Claude Code gave no readable reply: "),
            "wrong shape": (call(claude_stdout(None, structured_output=None, result="not json at all"))[1],
                            "Claude's reply was not in the expected format."),
            "result is a list": (call(claude_stdout(None, structured_output=None, result="[1,2]"))[1],
                                 "Claude's reply was not in the expected format."),
            "timeout": (call("", exc=subprocess.TimeoutExpired("c", 5), timeout=5)[1],
                        "Claude took longer than 5 seconds and was stopped."),
        }
        for name, (got, want) in cases.items():
            with self.subTest(name):
                self.assertEqual(got, want)

    def test_long_error_truncated(self):
        err = call(claude_stdout(None, structured_output=None, result="x" * 1000, is_error=True))[1]
        self.assertLessEqual(len(err), 300)

    def test_garbage_truncated_to_300(self):
        err = call("y" * 1000, 1, "")[1]
        self.assertEqual(err, "Claude Code gave no readable reply: " + "y" * 300)

    def test_not_installed(self):
        with mock.patch("ci.claude.shutil.which", return_value=None), mock.patch("ci.claude.os.path.exists", return_value=False):
            with self.assertRaises(CIError) as c:
                claude.ask("p", "s", {}, "m", 1)
        self.assertEqual(str(c.exception), "Claude Code is not installed.")

    def test_no_shell_true_in_source(self):
        import inspect
        self.assertNotIn("shell=True", inspect.getsource(claude))


if __name__ == "__main__":
    unittest.main()
