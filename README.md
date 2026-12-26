# Herdr Agent Tasks

A task list per project, shared by you and your coding agents. It replaces the TODO.md files agents leave around.

- **A Tasks panel in [Herdr.app](https://herdr.dev)**: browse, reorder by dragging, hold, edit, hand a task to the focused agent, and jump to the agent working on one.
- **`herdr-tasks`**, a command that does the same for agents and scripts.
- **A skill** that tells an agent about it, switched on per project.
- **One file**, `.claude/tasks.yml`, that you can read and edit by hand.

![Tasks panel](preview.png)

It keeps and shows tasks. It does not tell agents how to work, with one exception: a task on hold must not be executed.

## Install

Needs Python 3.8 or newer, on macOS or Linux. Nothing to `pip install`.

```sh
git clone https://github.com/alhafoudh/herdr-agent-tasks ~/Projects/herdr-agent-tasks
cd ~/Projects/herdr-agent-tasks
ln -s "$PWD/bin/herdr-tasks" ~/.local/bin/herdr-tasks
ln -s "$PWD/mods/agent-tasks" ~/.config/herdr-app/mods/agent-tasks
```

Herdr docks the panel on the right the first time it sees the mod. To put it beside Files and Changes with a button in the tab bar, see [RECIPE.md](RECIPE.md).

For spaces on other machines, install the command there too. The panel runs it on the machine the space is on.

Then, in each project where agents should know about it:

```sh
herdr-tasks skill on
```

This links the skill into `.claude/skills/` of that directory, so it contains a path from your machine. If you commit `.claude/skills`, copy `skills/herdr-tasks` there instead. A running agent may need a restart to see it.

## Commands

```sh
herdr-tasks list                  # in order; --all includes done tasks
herdr-tasks show 12
herdr-tasks add "Fix login" -d "text"      # or -F file, -F - for standard input
herdr-tasks edit 12 --title "New" -d "text"
herdr-tasks move 12 --top         # --bottom, --before 7, --after 7 (also for add)
herdr-tasks start 12              # in progress, linked to the agent that runs it
herdr-tasks open 12 | hold 12 | done 12
herdr-tasks rm 12
herdr-tasks clear-done
herdr-tasks path                  # the file in use
herdr-tasks skill on | off | status
```

Every command takes `--json` and `--dir`. Exit codes: 0 fine, 1 error, 2 wrong usage, 3 the task changed since `--expect`, 4 no such task.

The file is the nearest `.claude/tasks.yml` in the current directory or above it, below your home directory. Without one, `add` creates it in the current directory.

## The file

```yaml
next_id: 13
tasks:
- id: 12
  title: Fix login redirect
  status: open
  description: |
    After login the user lands on `/` instead of the page they came from.

    - keep the `return_to` param
```

- The order is the priority. There is no other priority field.
- `id` counts up and is never reused. A task you add by hand gets its id the next time the list is read.
- `status` is `open`, `in_progress`, `hold` or `done`. A done task has the time in `done_at`.
- Descriptions are markdown and always stay `|` blocks.
- While a task is in progress, `worker` says which agent has it: session, terminal, directory and start time.

Whether the file belongs in git is up to you. If you commit it, the session ids and local paths of tasks in progress go with it.

Several programs can change the file at once: every change takes a lock (`flock`), reads the file again and replaces it in one step.

## Limits

- **YAML comments are lost** when the file is written. Fields the tool does not know are kept.
- An editor does not take the lock, so saving by hand at the very moment an agent changes the file can overwrite that change.
- Not on Windows yet.
- Resume is only for Claude Code. Other agents running in Herdr get the link to their pane.

## Development

```sh
python3 -m unittest discover -s tests -t .
node --test tests/logic.test.mjs
herdr-app check mods/agent-tasks
```

`vendor/yaml` is [PyYAML](https://pyyaml.org) 6.0.3, the last version for Python 3.8 and 3.9 (macOS ships 3.9), without its C extension. Icons are from [Lucide](https://lucide.dev). Licenses are next to each.

MIT
