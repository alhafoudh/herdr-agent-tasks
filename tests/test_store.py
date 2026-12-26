import multiprocessing
import os
import random
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "lib")]

from herdr_tasks import store


def add_one(args):
    path, n = args

    def fn(doc):
        task = {"id": store.new_id(doc), "title": "t%d" % n, "status": "open"}
        doc.tasks.append(task)
        return task["id"]

    return store.change(path, fn)


class StoreTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = os.path.realpath(tmp.name)
        os.mkdir(os.path.join(self.dir, ".claude"))
        self.path = os.path.join(self.dir, ".claude", "tasks.yml")

    def write(self, text):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(text)

    def read(self):
        with open(self.path, encoding="utf-8") as f:
            return f.read()

    def round_trip(self, description):
        text = store.dumps({"next_id": 2, "tasks": [
            {"id": 1, "title": "T", "status": "open", "description": description},
        ]})
        self.write(text)
        return text, store.load(self.path).tasks[0].get("description")

    def test_description_is_always_a_block(self):
        for d in ["one line", "a  \nb", "\ta\nb", "  a\nb", "- x: 1", "---\nx", "\U0001F600 č\nb"]:
            with self.subTest(d):
                text, back = self.round_trip(d)
                self.assertIn("description: |", text)
                self.assertEqual(back, d + "\n")

    def test_random_text_round_trip(self):
        rnd = random.Random(1)
        for _ in range(2000):
            d = "".join(rnd.choice(list("a \t\n#:-\"\\|č") + ["\U0001F600"]) for _ in range(rnd.randint(1, 14)))
            if not d.strip():
                continue
            text, back = self.round_trip(d)
            self.assertIn("description: |", text, repr(d))
            self.assertEqual(back, d.rstrip("\n") + "\n", repr(d))

    def test_cleanup(self):
        self.assertEqual(self.round_trip("a\r\nb\x1b[0m")[1], "a\nb[0m\n")
        for blank in ["", " \n \n"]:
            text, back = self.round_trip(blank)
            self.assertNotIn("description", text)
            self.assertIsNone(back)

    def test_titles_stay_text(self):
        for title in ["2026", "yes", "1.0", "null", "2026-12-26", "# x", "a: b"]:
            self.write(store.dumps({"tasks": [{"id": 1, "title": title}]}))
            self.assertEqual(store.load(self.path).tasks[0]["title"], title)
        for raw in ["2026", "yes", "1.0", "2026-12-26"]:
            self.write("tasks:\n- id: 1\n  title: %s\n" % raw)
            self.assertEqual(store.load(self.path).tasks[0]["title"], raw)

    def test_empty_files(self):
        for text in ["", "tasks:", "tasks: []", "# just a note\n"]:
            self.write(text)
            self.assertEqual(store.load(self.path).tasks, [])

    def test_bad_files_are_reported_and_kept(self):
        cases = [
            ("tasks:\n- id: 1\n  title: [\n", None),
            ("tasks:\n- id: 1\n  title: a\n- id: 2\n", 4),
            ("tasks:\n- id: 1\n  title: a\n  status: later\n", 2),
            ("tasks: nope\n", 1),
            ("- a\n", 1),
            ("tasks:\n- just text\n", 2),
        ]
        for text, line in cases:
            with self.subTest(text):
                self.write(text)
                with self.assertRaises(store.TaskError) as e:
                    store.change(self.path, lambda doc: doc.tasks.clear())
                self.assertEqual(e.exception.code, 1)
                self.assertIsNotNone(e.exception.line)
                if line:
                    self.assertEqual(e.exception.line, line)
                self.assertEqual(self.read(), text)

    def test_unknown_fields_survive(self):
        self.write("team: web\ntasks:\n- id: 1\n  title: a\n  link: http://x\n")
        store.change(self.path, lambda doc: doc.tasks[0].update(title="b"))
        doc = store.load(self.path)
        self.assertEqual(doc.data["team"], "web")
        self.assertEqual(doc.tasks[0]["link"], "http://x")
        self.assertEqual(doc.tasks[0]["title"], "b")

    def test_ids(self):
        self.write("tasks:\n- title: a\n- id: 5\n  title: b\n- id: 5\n  title: c\n")
        doc = store.load(self.path)
        self.assertEqual([t["id"] for t in doc.tasks], [6, 5, 7])
        self.assertEqual(len(doc.notes), 1)
        self.assertIn("#5", doc.notes[0])
        self.write("next_id: 2\ntasks:\n- id: 9\n  title: a\n")
        self.assertEqual(add_one((self.path, 0)), 10)
        store.change(self.path, lambda doc: doc.tasks.pop())
        self.assertEqual(add_one((self.path, 0)), 11)

    def test_get(self):
        self.write("tasks:\n- id: 1\n  title: a\n")
        doc = store.load(self.path)
        self.assertEqual(doc.get(1)["title"], "a")
        with self.assertRaises(store.TaskError) as e:
            doc.get(2)
        self.assertEqual(e.exception.code, 4)

    def test_find(self):
        deep = os.path.join(self.dir, "app", "models")
        os.makedirs(deep)
        with mock.patch.dict(os.environ, {"HOME": self.dir}):
            self.write("tasks: []\n")
            self.assertIsNone(store.find(deep))
            self.assertEqual(store.find(self.dir), self.path)
        with mock.patch.dict(os.environ, {"HOME": "/nowhere"}):
            self.assertEqual(store.find(deep), self.path)
            near = os.path.join(self.dir, "app", ".claude")
            os.mkdir(near)
            self.assertEqual(store.find(deep), self.path)
            open(os.path.join(near, "tasks.yml"), "w").close()
            self.assertEqual(store.find(deep), os.path.join(near, "tasks.yml"))

    def test_symlink_kept(self):
        target = os.path.join(self.dir, "real.yml")
        with open(target, "w") as f:
            f.write("tasks: []\n")
        os.symlink(target, self.path)
        add_one((self.path, 1))
        self.assertTrue(os.path.islink(self.path))
        self.assertEqual(len(store.load(target).tasks), 1)

    def test_file_mode_kept_and_no_leftovers(self):
        self.write("tasks: []\n")
        os.chmod(self.path, 0o640)
        add_one((self.path, 1))
        self.assertEqual(os.stat(self.path).st_mode & 0o777, 0o640)
        self.assertEqual(os.listdir(os.path.dirname(self.path)), ["tasks.yml"])

    def test_parallel_adds(self):
        with multiprocessing.get_context("spawn").Pool(20) as pool:
            ids = pool.map(add_one, [(self.path, n) for n in range(20)], chunksize=1)
        self.assertEqual(sorted(ids), list(range(1, 21)))
        self.assertEqual(len(store.load(self.path).tasks), 20)

    def test_rev(self):
        a = {"title": "a", "description": "b\n", "status": "open"}
        self.assertEqual(store.rev(a), store.rev(dict(a, status="hold")))
        self.assertNotEqual(store.rev(a), store.rev(dict(a, description="c\n")))
        self.assertRegex(store.rev({"title": "a"}), r"^[0-9a-f]{8}$")


if __name__ == "__main__":
    unittest.main()
