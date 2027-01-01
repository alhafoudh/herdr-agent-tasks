"""The herdr-tasks command line."""

import argparse
import json
import os
import sys
from datetime import datetime

from . import clock, store, worker
from .store import TaskError

SKILL = os.path.realpath(os.path.join(os.path.dirname(__file__), "..", "..", "skills", "herdr-tasks"))
TEXT_OPTIONS = {"-d": "--description", "--description": "--description", "--title": "--title", "--time": "--time"}


# Arguments

def _task_id(text):
    number = text[1:] if text.startswith("#") else text
    if not number.isdigit():
        raise argparse.ArgumentTypeError("%r is not a task number" % text)
    return int(number)


def _parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="print JSON")
    common.add_argument("--dir", default=".", help="start here instead of the current directory")

    parser = argparse.ArgumentParser(
        prog="herdr-tasks", allow_abbrev=False,
        description="The task list of a project, kept in .claude/tasks.yml. The order is the priority.")
    commands = parser.add_subparsers(dest="command", metavar="command", required=True)

    def command(name, fn, help):
        sub = commands.add_parser(name, parents=[common], help=help, description=help, allow_abbrev=False)
        sub.set_defaults(fn=fn)
        return sub

    def with_id(sub):
        sub.add_argument("id", type=_task_id, help="task number, 12 or '#12'")
        return sub

    def with_description(sub):
        group = sub.add_mutually_exclusive_group()
        group.add_argument("-d", "--description", metavar="TEXT", help="markdown")
        group.add_argument("-F", "--file", help="read the description from a file, - for standard input")

    def with_position(sub, required):
        group = sub.add_mutually_exclusive_group(required=required)
        group.add_argument("--top", action="store_true")
        group.add_argument("--bottom", action="store_true")
        group.add_argument("--before", type=_task_id, metavar="ID")
        group.add_argument("--after", type=_task_id, metavar="ID")

    command("list", _list, "Show the tasks in order.").add_argument(
        "--all", action="store_true", help="include done tasks")
    with_id(command("show", _show, "Show one task in full."))

    add = command("add", _add, "Add a task, at the bottom unless told otherwise.")
    add.add_argument("title")
    with_description(add)
    with_position(add, required=False)

    edit = with_id(command("edit", _edit, "Change the title, the description or the time worked."))
    edit.add_argument("--title")
    with_description(edit)
    edit.add_argument("--time", help="time worked so far: 1h 20m, 90m, 45s, 1:20:00, or minutes")
    edit.add_argument("--expect", metavar="REV", help="refuse if the task has changed since this rev")

    with_position(with_id(command("move", _move, "Change the place of a task in the list.")), required=True)
    with_id(command("open", _status("open"), "Mark a task as open."))
    start = with_id(command("start", _status("in_progress"), "Mark a task as in progress, by this agent."))
    start.add_argument("--no-worker", action="store_true", help="do not record who is working on it")
    with_id(command("hold", _status("hold"), "Put a task on hold: it must not be worked on."))
    with_id(command("done", _status("done"), "Mark a task as done."))
    with_id(command("rm", _rm, "Delete a task."))
    command("clear-done", _clear_done, "Delete all done tasks.")
    command("path", _path, "Print the file in use.")
    skill = command("skill", _skill, "Switch the agent skill on or off for this directory.")
    skill.add_argument("action", choices=("on", "off", "status"))
    with_id(command("told", _told, "Record that the agent knows the task as it is now (used by the panel)."))
    return parser


def _join_text(argv):
    """`-d "- a list"` as one argument, so text that starts with a dash is never an option."""
    out, args = [], iter(argv)
    for arg in args:
        if arg == "--":
            return out + [arg] + list(args)
        if arg in TEXT_OPTIONS:
            value = next(args, None)
            arg = arg if value is None else "%s=%s" % (TEXT_OPTIONS[arg], value)
        out.append(arg)
    return out


# The file in use

class _Place:
    def __init__(self, start):
        self.start = os.path.abspath(start)
        if not os.path.isdir(self.start):
            raise TaskError("There is no directory %s." % self.start)
        self.found = store.find(self.start)
        self.path = self.found or os.path.join(self.start, store.FILE)
        self.dir = os.path.dirname(os.path.dirname(self.path))

    def read(self):
        if not self.found:
            return store.Doc({"next_id": 1, "tasks": []})
        doc = store.load(self.path)
        if doc.repaired:  # keep the numbers just given out
            doc = self.change(lambda fresh: fresh)
        return doc

    def change(self, fn):
        return store.change(self.path, fn)

    def change_task(self, args, fn):
        """Runs fn(doc, task) on one task and returns the reply about it."""
        if not self.found:
            raise TaskError("There is no task #%d." % args.id, code=4)

        def apply(doc):
            task = doc.get(args.id)
            notes = fn(doc, task) or []
            return self.reply(task, doc.notes + notes)

        return self.change(apply)

    def reply(self, task, notes=()):
        return {"path": self.path, "notes": list(notes), "task": _public(task)}


