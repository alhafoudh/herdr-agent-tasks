"""The task file: finding it, reading it, and changing it without losing anything."""

import contextlib
import fcntl
import hashlib
import os
import re
import sys
import tempfile
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "vendor"))

import yaml  # noqa: E402  (the bundled copy)

STATUSES = ("open", "in_progress", "hold", "done")
FILE = os.path.join(".claude", "tasks.yml")

_STR = "tag:yaml.org,2002:str"
_NOT_PRINTABLE = yaml.reader.Reader.NON_PRINTABLE
_DOC_KEYS = ("next_id", "tasks")
_TASK_KEYS = ("id", "title", "status", "done_at", "spent", "worker", "description")


class TaskError(Exception):
    def __init__(self, message, code=1, line=None):
        super().__init__(message)
        self.message = message
        self.code = code
        self.line = line


class Doc:
    """The parsed file. `notes` are repairs worth telling the user about."""

    def __init__(self, data, notes=(), repaired=False):
        self.data = data
        self.notes = list(notes)
        self.repaired = repaired

    @property
    def tasks(self):
        return self.data["tasks"]

    def get(self, task_id):
        for task in self.tasks:
            if task["id"] == task_id:
                return task
        raise TaskError("There is no task #%s." % task_id, code=4)


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


# Finding

def find(start):
    """The nearest .claude/tasks.yml at or above `start`. Never the home directory's
    own file from below it: ~/.claude belongs to Claude, not to a project."""
    folder = os.path.abspath(start)
    home = os.path.abspath(os.path.expanduser("~"))
    first = True
    while True:
        if not first and os.path.realpath(folder) == os.path.realpath(home):
            return None
        path = os.path.join(folder, FILE)
        if os.path.exists(path):
            return path
        parent = os.path.dirname(folder)
        if parent == folder:
            return None
        folder, first = parent, False


# Text

def clean_description(text):
    """What a YAML block can hold: LF line ends, no control characters, one final newline."""
    text = re.sub("\r\n?|[\x85\u2028\u2029]", "\n", text or "")
    text = _NOT_PRINTABLE.sub("", text)
    return text.rstrip("\n") + "\n" if text.strip() else ""


def clean_title(text):
    return " ".join(_NOT_PRINTABLE.sub("", text or "").split())


def rev(task):
    text = "%s\0%s" % (task.get("title", ""), task.get("description") or "")
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:8]


# Writing YAML

class _Block(str):
    pass


class _Dumper(yaml.SafeDumper):
    def analyze_scalar(self, scalar):
        analysis = super().analyze_scalar(scalar)
        # PyYAML avoids blocks for tabs and trailing spaces, although they read back exactly.
        if "\n" in scalar and not _NOT_PRINTABLE.search(scalar) and not re.search("[\r\x85\u2028\u2029]", scalar):
            analysis.allow_block = True
        return analysis

    def ignore_aliases(self, data):
        return True


_Dumper.add_representer(_Block, lambda d, v: d.represent_scalar(_STR, str(v), style="|"))
_Dumper.add_representer(str, lambda d, v: d.represent_scalar(_STR, v, style="|" if "\n" in v else None))


def _ordered(data, first):
    keys = [k for k in first if k in data] + [k for k in data if k not in first]
    return {k: data[k] for k in keys}


def _plain(data):
    """The data as it will be written: cleaned text, known keys first."""
    tasks = []
    for task in data.get("tasks") or []:
        task = _ordered(task, _TASK_KEYS)
        description = clean_description(task.get("description"))
        if description:
            task["description"] = description
        else:
            task.pop("description", None)
        tasks.append(task)
    return _ordered(dict(data, tasks=tasks), _DOC_KEYS)


def dumps(data):
    data = _plain(data)
    data["tasks"] = [
        dict(t, description=_Block(t["description"])) if "description" in t else t for t in data["tasks"]
    ]
    return yaml.dump(data, Dumper=_Dumper, allow_unicode=True, sort_keys=False, width=10 ** 6)


# Reading YAML

def _line(node):
    return node.start_mark.line + 1


def _pairs(node):
    return {k.value: v for k, v in node.value if isinstance(k, yaml.ScalarNode)}


def _keep_as_text(node):
    """`title: 2026` is the text 2026, not a number."""
    if isinstance(node, yaml.ScalarNode):
        node.tag = _STR


