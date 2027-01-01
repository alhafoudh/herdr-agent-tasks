# Herdr Agent Tasks

A task list per project, shared by you and your coding agents. It replaces the TODO.md files agents leave around.

- **A Tasks panel in [Herdr.app](https://herdr.dev)**: browse, reorder by dragging, hold, edit, hand a task to the focused agent, and jump to the agent working on one.
- **`herdr-tasks`**, a command that does the same for agents and scripts. It works without Herdr.app too.
- **A skill** that tells an agent about it, switched on per project.
- **One file**, `.claude/tasks.yml`, that you can read and edit by hand.

![A Claude Code session next to the Tasks panel, which shows the task it is working on](preview.png)

It keeps and shows tasks. It does not tell agents how to work, with one exception: the skill tells them never to work on a task that is on hold.

## How a task is tied to an agent

When an agent runs `herdr-tasks start 12`, the task goes in progress and remembers who took it. The command reads that from its own environment, so the agent does not have to say who it is:

| Kept in the task | Comes from | Used for |
|---|---|---|
| `session` | `CLAUDE_CODE_SESSION_ID` | resuming the conversation, and recognizing it in another terminal |
| `terminal` | `HC_TERMINAL_ID` | finding the pane, its status, and sending messages |
| `pid`, `since` | `CLAUDE_PID`, the clock | telling this agent from a later one in the same terminal |
| `seen` | a hash of the title and description | knowing whether the agent has the latest version |
| `timed_from` | the clock | adding up the time worked since then |
| `claude_dir` | `CLAUDE_CONFIG_DIR`, if set | finding the session file for that |

In the panel this gives you:

- **Where it runs.** The task shows the agent's space and tab and whether it is working, idle, done or needs you. Click that line to go to its pane.
- **Current.** The panel follows the pane in focus: its folder decides which task list you see, and the task its agent is working on is repeated on top.
- **Handing over.** The play button types a request to work on that task into the focused agent's prompt. You read it and press Enter.
- **Resuming.** When the agent has quit, the task says "Agent gone". For Claude Code, Resume opens the same session in a new tab.

The link ends when the task is done or open again. One session can have several tasks in progress, but a task has one agent: when another one starts it, the task moves to that agent.

### Changing a task while an agent works on it

Agents do not notice that a task has changed. So when you save an edit, hold or delete a task that has a running agent, the panel asks whether to tell it:

![The task dialog, asking whether to save only or to save and tell the agent](images/edit.png)

The agent gets a short message in its terminal and reads the task again:

![The agent reads the changed task and updates its plan](images/told.png)

If you choose not to tell it, the task says "Agent hasn't seen the latest edit" until you press Tell or the agent reads the task by itself. Nothing is sent to an agent that is waiting for your answer, because it could take the message as the answer.

### Time worked

Each task shows how long its agent has worked on it. The time runs in the panel while the agent works and stands still while it waits for you: after it has finished, at a question, or at a permission prompt. Done tasks keep their total, and working on a reopened task adds to it. You can change the time in the task dialog, or with `herdr-tasks edit 12 --time "1h 20m"`.

Nothing has to run in the background. `herdr-tasks` reads the time from the session file Claude Code keeps in `~/.claude/projects` (or in `$CLAUDE_CONFIG_DIR`), and adds it to the task when its status changes. So there are limits:

- It works only for Claude Code. For other agents you can enter the time by hand.
- That file is not a documented format. If a new version changes it, the time stands still, and you are told when it could not be added.
- A time you enter replaces the whole time, including what the agent worked while you were typing.
- Outside Herdr.app, an open question or permission prompt counts until you answer it.
- An agent with two tasks in progress gets the full time on both.
- Time in which Claude's background agents work counts.
- If you quit Claude Code in the middle of a turn and resume it within half an hour, the time between counts.
- In auto mode, and in versions of Claude Code before about 2.1.349, a permission prompt can count as work if the task was started or finished in that same turn.
- If the computer sleeps in the middle of a turn, that time may count.

## Install

Needs Python 3.8 or newer, on macOS or Linux. Nothing to `pip install`. The panel needs Herdr.app.

```sh
git clone https://github.com/alhafoudh/herdr-agent-tasks ~/Projects/herdr-agent-tasks
cd ~/Projects/herdr-agent-tasks
mkdir -p ~/.local/bin    # has to be on your PATH
ln -s "$PWD/bin/herdr-tasks" ~/.local/bin/herdr-tasks
herdr-app do layout.clone '{"name":"main","as":"mine"}'    # skip if you have a layout of your own
ln -s "$PWD/mods/agent-tasks" ~/.config/herdr-app/mods/agent-tasks
```

Herdr.app docks the panel on the right of the layout on screen the first time it sees the mod. Its own layouts are read-only and stay as they are, so switch to one of yours first. [RECIPE.md](RECIPE.md) shows how to put it beside Files and Changes, with a button in the tab bar. It also describes the whole mod, in enough detail for an agent to build its own version.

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
herdr-tasks edit 12 --time "1h 20m"        # time worked; also 90m, 45s, 1:20:00, or minutes; 0 clears it
herdr-tasks move 12 --top         # --bottom, --before 7, --after 7 (also for add)
herdr-tasks start 12              # in progress, linked to the agent that runs it
herdr-tasks open 12               # also: hold 12, done 12
herdr-tasks rm 12
herdr-tasks clear-done
herdr-tasks path                  # the file in use
herdr-tasks skill on              # also: skill off, skill status
```

Every command takes `--json` and `--dir`. In a script, `edit --expect REV` saves only if the task still has the `rev` you read with `--json`.

Exit codes: 0 fine, 1 error, 2 wrong usage, 3 the task changed since `--expect`, 4 no such task.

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
- `spent` is the time worked, in whole seconds. While a task is in progress, the time since `timed_from` is not in it yet.
- Descriptions are markdown and always stay `|` blocks.
- While a task is in progress, `worker` says which agent has it.

Whether the file belongs in git is up to you. If you commit it, the session ids and local paths of tasks in progress go with it.

Several programs can change the file at once: every change takes a lock (`flock`), reads the file again and replaces it in one step.

## Limits

- **YAML comments are lost** when the file is written. Fields the tool does not know are kept.
- An editor does not take the lock, so saving by hand at the very moment an agent changes the file can overwrite that change.
- Not on Windows yet.
- Resume is only for Claude Code. Other agents running in Herdr.app get the link to their pane.

## Development

```sh
python3 -m unittest discover -s tests -t .
node --test tests/logic.test.mjs
herdr-app check mods/agent-tasks
```

`vendor/yaml` is [PyYAML](https://pyyaml.org) 6.0.3, the last version for Python 3.8 and 3.9 (macOS ships 3.9), without its C extension. Icons are from [Lucide](https://lucide.dev). Licenses are next to each.

## License

[MIT](LICENSE)
