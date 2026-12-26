// The question before holding or deleting a task from the list.

import { div } from "gpui-kit";
import { v_flex, h_flex } from "gpui-base";
import { closeOverlay, notify, theme } from "herdr";
import { carryOut, freshState } from "./api.js";
import { question } from "./logic.js";
import { questionRow } from "./ui.js";

export const changeArgs = (kind, id) => [kind === "delete" ? "rm" : "hold", String(id)];

export class Ask {
  constructor({ kind, task, where }, overlay, cx) {
    Object.assign(this, { kind, task, where, overlay, state: { kind: "checking" }, busy: null });
    this.handle = cx.focus_handle();
    this.handle.focus();
    cx.spawn(async (cx) => {
      this.state = await freshState(task, where);
      this.looked = true;
      cx.notify();
    });
  }

  choose(choice, cx) {
    if (this.busy) return;
    if (choice === "back") return void closeOverlay(this.overlay);
    this.busy = choice;
    cx.notify();
    cx.spawn(async () => {
      try {
        await carryOut(choice, this.kind, changeArgs(this.kind, this.task.id), this.task, this.where);
      } catch (error) {
        notify({ title: `Couldn't change #${this.task.id}`, body: error.message ?? String(error), level: "error" });
      }
      closeOverlay(this.overlay);
    });
  }

  render() {
    const t = theme(), { kind, task, state } = this;
    // Until the agent has been looked at, only Back works. It can also go away while this
    // is open: then there is nobody to tell.
    const q = !this.looked ? { text: "Checking the agent…", buttons: [{ id: "back", label: "Back" }] } : question(kind, state, task) ?? { text: "", buttons: [{ id: "back", label: "Back" }, { id: "only", label: "Hold", primary: true }] };
    const [text, ...buttons] = questionRow(q, state, this.busy, (id, cx) => this.choose(id, cx));
    return v_flex().id("task-ask").track_focus(this.handle).size_full().p(18).gap(8).bg(t.popover).text_size(13)
      .on_key_down((e, cx) => {
        if (e.key === "escape") this.choose("back", cx);
        else if (e.key === "enter") {
          const main = q.buttons.find((b) => b.primary);
          if (main && !e.is_held) this.choose(main.id, cx);
        } else return;
        cx.stop_propagation();
      })
      .child(h_flex().gap(8).items_center().child(div().flex_1().min_w(0).truncate().text_size(15).font_semibold().text_color(t.foreground)
        .child(`${kind === "delete" ? "Delete" : "Hold"} “${task.title}”?`)).child(div().text_color(t.dim).child(`#${task.id}`)))
      .child(h_flex().flex_none().child(text))
      .child(div().flex_1())
      .child(h_flex().justify_end().gap(8).children(buttons));
  }
}
