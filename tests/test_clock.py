import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from tests.helpers import ROOT

sys.path.insert(0, os.path.join(ROOT, "lib"))

from herdr_tasks import clock  # noqa: E402

ZERO = datetime(2027, 1, 1, 10, 0, 0, tzinfo=timezone.utc)


def at(seconds):
    return ZERO + timedelta(seconds=seconds)


def record(seconds, type, **fields):
    return dict({"type": type, "isSidechain": False,
                 "timestamp": at(seconds).strftime("%Y-%m-%dT%H:%M:%S.000Z")}, **fields)


def prompt(seconds, text="do it"):
    return record(seconds, "user", message={"role": "user", "content": text})


def says(seconds, **fields):
    return record(seconds, "assistant", message={"content": [{"type": "text", "text": "ok"}]}, **fields)


def use(seconds, id, name="Bash"):
    return record(seconds, "assistant", message={"content": [{"type": "tool_use", "id": id, "name": name}]})


def started(seconds, id):
    return {k: v for k, v in record(seconds, "call-started", toolUseId=id).items() if k != "isSidechain"}


def result(seconds, id):
    return record(seconds, "user", message={"content": [{"type": "tool_result", "tool_use_id": id, "content": "x"}]})


def end(seconds, duration=None):
    extra = {} if duration is None else {"durationMs": duration * 1000}
    return record(seconds, "system", subtype="turn_duration", **extra)


def mode(name):
    return {"type": "permission-mode", "permissionMode": name}


