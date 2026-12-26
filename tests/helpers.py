import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.path.join(ROOT, "bin", "herdr-tasks")
AGENT_VARS = ("HC_TERMINAL_ID", "AI_AGENT", "CLAUDE_CODE_SESSION_ID", "CLAUDE_PID")


class CliTest(unittest.TestCase):
    """Runs the real program in an empty project."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = os.path.realpath(tmp.name)
        self.path = os.path.join(self.dir, ".claude", "tasks.yml")
        self.env = {k: v for k, v in os.environ.items() if k not in AGENT_VARS}

    def run_cli(self, *args, code=0, stdin=None, cwd=None, env=None, bin=BIN):
        r = subprocess.run([sys.executable, bin, *args], cwd=cwd or self.dir, input=stdin or "",
                           env=dict(self.env, **(env or {})), capture_output=True, encoding="utf-8")
        self.assertEqual(r.returncode, code, "%s\n%s%s" % (args, r.stdout, r.stderr))
        return r

    def json(self, *args, **kw):
        return json.loads(self.run_cli(*args, "--json", **kw).stdout)

    def add(self, *titles):
        for title in titles:
            self.run_cli("add", title)

    def ids(self):
        return [t["id"] for t in self.json("list", "--all")["tasks"]]

    def read(self):
        with open(self.path, encoding="utf-8") as f:
            return f.read()
