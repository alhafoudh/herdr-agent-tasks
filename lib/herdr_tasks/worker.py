"""Which agent is working on a task: its session and its Herdr terminal."""

import json
import os
import subprocess
from datetime import datetime

from . import store


def current(env, cwd):
    """The agent running this program, from its environment. None outside of one."""
    found = {
        "agent": env.get("AI_AGENT", "").split("_")[0],
        "session": env.get("CLAUDE_CODE_SESSION_ID"),
        "terminal": env.get("HC_TERMINAL_ID"),
        "pid": env.get("CLAUDE_PID"),  # tells it from a later agent in the same terminal
    }
    found = {k: v for k, v in found.items() if v}
    if not found:
        return None
    return dict(found, dir=cwd, since=store.now())


def is_caller(worker, env):
    """A session keeps its id when it is resumed in another terminal, so that decides first."""
    if worker.get("session") and env.get("CLAUDE_CODE_SESSION_ID"):
        return worker["session"] == env["CLAUDE_CODE_SESSION_ID"]
    return bool(worker.get("terminal")) and worker["terminal"] == env.get("HC_TERMINAL_ID")


def moved(worker, env):
    """Whether the caller's session now runs in another terminal or process: it was resumed."""
    now = {"terminal": env.get("HC_TERMINAL_ID"), "pid": env.get("CLAUDE_PID")}
    return any(value and value != worker.get(key) for key, value in now.items())


def working_until(worker):
    """Until when the agent has been working: now, or the moment it began to wait for the user.
    None when it does not run any more. And whether it is known to work now."""
    try:
        os.kill(int(worker["pid"]), 0)
    except PermissionError:
        pass
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        return None, False
    now = datetime.now().astimezone()
    try:
        reply = subprocess.run(["hc", "get", worker["terminal"], "--json"], timeout=3,
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        terminal = json.loads(reply.stdout)
        if terminal["status"]["state"] == "working":
            return now, True
        return min(now, datetime.fromtimestamp(terminal["status_ms"] / 1000).astimezone()), False
    except (KeyError, TypeError, ValueError, OverflowError, OSError, subprocess.SubprocessError):
        return now, False  # not in Herdr


def name(worker):
    label = worker.get("agent") or "an agent"
    return "%s (%s)" % (label, worker["terminal"]) if worker.get("terminal") else label


def saw(task):
    """The worker now knows the task as it is, including that it is on hold."""
    if task["status"] == "hold":
        task.pop("worker", None)
    elif "worker" in task:
        task["worker"]["seen"] = store.rev(task)
