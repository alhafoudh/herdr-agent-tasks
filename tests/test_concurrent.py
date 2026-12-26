import fcntl
import os
import subprocess
import sys
import time

from tests.helpers import BIN, CliTest


class Concurrent(CliTest):
    def spawn(self, *args):
        return subprocess.Popen([sys.executable, BIN, *args], cwd=self.dir, env=self.env,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8")

    def test_many_programs_changing_the_file_at_once(self):
        self.add(*["t%d" % n for n in range(1, 9)])
        running = []
        for n in range(1, 9):
            running += [self.spawn("add", "new%d" % n), self.spawn("edit", str(n), "-d", "text %d" % n),
                        self.spawn("move", str(n), "--top"), self.spawn("list", "--json")]
        for p in running:
            out, err = p.communicate(timeout=60)
            self.assertEqual(p.returncode, 0, out + err)
        tasks = {t["id"]: t for t in self.json("list")["tasks"]}
        self.assertEqual(sorted(tasks), list(range(1, 17)))
        for n in range(1, 9):
            self.assertEqual(tasks[n]["description"], "text %d\n" % n)
        self.assertEqual(sorted(t["title"] for i, t in tasks.items() if i > 8), ["new%d" % n for n in range(1, 9)])

    def test_first_add_race_creates_one_file(self):
        running = [self.spawn("add", "t%d" % n) for n in range(8)]
        for p in running:
            self.assertEqual(p.wait(60), 0)
            p.communicate()
        self.assertEqual(sorted(self.ids()), list(range(1, 9)))

    def test_a_change_waits_for_the_lock_and_reading_does_not(self):
        self.add("a")
        fd = os.open(os.path.dirname(self.path), os.O_RDONLY)
        self.addCleanup(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX)
        blocked = self.spawn("add", "b")
        time.sleep(0.5)
        self.assertIsNone(blocked.poll())
        self.assertEqual(self.ids(), [1])
        fcntl.flock(fd, fcntl.LOCK_UN)
        self.assertEqual(blocked.wait(30), 0)
        blocked.communicate()
        self.assertEqual(self.ids(), [1, 2])