def _public(task):
    seconds = _unsettled(task)
    return {
        "id": task["id"], "title": task["title"], "status": task["status"],
        "description": store.clean_description(task.get("description")),
        "rev": _rev(task), "worker": task.get("worker"),
        "done_at": task.get("done_at") or None if task["status"] == "done" else None,
        # A clock that cannot be read is off, so that nobody counts on from here.
        "spent": task.get("spent", 0) + (seconds or 0), "timed": _timed(task) and seconds is not None,
    }


# Time worked: `spent` in the file, and what the agent has worked since `timed_from`

def _timed(task):
    return "timed_from" in (task.get("worker") or {})


def _unsettled(task):
    """Seconds that are not in `spent` yet. None when they cannot be worked out."""
    if not _timed(task):
        return 0
    who = task["worker"]
    try:
        start = datetime.fromisoformat(who["timed_from"]).astimezone()
        # The panel and other agents do not have this agent's environment.
        path = clock.find(who["session"], dict(os.environ, CLAUDE_CONFIG_DIR=who.get("claude_dir") or ""))
    except (KeyError, TypeError, ValueError, OSError):
        return None
    return path and clock.worked(path, start, *worker.working_until(who))


def _settle(task):
    """Stops the clock and adds its time. Returns what the user should know."""
    seconds = _unsettled(task)
    if _timed(task):
        del task["worker"]["timed_from"]
    if seconds:
        task["spent"] = task.get("spent", 0) + seconds
    return ["The time worked on #%d could not be read, so it was not added." % task["id"]] if seconds is None else []


def _rev(task):
    return store.rev(dict(task, description=store.clean_description(task.get("description"))))


def _line(task):
    mark = "" if task["status"] == "open" else "[%s] " % task["status"].replace("_", " ")
    time = " (%s)" % clock.brief(task["spent"]) if task["spent"] else ""
    return "#%d %s%s%s" % (task["id"], mark, task["title"], time)


def _title(text):
    title = store.clean_title(text)
    if not title:
        raise TaskError("A task needs a title.", code=2)
    return title


def _description(args):
    """The given description, or None when there is none."""
    if args.file is None:
        return args.description
    try:
        if args.file == "-":
            return sys.stdin.read()
        with open(args.file, encoding="utf-8") as f:
            return f.read()
    except (OSError, UnicodeDecodeError) as e:
        raise TaskError("Cannot read %s: %s." % (args.file, getattr(e, "strerror", None) or "not UTF-8 text"))


def _put(doc, task, args):
    """Places a task that is not in the list."""
    if args.top:
        index = 0
    elif args.before is not None:
        index = doc.tasks.index(doc.get(args.before))
    elif args.after is not None:
        index = doc.tasks.index(doc.get(args.after)) + 1
    else:
        index = len(doc.tasks)
    doc.tasks.insert(index, task)


# Commands: each returns (reply for --json, text)

def _list(place, args):
    doc = place.read()
    tasks = [t for t in doc.tasks if args.all or t["status"] != "done"]
    tasks = [_public(t) for t in tasks]
    text = doc.notes + ([_line(t) for t in tasks] or ["No tasks."])
    return {"path": place.found, "dir": place.dir, "notes": doc.notes, "tasks": tasks}, "\n".join(text)


def _show(place, args):
    doc = place.read()
    task = doc.get(args.id)
    reply = place.reply(task, doc.notes)
    who = task.get("worker")
    if who and worker.is_caller(who, os.environ):
        moved = worker.moved(who, os.environ)

        def read(_doc, fresh):
            if moved and "worker" in fresh:
                fresh["worker"].update(worker.current(os.environ, os.getcwd()))
            worker.saw(fresh)

        if moved or task["status"] == "hold" or who.get("seen") != _rev(task):
            reply = place.change_task(args, read)
    task = reply["task"]
    return reply, _line(task) + ("\n\n" + task["description"].rstrip("\n") if task["description"] else "")


def _add(place, args):
    title, description = _title(args.title), store.clean_description(_description(args))

    def fn(doc):
        task = {"id": store.new_id(doc), "title": title, "status": "open", "description": description}
        _put(doc, task, args)
        return place.reply(task, doc.notes)

    reply = place.change(fn)
    text = "Added " + _line(reply["task"])
    return reply, text if place.found else "%s\nCreated %s" % (text, place.path)