class Worked(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = os.path.join(tmp.name, "s.jsonl")

    def worked(self, *records, start=0, now=1000, alive=False, working=False, tail=""):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("".join(json.dumps(r) + "\n" for r in records) + tail)
        return clock.worked(self.path, at(start), at(now) if alive or working else None, working)

    def test_prompt_without_an_answer_yet(self):
        before = (prompt(0), says(1), end(60), prompt(970))
        self.assertEqual(self.worked(*before, working=True), 90)
        self.assertEqual(self.worked(*before, alive=True), 60)  # it may be /model, which has no answer

    def test_session_left_in_mid_turn_and_resumed_much_later(self):
        night = (prompt(0), use(10, "a"), prompt(50000), says(50005))
        self.assertEqual(self.worked(*night, now=50100, alive=True), 110)
        self.assertEqual(self.worked(*night, end(50100), start=5), 105)

    def test_long_command_is_work(self):
        long = (prompt(0), use(10, "a"), result(5000, "a"))
        self.assertEqual(self.worked(*long, now=5100, alive=True), 5100)
        stop = record(5000, "user", message={"content": [{"type": "text", "text": "[Request interrupted by user]"}]})
        self.assertEqual(self.worked(prompt(0), use(10, "a"), stop), 5000)

    def test_back_long_after_background_agents_began(self):
        later = (*self.AWAY, prompt(50000), says(50005))
        self.assertEqual(self.worked(*later, now=50100, alive=True), 200)

    def test_one_turn(self):
        self.assertEqual(self.worked(prompt(10), says(15), end(70)), 60)

    def test_waiting_between_turns_is_left_out(self):
        self.assertEqual(self.worked(prompt(10), says(15), end(70), prompt(500), says(501), end(530)), 90)

    def test_start_in_the_middle_of_a_turn(self):
        self.assertEqual(self.worked(prompt(0), says(1), end(100), start=40), 60)

    def test_time_set_between_turns(self):
        self.assertEqual(self.worked(prompt(0), says(1), end(50), prompt(200), says(201), end(230), start=100), 30)

    def test_interrupt_ends_a_turn(self):
        stop = record(40, "user", message={"content": [{"type": "text", "text": "[Request interrupted by user for tool use]"}]})
        self.assertEqual(self.worked(prompt(10), says(12), stop, alive=True), 30)

    def test_open_turn_of_a_running_agent(self):
        self.assertEqual(self.worked(prompt(900), says(910), alive=True), 100)

    def test_open_turn_of_a_dead_agent(self):
        self.assertEqual(self.worked(prompt(900), says(910)), 10)

    def test_a_finished_turn_has_its_own_duration(self):
        self.assertEqual(self.worked(prompt(10), says(15), end(110, duration=40)), 40)

    def test_a_duration_longer_than_the_turn_is_not_believed(self):
        self.assertEqual(self.worked(prompt(10), says(15), end(70, duration=5000)), 60)

    def test_a_turn_begun_before_start_is_capped_at_its_duration(self):
        self.assertEqual(self.worked(prompt(0), says(1), end(100, duration=30), start=40), 30)

    def test_question_is_waiting(self):
        self.assertEqual(self.worked(prompt(0), use(20, "q", "AskUserQuestion"), result(70, "q"), end(100)), 50)

    def test_unanswered_question_is_waiting(self):
        self.assertEqual(self.worked(prompt(0), use(20, "q", "AskUserQuestion"), alive=True), 20)

    def test_permission_prompt_is_waiting(self):
        self.assertEqual(self.worked(mode("default"), prompt(0), use(20, "a"), started(50, "a"), result(60, "a"), end(100)), 70)

    def test_a_call_without_a_recorded_start_is_work(self):
        # Claude doesn't record the start of every command, `sleep` for one.
        before = (mode("default"), prompt(0), use(1, "a"), started(1, "a"), result(2, "a"))
        self.assertEqual(self.worked(*before, use(20, "b"), alive=True), 1000)
        self.assertEqual(self.worked(*before, use(20, "b"), result(60, "b"), end(100)), 100)

    def test_gap_in_auto_mode_is_work(self):
        self.assertEqual(self.worked(mode("auto"), prompt(0), use(20, "a"), started(50, "a"), result(60, "a"), end(100)), 100)

    def test_gap_behind_another_command_is_work(self):
        self.assertEqual(self.worked(mode("default"), prompt(0), use(10, "a"), started(10, "a"), use(20, "b"),
                                     result(50, "a"), started(50, "b"), result(60, "b"), end(100)), 100)

    def test_old_version_without_call_started(self):
        self.assertEqual(self.worked(mode("default"), prompt(0), use(20, "a"), result(60, "a"), end(100)), 100)

    def test_overlapping_waits_count_once(self):
        self.assertEqual(self.worked(prompt(0), use(20, "p", "AskUserQuestion"), use(40, "q", "AskUserQuestion"),
                                     result(60, "p"), result(80, "q"), end(100)), 40)

    def test_message_during_a_turn(self):
        self.assertEqual(self.worked(prompt(0), says(1), prompt(50), says(51), end(100)), 100)

    def test_subagent_records_are_ignored(self):
        self.assertEqual(self.worked(prompt(0), says(1), end(10), says(500, isSidechain=True), alive=True), 10)

    def test_local_command_opens_no_turn(self):
        self.assertEqual(self.worked(prompt(0), says(1), end(10), prompt(300, "/model"), alive=True), 10)

    def test_api_error_ends_a_turn(self):
        self.assertEqual(self.worked(prompt(0), says(1), says(50, isApiErrorMessage=True),
                                     prompt(900), says(901), end(930, duration=30)), 80)

    def test_going_on_after_an_api_error(self):
        self.assertEqual(self.worked(prompt(0), says(1), says(50, isApiErrorMessage=True), says(60), end(100)), 90)

    # Claude's own background agents work on the task too, and its duration goes on with them.
    AWAY = (prompt(0), says(1), dict(end(100, duration=100), pendingBackgroundAgentCount=1))

    def test_background_agents_are_work(self):
        back = record(300, "user", origin={"kind": "task-notification"}, message={"content": "<task-notification>"})
        self.assertEqual(self.worked(*self.AWAY, back, says(301), end(310, duration=310)), 310)
        self.assertEqual(self.worked(*self.AWAY, back, says(301), now=320, alive=True), 320)
        self.assertEqual(self.worked(*self.AWAY, back, says(301), end(310, duration=310), start=100), 210)

    def test_waiting_for_the_user_next_to_a_background_agent(self):
        asked = record(300, "user", origin={"kind": "human"}, message={"content": "and?"})
        self.assertEqual(self.worked(*self.AWAY, asked, says(301), end(310, duration=10)), 110)

    def test_half_written_last_line(self):
        self.assertEqual(self.worked(prompt(0), says(1), end(10), tail='{"type":"assi'), 10)

    def test_nothing_since_start(self):
        self.assertEqual(self.worked(prompt(0), says(1), end(10), start=50), 0)

    def test_unknown_format(self):
        self.assertIsNone(self.worked({"kind": "turn", "t": 1}, {"kind": "end", "t": 2}))

    def test_missing_file(self):
        self.assertIsNone(clock.worked("/nope.jsonl", at(0), at(1)))

    def test_empty_file(self):
        self.assertIsNone(self.worked())


class Find(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = tmp.name

    def file(self, config, project, changed):
        path = os.path.join(self.home, config, "projects", project, "s1.jsonl")
        os.makedirs(os.path.dirname(path))
        open(path, "w").close()
        os.utime(path, (changed, changed))
        return path

    def test_find_takes_the_newest(self):
        newer = self.file(".claude", "a", 200)
        self.file(".claude", "b", 100)
        self.assertEqual(clock.find("s1", {"HOME": self.home}), newer)

    def test_find_uses_the_config_dir(self):
        self.file(".claude", "a", 200)
        path = self.file("other", "a", 100)
        self.assertEqual(clock.find("s1", {"HOME": self.home, "CLAUDE_CONFIG_DIR": os.path.join(self.home, "other")}), path)

    def test_find_nothing(self):
        self.assertIsNone(clock.find("s1", {"HOME": self.home}))
        self.file(".claude", "a", 1)
        self.assertIsNone(clock.find("*", {"HOME": self.home}))


class Durations(unittest.TestCase):
    def test_parse(self):
        for text, seconds in {"1h 20m": 4800, "1h20m": 4800, "90m": 5400, "45s": 45, "1:20:00": 4800,
                              "90": 5400, "0": 0, " 1H 04m 07s ": 3847}.items():
            self.assertEqual(clock.parse(text), seconds, text)
        for text in ("", "-5", "soon", "1:99:00", "1.5h", "20m 1h"):
            with self.assertRaises(ValueError, msg=text):
                clock.parse(text)

    def test_brief(self):
        self.assertEqual([clock.brief(s) for s in (3840, 720, 45, 360000)], ["1h 04m", "12m", "45s", "100h 00m"])


if __name__ == "__main__":
    unittest.main()
