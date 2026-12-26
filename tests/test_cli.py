import os
from datetime import datetime

from tests.helpers import BIN, CliTest


class Cli(CliTest):
    def test_list_without_file_is_empty(self):
        r = self.json("list")
        self.assertEqual((r["path"], r["dir"], r["tasks"]), (None, self.dir, []))
        self.assertIn("No tasks", self.run_cli("list").stdout)
        self.assertFalse(os.path.exists(os.path.join(self.dir, ".claude")))

    def test_add_creates_file_and_prints_path(self):
        out = self.run_cli("add", "Fix login").stdout
        self.assertIn("#1", out)
        self.assertIn(self.path, out)
        self.assertNotIn(self.path, self.run_cli("add", "Second").stdout)
        self.assertEqual(self.json("list")["path"], self.path)

    def test_add_json(self):
        task = self.json("add", "Fix login", "-d", "text")["task"]
        self.assertEqual((task["id"], task["title"], task["status"], task["description"], task["worker"]),
                         (1, "Fix login", "open", "text\n", None))
        self.assertRegex(task["rev"], "^[0-9a-f]{8}$")

    def test_add_positions(self):
        self.add("a", "b", "c")
        self.run_cli("add", "d", "--top")
        self.run_cli("add", "e", "--before", "2")
        self.run_cli("add", "f", "--after", "#2")
        self.run_cli("add", "g", "--bottom")
        self.assertEqual(self.ids(), [4, 1, 5, 2, 6, 3, 7])

    def test_move(self):
        self.add("a", "b", "c", "d")
        for args, want in [(("4", "--top"), [4, 1, 2, 3]), (("4", "--bottom"), [1, 2, 3, 4]),
                           (("4", "--before", "2"), [1, 4, 2, 3]), (("1", "--after", "2"), [4, 2, 1, 3])]:
            self.run_cli("move", *args)
            self.assertEqual(self.ids(), want)
        self.run_cli("move", "1", "--before", "1", code=2)
        self.run_cli("move", "1", code=2)
        self.run_cli("move", "1", "--before", "9", code=4)
        self.assertEqual(self.ids(), [4, 2, 1, 3])

    def test_description_sources(self):
        want = "- a\n- b\n"
        with open(os.path.join(self.dir, "d.md"), "w") as f:
            f.write(want)
        for args, stdin in [(["--description=- a\n- b"], None), (["-d", "- a\n- b"], None),
                            (["--description", "- a\n- b"], None), (["-F", "-"], want), (["-F", "d.md"], None)]:
            self.assertEqual(self.json("add", "T", *args, stdin=stdin)["task"]["description"], want)
        self.assertEqual(self.json("add", "T", "-d", "--json")["task"]["description"], "--json\n")
        self.run_cli("add", "T", "-F", "missing.md", code=1)
        self.run_cli("add", "T", "-d", "a", "-F", "d.md", code=2)

    def test_edit_changes_only_given_fields(self):
        self.run_cli("add", "T", "-d", "text")
        self.assertEqual(self.json("edit", "1", "--title", "U")["task"]["description"], "text\n")
        task = self.json("edit", "1", "-d", "new")["task"]
        self.assertEqual((task["title"], task["description"]), ("U", "new\n"))
        self.assertEqual(self.json("edit", "1", "-d", "")["task"]["description"], "")
        self.run_cli("edit", "1", code=2)

    def test_expect(self):
        old = self.json("add", "T")["task"]["rev"]
        self.run_cli("edit", "1", "--title", "U", "--expect", old)
        before = self.read()
        r = self.json("edit", "1", "--title", "V", "--expect", old, code=3)
        self.assertEqual(r["error"]["code"], 3)
        self.assertEqual(self.read(), before)

    def test_status_commands(self):
        self.add("a", "b")
        for command, status in [("start", "in_progress"), ("hold", "hold"), ("open", "open"), ("done", "done")]:
            self.assertEqual(self.json(command, "1")["task"]["status"], status)
        self.assertEqual(self.ids(), [1, 2])

    def test_done_records_when(self):
        self.add("a")
        self.assertIsNone(self.json("show", "1")["task"]["done_at"])
        when = self.json("done", "1")["task"]["done_at"]
        self.assertIsNotNone(datetime.fromisoformat(when).tzinfo)
        self.assertEqual(self.json("list", "--all")["tasks"][0]["done_at"], when)
        # Marking it again is not finishing it again.
        with open(self.path, encoding="utf-8") as f:
            text = f.read()
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(text.replace(when, "2026-01-02T03:04:05+01:00"))
        self.assertEqual(self.json("done", "1")["task"]["done_at"], "2026-01-02T03:04:05+01:00")
        self.assertIsNone(self.json("open", "1")["task"]["done_at"])
        self.assertNotIn("done_at", self.read())

    def test_start_refuses_held_task(self):
        self.add("a")
        self.run_cli("hold", "1")
        r = self.run_cli("start", "1", code=1)
        self.assertEqual(r.stderr.strip(), "Task #1 is on hold. Open it first.")
        self.assertEqual(self.json("show", "1")["task"]["status"], "hold")

    def test_ids_accept_hash(self):
        self.add("a")
        self.assertEqual(self.json("show", "#1"), self.json("show", "1"))
        self.run_cli("show", "7", code=4)
        self.run_cli("show", "x", code=2)

    def test_list_text(self):
        self.add("Fix login", "Plain", "Held", "Finished")
        self.run_cli("start", "1")
        self.run_cli("hold", "3")
        self.run_cli("done", "4")
        self.assertEqual(self.run_cli("list").stdout.splitlines(),
                         ["#1 [in progress] Fix login", "#2 Plain", "#3 [hold] Held"])
        self.assertEqual(self.run_cli("list", "--all").stdout.splitlines()[-1], "#4 [done] Finished")

    def test_show_text(self):
        self.run_cli("add", "T", "-d", "- a\n- b")
        self.run_cli("hold", "1")
        self.assertEqual(self.run_cli("show", "1").stdout, "#1 [hold] T\n\n- a\n- b\n")

    def test_rm_and_clear_done(self):
        self.add("a", "b", "c", "d")
        self.assertEqual(self.json("rm", "1")["task"]["title"], "a")
        self.run_cli("done", "2")
        self.run_cli("done", "4")
        self.assertIn("2", self.run_cli("clear-done").stdout)
        self.assertEqual(self.ids(), [3])
        self.add("e")
        self.assertEqual(self.ids(), [3, 5])

    def test_path_and_dir(self):
        sub = os.path.join(self.dir, "sub")
        os.mkdir(sub)
        self.run_cli("path", code=1)
        self.add("a")
        self.assertEqual(self.run_cli("path", cwd=sub).stdout.strip(), self.path)
        self.assertEqual(self.json("list", "--dir", self.dir, cwd="/")["tasks"][0]["id"], 1)
        self.run_cli("list", "--dir", "/no/such/dir", code=1)

    def test_changing_without_a_file(self):
        self.run_cli("done", "1", code=4)
        self.assertFalse(os.path.exists(os.path.join(self.dir, ".claude")))

    def test_title_rules(self):
        self.run_cli("add", "  ", code=2)
        self.assertEqual(self.json("add", "a\n b")["task"]["title"], "a b")
        self.assertEqual(self.json("add", "a \x07 b")["task"]["title"], "a b")
        self.run_cli("edit", "1", "--title", "", code=2)

    def test_hand_written_tasks_get_saved_ids(self):
        self.add("a")
        with open(self.path, "a") as f:
            f.write("- title: by hand\n")
        self.assertEqual(self.ids(), [1, 2])
        self.assertIn("id: 2", self.read())

    def test_bad_file(self):
        self.add("a")
        with open(self.path, "w") as f:
            f.write("tasks:\n- id: 1\n  title: [\n")
        r = self.json("add", "b", code=1)
        self.assertEqual(r["error"]["line"], 4)
        self.assertIn("line 4", self.run_cli("list", code=1).stderr)

    def test_usage_errors(self):
        self.run_cli(code=2)
        self.run_cli("nope", code=2)

    def test_runs_through_a_symlink(self):
        link = os.path.join(self.dir, "ht")
        os.symlink(BIN, link)
        self.run_cli("add", "a", bin=link)
        self.assertEqual(self.ids(), [1])