def _check_shape(root):
    if not isinstance(root, yaml.MappingNode):
        raise TaskError("The file must start with `tasks:`.", line=_line(root))
    tasks = _pairs(root).get("tasks")
    if tasks is None or (isinstance(tasks, yaml.ScalarNode) and tasks.tag.endswith(":null")):
        return []
    if not isinstance(tasks, yaml.SequenceNode):
        raise TaskError("`tasks` must be a list.", line=_line(tasks))
    for node in tasks.value:
        if not isinstance(node, yaml.MappingNode):
            raise TaskError("A task must have a `title`.", line=_line(node))
        fields = _pairs(node)
        for key in ("title", "status", "done_at", "description"):
            if key in fields:
                if not isinstance(fields[key], yaml.ScalarNode):
                    raise TaskError("`%s` must be text." % key, line=_line(fields[key]))
                _keep_as_text(fields[key])
        spent = fields.get("spent")
        if spent and not (isinstance(spent, yaml.ScalarNode) and re.fullmatch("[0-9]+", spent.value)):
            raise TaskError("`spent` must be a whole number of seconds.", line=_line(spent))
        if isinstance(fields.get("worker"), yaml.MappingNode):
            for value in _pairs(fields["worker"]).values():
                _keep_as_text(value)
    return [_line(node) for node in tasks.value]


def _whole(value):
    if isinstance(value, str) and value.isdigit():
        value = int(value)
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def _parse(text):
    loader = yaml.SafeLoader(text)
    try:
        root = loader.get_single_node()
        if root is None:
            return Doc({"next_id": 1, "tasks": []})
        lines = _check_shape(root)
        data = loader.construct_document(root)
    except yaml.YAMLError as e:
        mark = getattr(e, "problem_mark", None) or getattr(e, "context_mark", None)
        problem = getattr(e, "problem", None) or getattr(e, "reason", None) or "cannot be read"
        raise TaskError("Not valid YAML: %s." % problem, line=mark.line + 1 if mark else 1)
    finally:
        loader.dispose()

    data["tasks"] = data.get("tasks") or []
    for task, line in zip(data["tasks"], lines):
        task["title"] = clean_title(task.get("title"))
        if not task["title"]:
            raise TaskError("A task has no title.", line=line)
        task["status"] = task.get("status") or "open"
        if task["status"] not in STATUSES:
            raise TaskError("Unknown status `%s`. Use %s." % (task["status"], ", ".join(STATUSES)), line=line)
        # As it will be written, so that `rev` is the same before and after a write.
        task["description"] = clean_description(task.get("description"))
        if not task["description"]:
            del task["description"]
        if "spent" in task:
            task["spent"] = int(task["spent"])
        if not isinstance(task.get("worker"), dict):
            task.pop("worker", None)
    return _number(data)


def _number(data):
    """Gives missing and repeated ids a new number, never one that was used before."""
    used = [_whole(t.get("id")) for t in data["tasks"]]
    data["next_id"] = max([_whole(data.get("next_id")) or 1] + [i + 1 for i in used if i])
    doc, seen = Doc(data), set()
    for task, task_id in zip(data["tasks"], used):
        if task_id is None or task_id in seen:
            fresh = new_id(doc)
            if task_id is not None:
                doc.notes.append('Two tasks were #%d. "%s" is now #%d.' % (task_id, task["title"], fresh))
            task_id, doc.repaired = fresh, True
        task["id"] = task_id
        seen.add(task_id)
    return doc


def new_id(doc):
    fresh = doc.data["next_id"]
    doc.data["next_id"] = fresh + 1
    return fresh


def _read(path):
    try:
        with open(path, encoding="utf-8", newline="") as f:
            return f.read()
    except FileNotFoundError:
        return ""
    except UnicodeDecodeError:
        raise TaskError("%s is not UTF-8 text." % path)
    except OSError as e:
        raise TaskError("Cannot read %s: %s." % (path, e.strerror))


def load(path):
    return _parse(_read(path))


# Changing

@contextlib.contextmanager
def _locked(folder):
    fd = os.open(folder, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def change(path, fn):
    """Runs `fn(doc)` on the current file under a lock and saves the result."""
    target = os.path.realpath(path)
    folder = os.path.dirname(target)
    try:
        os.makedirs(folder, exist_ok=True)
        with _locked(folder):
            before = _read(target)
            doc = _parse(before)
            result = fn(doc)
            after = dumps(doc.data)
            if after != before:
                _replace(target, after, doc.data)
            return result
    except OSError as e:
        raise TaskError("Cannot write %s: %s." % (path, e.strerror))


def _replace(target, text, data):
    fd, temp = tempfile.mkstemp(prefix=".tasks-", suffix=".yml", dir=os.path.dirname(target))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        if load(temp).data != _plain(data):
            raise TaskError("The change could not be written safely, so the file was left as it is.")
        mode = os.stat(target).st_mode & 0o777 if os.path.exists(target) else 0o666 & ~_umask()
        os.chmod(temp, mode)
        os.replace(temp, target)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(temp)
        raise


def _umask():
    mask = os.umask(0)
    os.umask(mask)
    return mask
