import os

from tests.helpers import ROOT, CliTest


class Skill(CliTest):
    def setUp(self):
        super().setUp()
        self.link = os.path.join(self.dir, ".claude", "skills", "herdr-tasks")

    def status(self):
        return self.run_cli("skill", "status").stdout.strip()

    def test_on_and_off(self):
        self.assertEqual(self.status(), "off")
        self.run_cli("skill", "on")
        self.run_cli("skill", "on")
        self.assertEqual(self.status(), "on")
        self.assertEqual(os.path.realpath(self.link), os.path.join(ROOT, "skills", "herdr-tasks"))
        self.assertTrue(os.path.isfile(os.path.join(self.link, "SKILL.md")))
        self.run_cli("skill", "off")
        self.run_cli("skill", "off")
        self.assertEqual(self.status(), "off")
        self.assertFalse(os.path.lexists(self.link))

    def test_leaves_something_else_alone(self):
        os.makedirs(self.link)
        self.run_cli("skill", "off", code=1)
        self.run_cli("skill", "on", code=1)
        self.assertTrue(os.path.isdir(self.link))
        os.rmdir(self.link)
        os.symlink("/tmp", self.link)
        self.run_cli("skill", "off", code=1)
        self.assertEqual(os.readlink(self.link), "/tmp")

    def test_hold_rule_is_in_the_skill(self):
        with open(os.path.join(ROOT, "skills", "herdr-tasks", "SKILL.md"), encoding="utf-8") as f:
            self.assertIn("Never execute a task in `hold` status", f.read())