def _edit(place, args):
    description = _description(args)
    if args.title is None and description is None and args.time is None:
        raise TaskError("Give a new --title, description or --time.", code=2)
    title = None if args.title is None else _title(args.title)
    try:
        spent = None if args.time is None else clock.parse(args.time)
    except ValueError as e:
        raise TaskError(str(e), code=2)

    def fn(_doc, task):
        before = _rev(task)
        if args.expect and args.expect != before:
            raise TaskError("Task #%d has changed since you read it." % task["id"], code=3)
        if title is not None:
            task["title"] = title
        if description is not None:
            task["description"] = store.clean_description(description)
        who = task.get("worker")
        # An agent's own edit is known to it, unless it missed one before.
        if who and worker.is_caller(who, os.environ) and who.get("seen") == before:
            who["seen"] = _rev(task)
        if spent is not None:
            task["spent"] = spent
            if not spent:
                del task["spent"]
            if _timed(task):
                who["timed_from"] = store.now()

    reply = place.change_task(args, fn)
    return reply, "Saved " + _line(reply["task"])


def _move(place, args):
    if args.id in (args.before, args.after):
        raise TaskError("A task cannot be placed next to itself.", code=2)

    def fn(doc, task):
        doc.tasks.remove(task)
        _put(doc, task, args)

    reply = place.change_task(args, fn)
    return reply, "Moved " + _line(reply["task"])


def _status(status):
    def run(place, args):
        def fn(_doc, task):
            notes, who = [], task.get("worker")
            if status == "in_progress":
                if task["status"] == "hold":
                    raise TaskError("Task #%d is on hold. Open it first." % task["id"])
                if who and not worker.is_caller(who, os.environ):
                    notes.append("Was in progress by %s." % worker.name(who))
                notes += _settle(task)
                task["status"] = status
                task.pop("done_at", None)
                task.pop("worker", None)
                me = None if args.no_worker else worker.current(os.environ, os.getcwd())
                if me:
                    task["worker"] = dict(me, seen=_rev(task))
                    if me.get("agent") == "claude-code" and me.get("session"):
                        task["worker"]["timed_from"] = me["since"]
                        if os.environ.get("CLAUDE_CONFIG_DIR"):
                            task["worker"]["claude_dir"] = os.path.abspath(os.environ["CLAUDE_CONFIG_DIR"])
                return notes
            notes += _settle(task)
            if status != "done":
                task.pop("done_at", None)
            elif task["status"] != "done" or not task.get("done_at"):
                task["done_at"] = store.now()
            task["status"] = status
            # Someone else's hold stays linked until that agent knows about it.
            if status != "hold" or (who and worker.is_caller(who, os.environ)):
                task.pop("worker", None)
            return notes

        reply = place.change_task(args, fn)
        return reply, "\n".join([_line(reply["task"])] + reply["notes"])

    return run


def _rm(place, args):
    reply = place.change_task(args, lambda doc, task: doc.tasks.remove(task))
    return reply, "Deleted " + _line(reply["task"])


def _clear_done(place, args):
    def fn(doc):
        gone = [t["id"] for t in doc.tasks if t["status"] == "done"]
        doc.data["tasks"] = [t for t in doc.tasks if t["status"] != "done"]
        return gone

    gone = place.change(fn) if place.found else []
    return {"path": place.found, "removed": gone}, "Deleted %d done." % len(gone)


def _path(place, args):
    if not place.found:
        raise TaskError("There is no %s here yet. `herdr-tasks add` creates it." % store.FILE)
    return {"path": place.path}, place.path


def _told(place, args):
    reply = place.change_task(args, lambda _doc, task: worker.saw(task))
    return reply, _line(reply["task"])


def _skill(place, args):
    link = os.path.join(place.start, ".claude", "skills", "herdr-tasks")
    ours = os.path.islink(link) and os.path.realpath(link) == SKILL
    if args.action == "on" and not ours:
        if os.path.lexists(link):
            raise TaskError("%s already exists and is not this skill's link." % link)
        os.makedirs(os.path.dirname(link), exist_ok=True)
        os.symlink(SKILL, link)
        ours = True
    elif args.action == "off" and os.path.lexists(link):
        if not ours:
            raise TaskError("%s is not this skill's link, so it was left alone." % link)
        os.unlink(link)
        ours = False
    return {"on": ours, "link": link}, "on" if ours else "off"


def main(argv):
    args = _parser().parse_args(_join_text(argv))
    try:
        reply, text = args.fn(_Place(args.dir), args)
    except TaskError as e:
        if args.json:
            print(json.dumps({"error": {"code": e.code, "message": e.message, "line": e.line}}))
        else:
            print(e.message + (" (line %d)" % e.line if e.line else ""), file=sys.stderr)
        return e.code
    print(json.dumps(reply, ensure_ascii=False) if args.json else text)
    return 0
