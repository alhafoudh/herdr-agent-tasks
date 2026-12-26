// The Tasks panel, and its overlays: the same mod opened with other props.
//   {}                                   the list
//   { menu: { task, where, full } }      status and row menu (popup)
//   { ask: { kind, task, where } }       question before a hold or delete (dialog)
//   { modal: { task | null, where } }    one task (dialog); null adds a new one

import { View } from "gpui-kit";
import { props } from "herdr";
import { List } from "./list.js";
import { Menu } from "./menu.js";
import { Ask } from "./ask.js";
import { Modal } from "./modal.js";

export default class AgentTasks extends View {
  init(_props, cx) {
    const p = props() ?? {};
    this.part = p.modal ? new Modal(p.modal, p.overlay, cx)
      : p.ask ? new Ask(p.ask, p.overlay, cx)
      : p.menu ? new Menu(p.menu, p.overlay, cx)
      : new List(cx);
  }

  render(cx) {
    return this.part.render(cx);
  }

  async close() {
    this.part.close?.();
  }
}
