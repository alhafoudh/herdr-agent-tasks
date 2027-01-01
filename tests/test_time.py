import json
import os
import re
from datetime import datetime, timedelta, timezone

from tests.helpers import CliTest
from tests.test_worker import ME, OTHER

ENDED = datetime(2027, 1, 1, 10, 0, 0, tzinfo=timezone.utc)
LONG_AGO = "2027-01-01T08:00:00+00:00"


class Time(CliTest):
    """`ME` and `OTHER` are agents whose sessions get a file with one finished turn or more."""

    def setUp(self):
        super().setUp()
        self.config = os.path.join(self.dir, "claude")
        self.env["CLAUDE_CONFIG_DIR"] = self.config
        self.add("T")

    def session(self, who, *turns):
        """Each turn is its length in seconds. They are an hour apart."""
        path = os.path.join(self.config, "projects", "p", who["CLAUDE_CODE_SESSION_ID"] + ".jsonl")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            for i, seconds in enumerate(turns):
                begin = ENDED - timedelta(hours=len(turns) - i)
                for offset, record in ((0, {"type": "user", "message": {"content": "go"}}),
                                       (1, {"type": "assistant", "message": {"content": []}}),
                                       (seconds, {"type": "system", "subtype": "turn_duration", "durationMs": seconds * 1000})):
                    time = (begin + timedelta(seconds=offset)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
                    f.write(json.dumps(dict(record, timestamp=time)) + "\n")
        return path

    def started(self, who=ME):
        """Started before all turns of the session."""
        self.run_cli("start", "1", env=who)
        self.replace(r"timed_from: .*", "timed_from: '%s'" % LONG_AGO)

    def replace(self, pattern, text):
        content, n = re.subn(pattern, text, self.read())
        self.assertEqual(n, 1, content)
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(content)

    def task(self):
        return self.json("list", "--all")["tasks"][0]

    def test_start_turns_the_clock_on(self):
        self.session(ME, 60)
        task = self.json("start", "1", env=ME)["task"]
        self.assertEqual((task["spent"], task["timed"]), (0, True))
        self.assertIsNotNone(datetime.fromisoformat(task["worker"]["timed_from"]).tzinfo)
        self.assertNotIn("spent", self.read())

    def test_done_adds_the_time(self):
        self.session(ME, 60)
        self.started()
        task = self.json("done", "1", env=ME)["task"]
        self.assertEqual((task["spent"], task["timed"], task["worker"]), (60, False, None))
        self.assertIn("  spent: 60\n", self.read())
        self.assertEqual(self.json("done", "1")["task"]["spent"], 60)

    def test_reopened_task_adds_up(self):
        self.session(ME, 60)
        self.started()
        self.run_cli("done", "1", env=ME)
        self.assertEqual(self.json("open", "1")["task"]["spent"], 60)
        self.session(ME, 30)
        self.started()
        self.assertEqual(self.json("done", "1", env=ME)["task"]["spent"], 90)

    def test_hold_by_the_agent_adds_the_time(self):
        self.session(ME, 60)
        self.started()
        self.assertEqual(self.json("hold", "1", env=ME)["task"]["spent"], 60)

    def test_hold_by_the_user_counts_once(self):
        self.session(ME, 60)
        self.started()
        task = self.json("hold", "1")["task"]
        self.assertEqual((task["spent"], task["timed"]), (60, False))
        self.assertIsNotNone(task["worker"])
        self.assertEqual(self.json("told", "1")["task"]["spent"], 60)
        self.assertEqual(self.json("open", "1")["task"]["spent"], 60)

    def test_start_twice_counts_once(self):
        self.session(ME, 60)
        self.started()
        self.assertEqual(self.json("start", "1", env=ME)["task"]["spent"], 60)
        self.assertEqual(self.json("done", "1", env=ME)["task"]["spent"], 60)

    def test_another_agent_takes_over(self):
        self.session(ME, 60)
        self.session(OTHER, 30)
        self.started()
        self.started(OTHER)
        self.assertEqual(self.json("done", "1", env=OTHER)["task"]["spent"], 90)

    def test_resumed_agent_keeps_the_clock(self):
        self.session(ME, 60)
        self.started()
        self.run_cli("show", "1", env=dict(ME, HC_TERMINAL_ID="t5"))
        worker = self.task()["worker"]
        self.assertEqual((worker["terminal"], worker["timed_from"]), ("t5", LONG_AGO))

    def test_list_shows_running_time(self):
        self.session(ME, 60)
        self.started()
        before = self.read()
        task = self.task()
        self.assertEqual((task["spent"], task["timed"]), (60, True))
        self.assertEqual(self.json("show", "1")["task"]["spent"], 60)
        self.assertEqual(self.read(), before)

    def herdr(self, reply):
        """A herdr-core that answers `hc get` with this."""
        folder = os.path.join(self.dir, "bin")
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "hc"), "w", encoding="utf-8") as f:
            f.write("#!/bin/sh\n[ \"$*\" = 'get t2ym --json' ] && echo '%s'\n" % json.dumps(reply))
        os.chmod(os.path.join(folder, "hc"), 0o755)
        self.env["PATH"] = folder + os.pathsep + os.environ["PATH"]

    def unfinished(self, alive=True):
        """An hour ago the agent began a turn that has no end yet."""
        path = self.session(ME, 60)
        with open(path, encoding="utf-8") as f:
            lines = f.readlines()
        with open(path, "w", encoding="utf-8") as f:
            f.writelines(lines[:2])
        self.started()
        if alive:
            self.replace(r"(?m)^    terminal: t2ym$", "    terminal: t2ym\n    pid: '%d'" % os.getpid())

    def since(self, state, seconds):
        begin = ENDED - timedelta(hours=1)
        return {"status": {"state": state}, "status_ms": int((begin + timedelta(seconds=seconds)).timestamp() * 1000)}

    def test_unfinished_turn_of_a_dead_agent(self):
        self.herdr(self.since("blocked", 100))
        self.unfinished(alive=False)
        self.assertEqual(self.task()["spent"], 1)

    def test_unfinished_turn_of_a_working_agent(self):
        self.herdr(self.since("working", 100))
        self.unfinished()
        self.assertGreater(self.task()["spent"], 3000)

    def test_unfinished_turn_of_a_waiting_agent(self):
        # Claude writes a question to its file only once it is answered. Herdr knows before.
        self.herdr(self.since("blocked", 100))
        self.unfinished()
        self.assertEqual(self.task()["spent"], 100)
        self.assertEqual(self.json("done", "1")["task"]["spent"], 100)

    def test_unfinished_turn_without_an_answer_from_herdr(self):
        self.unfinished()
        for reply in ({}, {"status": None, "status_ms": None}, [], {"status": {"state": "blocked"}}):
            self.herdr(reply)
            self.assertGreater(self.task()["spent"], 3000, reply)

    def test_edit_time(self):
        self.run_cli("start", "1", env=ME)
        before = self.task()
        task = self.json("edit", "1", "--time", "1h 20m")["task"]
        self.assertEqual(task["spent"], 4800)
        self.assertEqual((task["rev"], task["worker"]["seen"], task["title"]), (before["rev"], before["worker"]["seen"], "T"))

    def test_edit_time_while_running(self):
        self.session(ME, 60)
        self.started()
        self.assertEqual(self.json("edit", "1", "--time=10m")["task"]["spent"], 600)
        self.assertEqual(self.json("done", "1", env=ME)["task"]["spent"], 600)

    def test_edit_time_to_zero(self):
        self.run_cli("edit", "1", "--time", "5m")
        self.assertEqual(self.json("edit", "1", "--time", "0")["task"]["spent"], 0)
        self.assertNotIn("spent", self.read())

    def test_edit_bad_time(self):
        before = self.read()
        for text in ("soon", "-5", ""):
            error = self.json("edit", "1", "--time", text, code=2)["error"]
            for form in ("1h 20m", "90m", "45s", "1:20:00"):
                self.assertIn(form, error["message"])
        self.assertEqual(self.read(), before)

    def test_unreadable_session(self):
        self.run_cli("edit", "1", "--time", "5m")
        self.started()
        # A clock that cannot be read must not seem to run.
        self.assertEqual((self.task()["spent"], self.task()["timed"]), (300, False))
        reply = self.json("done", "1", env=ME)
        self.assertEqual((reply["task"]["status"], reply["task"]["spent"]), ("done", 300))
        self.assertEqual(reply["notes"], ["The time worked on #1 could not be read, so it was not added."])

    def test_found_by_a_caller_with_another_config_folder(self):
        self.session(ME, 60)
        self.started()
        for config in (os.path.join(self.dir, "other"), ""):  # the panel does not have the agent's environment
            self.env["CLAUDE_CONFIG_DIR"] = config
            self.assertEqual((self.task()["spent"], self.task()["timed"]), (60, True))
        self.assertEqual(self.json("done", "1")["task"]["spent"], 60)

    def test_config_folder_is_kept_only_when_set(self):
        self.env["CLAUDE_CONFIG_DIR"] = ""
        self.assertNotIn("claude_dir", self.json("start", "1", env=ME)["task"]["worker"])

    def test_list_with_one_unreadable_session(self):
        self.session(OTHER, 30)
        self.run_cli("edit", "1", "--time", "5m")
        self.run_cli("start", "1", env=ME)
        self.add("U")
        self.run_cli("start", "2", env=OTHER)
        self.assertEqual([(t["title"], t["spent"]) for t in self.json("list")["tasks"]], [("T", 300), ("U", 0)])

    def test_broken_start_time(self):
        self.session(ME, 60)
        self.started()
        self.replace(r"timed_from: .*", "timed_from: soon")
        self.assertEqual(self.task()["spent"], 0)
        self.assertEqual(self.json("done", "1")["task"]["status"], "done")

    def test_other_agent_has_no_clock(self):
        task = self.json("start", "1", env={"AI_AGENT": "codex_1", "HC_TERMINAL_ID": "t1"})["task"]
        self.assertEqual((task["timed"], "timed_from" in task["worker"]), (False, False))

    def test_old_file(self):
        self.run_cli("start", "1", env=ME)
        self.replace(r"\n    timed_from: .*", "")
        reply = self.json("done", "1", env=ME)
        self.assertEqual((reply["task"]["spent"], reply["notes"]), (0, []))
        self.assertNotIn("spent", self.read())

    def test_spent_by_hand(self):
        for value in ("soon", "-5", "1.5", "[1]", "true"):
            self.run_cli("edit", "1", "--time", "5m")
            self.replace(r"spent: 300", "spent: %s" % value)
            before = self.read()
            error = self.json("done", "1", code=1)["error"]
            self.assertIn("spent", error["message"])
            self.assertEqual(error["line"], before[:before.index("spent")].count("\n") + 1)
            self.assertEqual(self.read(), before)
            self.replace(r"spent: .*", "spent: 300")

    def test_text_output(self):
        self.run_cli("edit", "1", "--time", "1:04:00")
        self.run_cli("done", "1")
        self.assertEqual(self.run_cli("list", "--all").stdout, "#1 [done] T (1h 04m)\n")
        self.assertEqual(self.run_cli("show", "1").stdout, "#1 [done] T (1h 04m)\n")
