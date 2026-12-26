# Agent Tasks

A side panel with the task list of the project in focus, kept in `.claude/tasks.yml` and shared with coding agents through the `herdr-tasks` command. You drag tasks into order, put them on hold, edit them as markdown in a dialog, and jump to the agent that is working on one. When you change a task an agent is working on, you can tell it right away or later.

![Agent Tasks](preview.png)

Before installing, know that the mod:
- runs programs: `herdr-tasks` on the machine of the space (local or remote, through herdr's `exec`), `hc get` and `hc send`, and `claude --resume` in a new tab when you click Resume;
- types into an agent's terminal, only when you choose to tell it about a change or hand it a task, and never while it waits for your answer;
- reads and writes `.claude/tasks.yml` of the project in focus, through `herdr-tasks`;
- never reaches the network.

## What you see

A column, 360px by default, on `surface`:

1. **Title row**, 42px, `chrome`: the `list-todo` icon, "Tasks", the number of tasks not done in `dim`, and two 26px icon buttons: hide done tasks (`funnel`, `selected` while they are hidden) and add.
2. **Current**, only while the focused pane's agent is working on a task: those tasks once more, on `chrome` under a small "Current" label, without the drag handle and agent line. It stays in view while the list scrolls. The tasks are in the list as well.
3. **Rows** with a `border` line between them, 10px above and below. From the left: a drag handle, the status icon in a 20px button, then the title (medium weight, one line) with `#12` in `dim` at the right end. Below it up to two lines of the description as plain text, 12px `muted`.
4. **Done tasks**, `dim` and struck through, below all others after a 24px gap, the one done last on top (`done_at`). They have no drag handle. In the file they keep their place, so opening one again puts it back where it was.
5. **Agent line** in a task in progress, 26px on `raised`: a status dot, `space / tab`, "Working", "Needs you", "Done" or "Idle", and an arrow. Under it, when the agent has an older version, "Agent hasn't seen the latest edit" (or "Agent doesn't know it's on hold") with a Tell button.

Status icons: circle in `ansi3` yellow (open), clock in `ansi4` blue (in progress), circle-pause in `ansi5` purple (hold, the text `dim`), circle-check in `ansi2` green (done, the text `dim` and the title struck through).

Empty states are centered: loading, "No tasks yet" with the path and an add button, "All tasks are done", "Couldn't read the tasks" with the message and line, "herdr-tasks is not installed".

**The task dialog**, 960 × 600: number, title field, status picker, agent button and close in a 53px bar; the markdown source on `background` on the left, the rendered text on the right; Delete, Cancel and Save in a 53px footer. Under 760px it shows one side at a time with Write and Preview buttons.

## How it behaves

- It follows the focused pane's folder. The file is the nearest `.claude/tasks.yml` there or above.
- It reloads when the file changes (a folder watch), and every 5 s while shown. Remote spaces are only polled.
- Click a row to open it, the status icon to set the status, right-click for the row menu (statuses, Move to top, Move to bottom, Delete). Drag by the handle: the row fades and a 2px `accent` line shows where it lands; near the edges the list scrolls.
- While the focused pane runs an agent, open tasks and tasks in progress have a play button after their number. It types "Work on task 12. Run herdr-tasks show 12 first." into that agent's prompt, without sending it, and focuses the pane. It is missing for held and done tasks and for the agent that already has the task, and refuses while the agent waits for an answer.
- The agent line focuses that agent's pane. When the agent is gone it says "Agent gone" with Resume, which continues the Claude Code session in a new tab.
- **Telling the agent.** Saving an edit, holding or deleting a task with a running agent asks first: change only, or change and tell. An agent that is blocked can't be told; the question offers to go to it instead, and the reminder stays until it knows. An agent that reads the task by itself clears it too.
- In the dialog `cmd-s` saves and Esc cancels, asking when there are unsaved changes. If the task was changed meanwhile, Save offers Overwrite or Load the new version.

## Built from

- `mods/agent-tasks/`: `main.js` picks a part by its props: `list.js`, or in overlays `modal.js`, `menu.js` and `ask.js`. `api.js` runs programs, `ui.js` has shared pieces, `logic.js` has every decision that needs no UI and imports nothing, so `node --test` can check it. Lucide icons (ISC).
- herdr calls: `spaces`, `panes`, `focused`, `agents`, `terminals`, `layout` (is it shown), `theme`, `settings`, `window`; `exec`, `hc`, `watchFolder`; `openOverlay` / `closeOverlay`, `notify`, `run("agent.focus")`, `run("tab.new")`.
- `bin/herdr-tasks` (Python 3.8+, bundled PyYAML): `list --all --json` for reading, and one command per change.
- Which agent has a task: `herdr-tasks start` stores `CLAUDE_CODE_SESSION_ID`, `HC_TERMINAL_ID` and the time. `worker.seen` is the hash of the version the agent last knew.

### Optional: beside Files and Changes

1. In the layout, add to the `panel-body` stack's children, and remove the copy Herdr docked:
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
- Herdr closes a dialog on Esc before `on_key_down` sees it. To ask about unsaved text first, bind `escape` with `cx.bind_keys` in a `key_context` of your own.
- Build a command's arguments when the question is answered, not when it is asked: the text can still be edited in between.
- A resumed session runs in another terminal. It is found by its session id in the terminal's `argv`.
- `hc send` always presses Enter. To only fill in a prompt, use `hc keys`, which knows letters, digits and little punctuation (no `#`, quotes or accents, capitals as `shift+w`), and has no check of its own for a blocked agent.
- Never use `hc send --force`: a blocked agent would take the text as its answer.
- `closeOverlay` cancels what that copy is waiting for, so an overlay finishes its command before it closes.
- `line_height` takes `"17px"`; a bare number is a multiple.
- There is no two-line clamp with an ellipsis, so the text is cut to about two lines by the panel's width.
- Mods inside a linked folder do not hot-reload: switch layouts after a change.

## Done when

- Adding a task in a shell shows it in the panel by itself.
- Dragging the last row to the top puts it first in `herdr-tasks list`, also when done tasks sit in between in the file.
- `herdr-tasks start 1` run by an agent shows its place and status, and clicking that focuses its pane.
- Save and tell delivers one message. While the agent asks for permission, nothing is typed and Tell is off.
- After quitting the agent, the task says "Agent gone" and nothing can be sent to the shell left in that terminal.
