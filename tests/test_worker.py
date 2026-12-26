import os
from datetime import datetime

from tests.helpers import CliTest

ME = {"AI_AGENT": "claude-code_2-1-358_agent", "CLAUDE_CODE_SESSION_ID": "98f5-1", "HC_TERMINAL_ID": "t2ym"}
OTHER = {"AI_AGENT": "claude-code_2-1-358_agent", "CLAUDE_CODE_SESSION_ID": "77aa-2", "HC_TERMINAL_ID": "t9zz"}


class Worker(CliTest):
    def setUp(self):
        super().setUp()
        self.add("T")

    def task(self):
        return self.json("list", "--all")["tasks"][0]

    def test_start_records_worker(self):
        task = self.json("start", "1", env=ME)["task"]
        w = task["worker"]
        self.assertEqual((w["agent"], w["session"], w["terminal"], w["dir"], w["seen"]),
                         ("claude-code", "98f5-1", "t2ym", self.dir, task["rev"]))
        self.assertIsNotNone(datetime.fromisoformat(w["since"]).tzinfo)
        self.assertEqual(self.task()["worker"], w)

    def test_start_records_the_process(self):
        w = self.json("start", "1", env=dict(ME, CLAUDE_PID="4242"))["task"]["worker"]
        self.assertEqual(w["pid"], "4242")
        self.assertEqual(self.task()["worker"]["pid"], "4242")

    def test_told_after_a_hand_edit(self):
        self.run_cli("start", "1", env=ME)
        with open(self.path, "a", encoding="utf-8") as f:
            f.write("  description: by hand\n")
        task = self.json("told", "1")["task"]
        self.assertEqual(task["worker"]["seen"], task["rev"])

    def test_missing_values_left_out(self):
        w = self.json("start", "1", env={"HC_TERMINAL_ID": "t2ym"})["task"]["worker"]
        self.assertEqual(sorted(w), ["dir", "seen", "since", "terminal"])

    def test_no_env_or_no_worker_flag(self):
        self.assertIsNone(self.json("start", "1")["task"]["worker"])
        self.assertIsNone(self.json("start", "1", "--no-worker", env=ME)["task"]["worker"])

    def test_second_start_replaces_worker(self):
        self.run_cli("start", "1", env=ME)
        out = self.run_cli("start", "1", env=OTHER).stdout
        self.assertIn("Was in progress by claude-code (t2ym).", out)
        self.assertEqual(self.task()["worker"]["terminal"], "t9zz")
        self.assertNotIn("Was in progress", self.run_cli("start", "1", env=OTHER).stdout)

    def test_worker_removed_by_done_and_open(self):
        for command in ("done", "open"):
            self.run_cli("start", "1", env=ME)
            self.assertIsNone(self.json(command, "1")["task"]["worker"])

    def test_hold_by_worker_removes_it(self):
        self.run_cli("start", "1", env=ME)
        self.assertIsNone(self.json("hold", "1", env=ME)["task"]["worker"])

    def test_hold_by_someone_else_keeps_it(self):
        self.run_cli("start", "1", env=ME)
        self.assertEqual(self.json("hold", "1")["task"]["worker"]["terminal"], "t2ym")
        self.assertEqual(self.json("hold", "1", env=OTHER)["task"]["worker"]["terminal"], "t2ym")

    def test_seen_catches_up_when_the_worker_reads(self):
        self.run_cli("start", "1", env=ME)
        task = self.json("edit", "1", "-d", "new")["task"]
        self.assertNotEqual(task["worker"]["seen"], task["rev"])
        before = os.stat(self.path).st_mtime_ns
        self.run_cli("show", "1", env=OTHER)
        self.run_cli("show", "1")
        self.assertEqual(os.stat(self.path).st_mtime_ns, before)
        self.run_cli("show", "1", env=ME)
        self.assertEqual(self.task()["worker"]["seen"], task["rev"])

    def test_seen_follows_the_workers_own_edit(self):
        self.run_cli("start", "1", env=ME)
        task = self.json("edit", "1", "-d", "mine", env=ME)["task"]
        self.assertEqual(task["worker"]["seen"], task["rev"])

    def test_own_edit_does_not_hide_an_unseen_one(self):
        self.run_cli("start", "1", env=ME)
        self.run_cli("edit", "1", "-d", "from the user")
        task = self.json("edit", "1", "--title", "mine", env=ME)["task"]
        self.assertNotEqual(task["worker"]["seen"], task["rev"])

    def test_show_by_worker_on_held_task_removes_worker(self):
        self.run_cli("start", "1", env=ME)
        self.run_cli("hold", "1")
        self.run_cli("show", "1", env=ME)
        self.assertIsNone(self.task()["worker"])

    def test_told(self):
        self.run_cli("start", "1", env=ME)
        self.run_cli("edit", "1", "-d", "new")
        task = self.json("told", "1")["task"]
        self.assertEqual(task["worker"]["seen"], task["rev"])
        self.run_cli("hold", "1")
        self.assertIsNone(self.json("told", "1")["task"]["worker"])

    def test_resumed_session_in_another_terminal_is_the_same_worker(self):
        self.run_cli("start", "1", env=ME)
        self.run_cli("edit", "1", "-d", "new")
        self.run_cli("show", "1", env=dict(ME, HC_TERMINAL_ID="t5"))
        task = self.task()
        self.assertEqual((task["worker"]["seen"], task["worker"]["terminal"]), (task["rev"], "t5"))
        self.assertNotIn("Was in progress", self.run_cli("start", "1", env=ME).stdout)

    def test_same_terminal_with_another_session_is_someone_else(self):
        self.run_cli("start", "1", env=ME)
        self.run_cli("edit", "1", "-d", "new")
        self.run_cli("show", "1", env=dict(ME, CLAUDE_CODE_SESSION_ID="new-one"))
        task = self.task()
        self.assertNotEqual(task["worker"]["seen"], task["rev"])
