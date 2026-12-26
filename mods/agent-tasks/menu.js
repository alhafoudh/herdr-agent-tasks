// The status menu of a task, and with `full` the whole row menu. Up/down, Enter, Esc.

import { div } from "gpui-kit";
import { v_flex, h_flex } from "gpui-base";
import { closeOverlay, notify, openOverlay, theme } from "herdr";
import { changed, freshState, tasks } from "./api.js";
import { question } from "./logic.js";
import { STATUS, icon, statusIcon } from "./ui.js";

const COMMAND = { open: "open", in_progress: "start", hold: "hold", done: "done" };

export const statusArgs = (id, status) =>
  [COMMAND[status], String(id), ...(status === "in_progress" ? ["--no-worker"] : [])];

export function openMenu(task, where, full) {
  openOverlay({ mod: "agent-tasks", kind: "popup", width: 190, height: !full ? 136 : task.status === "done" ? 177 : 246, props: { menu: { task, where, full } } });
}

export class Menu {
  constructor({ task, where, full }, overlay, cx) {
    Object.assign(this, { task, where, overlay, busy: false });
    this.items = [
      ...Object.keys(STATUS).map((status) => ({ status, label: STATUS[status].label })),
      ...(full ? [
        ...(task.status === "done" ? [] : [
          { label: "Move to top", args: ["move", String(task.id), "--top"], line: true },
          { label: "Move to bottom", args: ["move", String(task.id), "--bottom"] },
        ]),
        { label: "Delete…", remove: true, line: true },
      ] : []),
    ];
    this.at = Math.max(0, this.items.findIndex((i) => i.status === task.status));
    this.handle = cx.focus_handle();
    this.handle.focus();
  }

  choose(item, cx) {
    if (this.busy) return;
    if (item.status === this.task.status) return void closeOverlay(this.overlay);
    this.busy = true;
    cx.spawn(async () => {
      const { task, where } = this, kind = item.remove ? "delete" : item.status === "hold" ? "hold" : null;
      try {
        if (kind && question(kind, await freshState(task, where), task)) {
          closeOverlay(this.overlay);
          openOverlay({ mod: "agent-tasks", kind: "dialog", width: 560, height: 132, props: { ask: { kind, task, where } } });
          return;
        }
        // A held task has to be opened before it can be in progress. Choosing it here is the user releasing it.
        if (item.status === "in_progress" && task.status === "hold") await tasks(statusArgs(task.id, "open"), where);
        await tasks(item.args ?? statusArgs(task.id, item.status), where);
      } catch (error) {
        notify({ title: `Couldn't change #${task.id}`, body: error.message ?? String(error), level: "error" });
      }
      changed();
      closeOverlay(this.overlay);
    });
  }

  render() {
    const t = theme();
    return v_flex().id("task-menu").track_focus(this.handle).w_full().min_h(0).p(5).bg(t.popover).text_size(12.8)
      .on_key_down((e, cx) => {
        const n = this.items.length;
        if (e.key === "down") this.at = (this.at + 1) % n;
        else if (e.key === "up") this.at = (this.at + n - 1) % n;
        else if (e.key === "enter") { if (!e.is_held) this.choose(this.items[this.at], cx); }
        else if (e.key === "escape") closeOverlay(this.overlay);
        else return;
        cx.stop_propagation();
        cx.notify();
      })
      .children(this.items.map((item, i) => v_flex()
        .when(Boolean(item.line), (el) => el.child(div().mx(7).my(4).h(1).bg(t.border)))
        .child(h_flex().id(`task-menu-${i}`).h(30).px(8).gap(9).items_center().rounded(7)
          .text_color(item.remove ? t.ansi1 : t.foreground)
          .when(i === this.at, (el) => el.bg(t.selected)).hover((s) => s.bg(t.hover))
          .on_click((_e, cx) => this.choose(item, cx))
          .when(Boolean(item.status), (el) => el.child(statusIcon(item.status)))
          .child(div().flex_1().child(item.label))
          .when(item.status === this.task.status && Boolean(item.status), (el) => el.child(icon("check", 14).text_color(t.muted))))));
  }
}
