---
name: herdr-tasks
description: Use when you are about to write down tasks, follow-ups or a TODO file for this project, when the user mentions the task list, what is left to do or a task by number like "#12", or when a message says a task was changed, deleted or put on hold.
---

# Project tasks

This project keeps its tasks in `.claude/tasks.yml`. The user sees and edits the same list in the Tasks panel of Herdr.app.

If you decide to track tasks in this project, keep them here instead of making a TODO file.

## Tasks on hold

**Never execute a task in `hold` status.** Skip it, also when you are asked to work through the whole list, and do not take it off hold yourself. Only the user releases a held task, in the panel or by telling you to. Reading or editing a held task is fine.

If a task you are working on is put on hold or deleted, stop working on it.

## Commands

Use the `herdr-tasks` command, never edit the file directly: other agents and the user may be changing it at the same time.

```sh
herdr-tasks list                       # in order, without done tasks (--all includes them)
herdr-tasks show 12                    # one task with its description
herdr-tasks add "Fix login redirect"   # at the bottom; or --top, --before 12, --after 12
herdr-tasks edit 12 --title "New title"
herdr-tasks move 12 --top              # or --bottom, --before 7, --after 7
herdr-tasks start 12                   # in progress, by you
herdr-tasks done 12
herdr-tasks open 12                    # back to open
herdr-tasks hold 12
herdr-tasks rm 12
```

Descriptions are markdown. Pass longer ones on standard input:

```sh
herdr-tasks add "Fix login redirect" -F - <<'EOF'
After login the user lands on `/` instead of the page they came from.

- keep the `return_to` param
- cover it with a test
EOF
```

`edit 12 -F -` replaces the whole description. Every command takes `--json`.

## What it means

- **Order is priority.** The first task is the most important. There is no separate priority field.
- **`#12` is the task's name**, not its place. It never changes and is never reused.
- **Status** is `open`, `in_progress`, `hold` or `done`. `list` shows it in brackets; open tasks have none.
- **`start`** also links the task to your session and terminal by itself, so the user can jump to you from the panel.
- **Time worked** is tracked by itself. Do not set it with `edit --time` unless the user asks.
