# Agent Tasks

A side panel with the task list of the project in focus, kept in `.claude/tasks.yml` and shared with coding agents through the `herdr-tasks` command. You drag tasks into order, put them on hold, edit them as markdown in a dialog, and jump to the agent that is working on one. When you change a task an agent is working on, you can tell it right away or later.

![Agent Tasks](preview.png)

Before installing, know that the mod:
- needs the `herdr-tasks` command, which is in `bin/`, `lib/` and `vendor/` of this repo and not in the mod folder. Without it the panel only says that it is not installed;
- runs programs: `herdr-tasks` on the machine of the space (local or remote, through herdr's `exec`), `hc get` and `hc send`, and `claude --resume` in a new tab when you click Resume;
- types into an agent's terminal, only when you choose to tell it about a change or hand it a task, and never while it waits for your answer;
- reads and writes `.claude/tasks.yml` of the project in focus, through `herdr-tasks`;
- never reaches the network.

## What you see

A column, 360px by default, on `surface`, in 13px text:

1. **Title row**, 42px, `chrome`: the `list-todo` icon, "Tasks" (semibold), the number of tasks not done in `dim`, and two 26px icon buttons: hide done tasks (`funnel`, on `selected` while they are hidden) and add (`plus`).
2. **Current**, only while the focused pane's agent is working on a task: those tasks once more, on `chrome` under an 11px "Current" label, without the drag handle and agent line. It stays in view while the list scrolls; with more than two tasks it is 260px high and scrolls itself. The tasks are in the list as well.
3. **Rows** with a `border` line between them, 10px above and below. From the left: a drag handle, the status icon in a 20px button, then the title (medium weight, one line) with the time worked (11px mono, `dim`, nothing when there is none) and `#12` in 12px `dim` at the right end and, while an agent is in focus, a 20px place for the play button. Below it up to two lines of the description as plain text, 12px `muted`.
4. **Done tasks**, `dim` and struck through, below all others after a 24px gap, the one done last on top (`done_at`). They have no drag handle. In the file they keep their place, so opening one again puts it back where it was.
5. **Agent line** in a task that has an agent, 26px on `raised`: a 7px status dot, `space / tab`, a word for the status, and an arrow.
6. **Reminder**, 30px under the agent line (and in Current), when the agent has an older version: "Agent hasn't seen the latest edit" or "Agent doesn't know it's on hold", with a Tell button.

Status icons: circle in `ansi3` yellow (open), clock in `ansi4` blue (in progress), circle-pause in `ansi5` purple (hold, the text `dim`), circle-check in `ansi2` green (done).

Empty states are centered: "Loading tasks…", "No tasks yet" with the path and an add button, "All tasks are done", "Couldn't read the tasks" with the message and line, "herdr-tasks is not installed".

**The task dialog**, 960 × 600: number, title field, status picker, a 104px time field (not for a new task), agent button and close in a 53px bar; the markdown source on `background` on the left, the rendered text on the right; Delete, Cancel and Save in a 53px footer. Under 760px it shows one side at a time with Write and Preview buttons, and the time field is in their row. A question replaces the footer, on `raised`.

**The hold and delete question** from the list is a dialog of its own, 560 × 132. **The status menu** is a 190px popup.

## How it behaves

What the agent line shows, and what you can do:

| Agent | Dot | Word | Tell |
|---|---|---|---|
| working | `working` | Working | sends |
| blocked | `blocked` | Needs you | off |
| done | `done` | Done | sends |
| idle | `idle` | Idle | sends |
| gone | outline in `dim` | "Agent gone" instead of the place | no reminder; Resume for Claude Code |

- **Following.** It shows the list of the focused pane's folder: the nearest `.claude/tasks.yml` there or above. It checks the focus every 500 ms while shown.
- **Reloading.** When the file changes (a folder watch), and every 5 s while shown. Remote spaces are only polled.
- **Clicks.** A row opens the dialog, the status icon the status menu, a right-click the row menu (statuses, Move to top, Move to bottom, Delete). The agent line focuses that agent's pane.
- **Dragging** by the handle: the row fades to 40% and a 2px `accent` line shows where it lands; within 30px of the edges the list scrolls. A press that moves less than 5px is not a drag.
- **Handing over.** While the focused pane runs an agent, open tasks and tasks in progress have a play button after their number. It types "Work on task 12. Run herdr-tasks show 12 first." into that agent's prompt, without sending it, and focuses the pane. It is missing for held and done tasks and for the agent that already has the task, and refuses while the agent waits for an answer.
- **Telling the agent.** Saving an edit, holding or deleting a task with a running agent asks first: "Save only" or "Save and tell agent" (Hold, Delete). For a blocked agent the choices are "Save and go to agent" and "Save only". The reminder stays until the agent knows; an agent that reads the task by itself clears it too. The messages are:
  - `The user changed task #12 "Fix login redirect". Run "herdr-tasks show 12" to see it.`
  - `The user put task #12 "Fix login redirect" on hold. Stop working on it.`
  - `The user deleted task #12 "Fix login redirect". Stop working on it.`
- **Time.** A timed task shows `1h 04m 07s`, any other `1h 04m`, or `45s` under a minute. While its agent is working, the panel adds the seconds since the last load, or since the agent began if that was later. Otherwise the time stands still. When the agent's status changes, the list is loaded again 1.5 s later for the exact time; a reload never takes the shown time back by one or two seconds. The one-second timer redraws only while the panel is visible and a listed task is running, because each redraw is one of the whole window. It never writes to the file.
- **Editing the time.** The field in the dialog runs too, until the user is in it or has changed it. A changed time alone is saved without asking about the agent, an unchanged one is never sent, and an empty one clears it.
- **Resuming.** "Agent gone" comes with Resume, which runs `claude --resume <session>` in a new tab, in the folder the agent worked in.
- **In the dialog** `cmd-s` or `ctrl-s` saves and Esc cancels, asking when there are unsaved changes. If the task was changed meanwhile, Save offers Overwrite or Load the new version.

## Built from

### The mod

- `mods/agent-tasks/mod.json`: `{ "place": "right", "size": 360, "title": "Tasks" }`.
- `main.js` picks a part by its props: none is the list (`list.js`); `{ modal: { task, where } }` the task dialog (`modal.js`, `task: null` adds one); `{ menu: { task, where, full } }` the popup (`menu.js`); `{ ask: { kind, task, where } }` the question (`ask.js`). `where` is `{ cwd, on }`, a folder and its machine.
- `api.js` runs programs, `ui.js` has shared pieces, `logic.js` has every decision that needs no UI and imports nothing, so `node --test` can check it.
- Icons from Lucide (ISC), one SVG each: `arrow-up-right`, `check`, `chevron-down`, `circle`, `circle-check`, `circle-pause`, `clock`, `funnel`, `grip-vertical`, `list-todo`, `play`, `plus`, `rotate-ccw`, `x`.
- herdr calls: `spaces`, `panes`, `focused`, `agents`, `terminals`, `layout` (is it shown), `theme`, `settings`, `window`, `props`, `checking`; `exec`, `hc`, `watchFolder`; `openOverlay` / `closeOverlay`, `notify`, `run("agent.focus")`, `run("tab.new")`. "Hide done" is in `localStorage`.

### The command

`bin/herdr-tasks`, Python 3.8+ with PyYAML in `vendor/`. The mod always passes `--json`:

- `list --all` returns `{ path, dir, notes, tasks }`. `path` is null when there is no file yet. A task is `{ id, title, status, description, rev, worker, done_at, spent, timed }`. `spent` is the seconds worked until now, `timed` whether the clock is on and can be read.
- `show ID`, `add TITLE`, `edit ID`, `move ID`, `open ID`, `start ID`, `hold ID` and `done ID` return `{ path, notes, task }`. `rm ID` returns the deleted task the same way.
- `add` and `edit` take `--description`; `add` and `move` take `--top`, `--bottom`, `--before ID` or `--after ID`; `edit` takes `--title`, `--time` (`1h 20m`, `90m`, `45s`, `1:20:00`, minutes, or 0) and `--expect REV`.
- `start --no-worker` sets the status without an agent, for a status chosen in the panel. `told ID` records that the agent knows the task as it is now.
- An error is `{ "error": { code, message, line } }`, with the same exit code: 1 error, 2 wrong usage, 3 changed since `--expect`, 4 no such task.

The file is `next_id` and a list of `tasks` with `id`, `title`, `status` (`open`, `in_progress`, `hold`, `done`), `done_at`, `spent`, `worker` and `description`. The order in the file is the order in the panel. Every change locks the folder with `flock`, reads the file again, writes a temporary file and renames it over the old one.

### Which agent has a task

`start` stores a `worker` from the environment of the agent that runs it: `agent` (`AI_AGENT` up to the first `_`), `session` (`CLAUDE_CODE_SESSION_ID`), `terminal` (`HC_TERMINAL_ID`), `pid` (`CLAUDE_PID`), `dir`, `since` and `seen`. `rev` is the first 8 characters of the SHA-1 of title, a NUL and description. The agent has the latest version while `seen` equals `rev`, which `show` sets when that agent runs it. `open` and `done` remove the worker. `hold` keeps it until the agent knows. `start` refuses a held task.

### How time is counted

For Claude Code, `start` also sets `worker.timed_from`, and `worker.claude_dir` when `CLAUDE_CONFIG_DIR` is set, because the panel doesn't have the agent's environment. `done`, `hold`, `open` and another `start` work out the seconds since then and add them to `spent`, in the same write. `edit --time` replaces `spent` and sets `timed_from` to now. Neither is part of `rev`.

`clock.py` gets the seconds from `projects/*/<session>.jsonl` in `claude_dir` or `~/.claude`. It searches backwards for the last turn that ended before `timed_from` and reads from there, since files can be tens of megabytes and the list is loaded every 5 s.

- A turn begins with a prompt and ends with a `turn_duration` record, an interrupt or an API error. Its `durationMs` leaves out questions and permission prompts, so a turn that lies wholly after `timed_from` counts at most that.
- In a turn that is counted only in part, take out the time from an `AskUserQuestion` or `ExitPlanMode` call to its result. In the modes that ask (`default`, `acceptEdits`, `plan`), also take out the time from a tool call to its `call-started` record, unless another command is running.
- While a turn with `pendingBackgroundAgentCount` is followed by another, `durationMs` goes on from the earlier one.
- A turn without an end goes on until now while the agent works. If it waits, it goes on until `status_ms` from `hc get`; if its process is gone, until the last record.
- A prompt without an answer yet counts once `hc get` says the agent is working. Otherwise it may be a local command such as `/model`.
- More than 30 minutes without a record before a prompt in such a turn are taken out: Claude was quit in mid-turn and resumed.
- If the file is missing or says nothing it understands, `timed` is false, `spent` stays as it was, and settling adds a note, which the panel shows as a notification.

### The skill

`skills/herdr-tasks/SKILL.md` tells an agent to keep tasks here instead of in a TODO file, to use the command and never edit the file, and never to work on a held task. `herdr-tasks skill on` links it into `.claude/skills/` of a project.

### Optional: beside Files and Changes

1. In a layout of your own, add to the `panel-body` stack's children, and remove the copy Herdr docked:
   ```json
   { "id": "tasks", "type": "block", "content": { "mod": "agent-tasks" } }
   ```
2. The shipped tab bar has fixed buttons, so clone it (`herdr-app do mod.clone '{"name":"tabs","as":"my-tabs"}'`), point the layout's tab bar block at the clone, and in its `main.js`:
   ```js
   const listed = shared("workspace.panels") ?? ["files", "changes"];
   const enabled = find(root, "tasks") ? [...listed, "tasks"] : listed;
   ```
   in place of `const enabled = …`, and before the window buttons:
   ```js
   .when(enabled.includes("tasks"), el => el.child(panelButton("tasks", "Tasks", "mods/agent-tasks/list-todo.svg")))
   ```

## Watch out

- A terminal address alone does not identify an agent. After a reboot Herdr gives a restored pane the same address with a plain shell in it, and a message sent there would run as a command. An agent can also be followed by another one there, and Herdr can keep listing an agent that quit to a nested shell. So the mod asks `hc get` what is in front: not a shell, the process that ran `start` (`foreground.pid`), in a terminal older than the work (`created_ms`).
- Herdr shows a done agent as idle once you have looked at it, but for `hc` it stays done. `hc send --if idle` is then refused, and `--if` has no value for done. Use `--if working` for a working agent and no `--if` for the other two.
- Never use `hc send --force`: a blocked agent would take the text as its answer. Without it `hc` refuses a blocked agent by itself.
- `hc send` always presses Enter. To only fill in a prompt, run the app command `terminal.send_key` once for each character (capitals as `shift-w`, a space as `space`). It types at once, but the terminal must be in a pane, and it neither checks for a blocked agent nor reports a failure. `hc keys` does the same job slowly: it waits until about 3 s after the person's last key in that terminal, then takes 32 ms for each key.
- Take quotes, backticks, `$`, `\` and `!` out of a title before it goes into a message, in case a shell gets it after all.
- `hc send` waits while you have a draft in that terminal, up to a minute. Send from the panel, not from the dialog, which is closed by then.
- Claude Code writes a question to its session file only once it is answered, and `call-started` not for every command (not for `sleep`, for one). So the file alone can't tell that an agent is waiting right now; Herdr can.
- A resumed session runs in another terminal. It is found by its session id in the terminal's `argv`.
- Herdr closes a dialog on Esc before `on_key_down` sees it. To ask about unsaved text first, bind `escape` with `cx.bind_keys` in a `key_context` of your own.
- Build a command's arguments when the question is answered, not when it is asked: the text can still be edited in between.
- `closeOverlay` cancels what that copy is waiting for, so an overlay finishes its command before it closes.
- `line_height` takes `"17px"`; a bare number is a multiple.
- There is no two-line clamp with an ellipsis, so the text is cut to about two lines by the panel's width.
- Herdr docks the panel only in a layout of your own. With a shipped layout on screen nothing appears: clone it first (`layout.clone`), then add the mod folder, or place the block by hand.
- The mod expects no global keys, so there is no `keys.json`.
- Mods inside a linked folder do not hot-reload: switch layouts after a change.
- The command uses `flock`, so it does not run on Windows.

## Done when

- `herdr-app check mods/agent-tasks` passes.
- Adding a task in a shell shows it in the panel by itself.
- Dragging the last row to the top puts it first in `herdr-tasks list`, also when done tasks sit in between in the file.
- `herdr-tasks start 1` run by an agent shows its place and status, and clicking that focuses its pane.
- Save and tell delivers one message, to a working agent and to one that has finished and that you have looked at. The agent runs `herdr-tasks show 1` and the reminder goes away.
- The time of a task runs while its agent works, stands still while it asks something, and is the same after `done`. `tasks.yml` does not change in between.
- While the agent asks for permission, nothing is typed and Tell is off.
- After quitting the agent, the task says "Agent gone" and nothing can be sent to the shell left in that terminal.
