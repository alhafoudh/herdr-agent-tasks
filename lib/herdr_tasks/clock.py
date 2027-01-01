"""How long a Claude Code session has worked, read from its session file. Waiting for the user
is not work: between turns, on a question, or on a permission prompt."""

import glob
import json
import mmap
import os
import re
from datetime import datetime

QUESTIONS = ("AskUserQuestion", "ExitPlanMode")
ASKING = ("default", "acceptEdits", "plan")  # the modes that ask before a command runs
LEFT = 30 * 60  # seconds of silence before a prompt after which the session was not running
FORMS = "Write the time as 1h 20m, 90m, 45s, 1:20:00, or a number of minutes."


def find(session, env):
    """The session's file. It has several after a move to another folder: the newest is in use."""
    home = env.get("CLAUDE_CONFIG_DIR") or os.path.join(env.get("HOME") or os.path.expanduser("~"), ".claude")
    found = glob.glob(os.path.join(glob.escape(home), "projects", "*", glob.escape(session) + ".jsonl"))
    return max(found, key=os.path.getmtime, default=None)


def worked(path, start, until, working=False):
    """Whole seconds worked from `start` on, or None when the file says nothing we understand.
    A turn without an end goes on until `until`, or if that is None, to the last record.
    `working`: the agent is known to work, so a prompt without an answer yet counts too."""
    try:
        with open(path, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
            f.seek(_turn_before(data, start.timestamp()))
            turns = _turns(f, until.timestamp() if until else 0, working)
    except (OSError, ValueError):  # ValueError: an empty file
        return None
    return None if turns is None else int(sum(turn.worked(start.timestamp()) for turn in turns))


# Records

def _record(line):
    """The record, with its `time` if it has one. None for a subagent's, and for a line that is
    no record, such as one still being written."""
    try:
        record = json.loads(line)
    except ValueError:
        return None
    if not isinstance(record, dict) or record.get("isSidechain"):
        return None
    try:
        record["time"] = datetime.fromisoformat(record["timestamp"].replace("Z", "+00:00")).timestamp()
    except (ValueError, KeyError, AttributeError):
        record.pop("time", None)
    return record


def _blocks(record):
    message = record.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


def _turn_before(data, start):
    """Where to begin reading: after the last turn that ended before `start`."""
    at = len(data)
    while True:
        at = data.rfind(b'"turn_duration"', 0, at)
        if at < 0:
            return 0
        begin, end = data.rfind(b"\n", 0, at) + 1, data.find(b"\n", at)
        record = _record(data[begin:end if end >= 0 else len(data)])
        if record and record.get("subtype") == "turn_duration" and record.get("time", start + 1) <= start:
            return begin  # with this record, which shows that the format is understood
        at = begin


# Turns

class _Turn:
    def __init__(self, prompt, away):
        self.prompt, self.begin = prompt, away[0] if away else prompt
        self.end = self.duration = None
        self.waits, self.gaps, self.runs = [], [], []
        self.asked, self.called, self.running = {}, {}, {}
        self.silence(self.begin, prompt)

    def silence(self, since, prompt):
        """Nothing was written from `since` until a prompt. When that is long, Claude was quit
        in mid-turn and resumed."""
        if prompt - since > LEFT:
            self.waits.append((since, prompt))

    def close(self, end, duration=None):
        self.end, self.duration = end, duration
        self.waits += [(since, end) for since in self.asked.values()]
        self.runs += [(since, end) for since in self.running.values()]

    def worked(self, start):
        begin = max(self.begin, start)
        if self.end <= begin:
            return 0
        if self.duration is not None and start <= self.begin:
            return min(self.end - begin, self.duration)  # already without the waits
        waits = self.waits + [part for gap in self.gaps for part in _without(gap, self.runs)]
        left = self.end - begin - _length([(max(a, begin), b) for a, b in waits])
        return left if self.duration is None else min(left, self.duration)


def _turns(lines, until, working):
    turns, turn, last, mode = [], None, None, None
    prompt = None  # when the message came that the next turn answers
    away = None  # (end, duration) of the last turn, if it left background agents working
    for line in lines:
        record = _record(line)
        if not record:
            continue
        mode = record.get("permissionMode") or mode
        if "time" not in record:
            continue
        kind, time = record.get("type"), record["time"]
        if kind not in ("assistant", "user", "system", "call-started"):
            continue
        before, last = last, time
        if kind == "assistant":
            # Only an answer opens a turn: /model and the like leave a user record too.
            if not turn:
                turn = _Turn(prompt or time, away)
                turns.append(turn)
            if record.get("isApiErrorMessage"):  # the end: no turn_duration follows
                turn.close(time)
                turn = prompt = away = None
                continue
            for block in _blocks(record):
                if block.get("type") != "tool_use":
                    continue
                if block.get("name") in QUESTIONS:
                    turn.asked[block.get("id")] = time
                elif mode in ASKING:
                    turn.called[block.get("id")] = time
        elif kind == "call-started":
            call = record.get("toolUseId")
            if turn:
                if call in turn.called:  # until here it waited for permission, or for another command
                    turn.gaps.append((turn.called.pop(call), time))
                turn.running[call] = time
        elif kind == "user":
            prompt = time
            for block in _blocks(record) if turn else ():
                if block.get("type") == "tool_result":
                    call = block.get("tool_use_id")
                    turn.called.pop(call, None)  # not every start is recorded, so this says nothing
                    if call in turn.asked:
                        turn.waits.append((turn.asked.pop(call), time))
                    if call in turn.running:
                        turn.runs.append((turn.running.pop(call), time))
                elif str(block.get("text")).startswith("[Request interrupted by user"):
                    turn.close(time)
                    turn = prompt = away = None
                    break
                else:
                    turn.silence(before, time)
        elif record.get("subtype") == "turn_duration":
            duration = record.get("durationMs")
            duration = total = duration / 1000 if isinstance(duration, (int, float)) else None
            if turn:
                if away and duration is not None:
                    if duration >= away[1]:
                        duration -= away[1]  # it still counts from the first turn
                    else:
                        turn.begin = turn.prompt  # a new count: nobody was working in between
                turn.close(time, duration)
            away = (time, total or 0) if record.get("pendingBackgroundAgentCount") else None
            turn = prompt = None
    if last is None:
        return None
    if working and prompt and not turn:
        turn = _Turn(prompt, away)
        turns.append(turn)
    if turn:
        turn.close(max(until, last))
    return turns


# Spans of time, as (begin, end)

def _merged(spans):
    out = []
    for begin, end in sorted(s for s in spans if s[0] < s[1]):
        if out and begin <= out[-1][1]:
            out[-1] = (out[-1][0], max(end, out[-1][1]))
        else:
            out.append((begin, end))
    return out


def _length(spans):
    return sum(end - begin for begin, end in _merged(spans))


def _without(span, others):
    """The parts of `span` outside all `others`."""
    parts, (begin, end) = [], span
    for a, b in _merged(others):
        if a >= end:
            break
        if a > begin:
            parts.append((begin, a))
        begin = max(begin, b)
    return parts + [(begin, end)] if begin < end else parts


# Durations as text

def parse(text):
    """Seconds from what a person writes."""
    text = text.strip().lower()
    clock = re.fullmatch(r"(\d+):([0-5]\d):([0-5]\d)", text)
    units = re.fullmatch(r"(?:(\d+)\s*h)?\s*(?:(\d+)\s*m)?\s*(?:(\d+)\s*s)?", text)
    if re.fullmatch(r"\d+", text):
        return int(text) * 60
    if not text or not (clock or units):
        raise ValueError(FORMS)
    hours, minutes, seconds = (int(n or 0) for n in (clock or units).groups())
    return hours * 3600 + minutes * 60 + seconds


def brief(seconds):
    if seconds < 60:
        return "%ds" % seconds
    hours, minutes = seconds // 3600, seconds // 60 % 60
    return "%dh %02dm" % (hours, minutes) if hours else "%dm" % minutes
