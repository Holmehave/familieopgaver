/* Familieopgaver kitchen card – no external dependencies and no stored passwords. */
class FamilieopgaverKitchenCard extends HTMLElement {
  setConfig(config) {
    this.config = config || {};
    this._childId = Number(this.config.child_id || 0);
    this._loading = false;
    this._data = null;
    this._error = "";
    this._lastFetch = 0;
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._loading && (!this._data || Date.now() - this._lastFetch > 15000)) {
      this._load();
    }
  }

  async _load() {
    if (!this._hass || this._loading) return;
    this._loading = true;
    try {
      this._data = await this._hass.connection.sendMessagePromise({
        type: "familieopgaver/data",
      });
      this._lastFetch = Date.now();
      this._error = "";
    } catch (e) {
      this._error = "Kunne ikke hente oplysninger fra Familieopgaver.";
    } finally {
      this._loading = false;
      this._render();
    }
  }

  async _do(action, childId, id, label, amount) {
    if (this._busy) return;
    const ids = {child_id: childId};
    if (["complete", "parent-complete", "approve", "reject"].includes(action)) {
      ids.task_id = id;
    } else if (action === "redeem") {
      ids.reward_id = id;
    } else if (["deliver", "refund"].includes(action)) {
      ids.redemption_id = id;
    } else if (action === "adjust-coins") {
      ids.delta = amount;
    }
    const parentAction = !["complete", "redeem"].includes(action);
    if (!parentAction) {
      const password = window.prompt("Indtast barnets adgangskode for at fortsætte:");
      if (password === null) return;
      if (!password) {
        this._error = "Adgangskode mangler.";
        this._render();
        return;
      }
      ids.child_password = password;
    }
    if (!window.confirm(label)) return;
    if (["approve", "reject"].includes(action)) ids.day = this._data.date;
    if (action === "redeem") {
      // One id for one deliberate purchase, never reused for a different purchase.
      ids.request_id = crypto.randomUUID().replace(/-/g, "");
    }
    this._busy = true;
    try {
      await this._hass.connection.sendMessagePromise({
        type: "familieopgaver/action",
        action,
        ...ids,
      });
      this._error = "";
      this._lastFetch = 0;
      await this._load();
    } catch (e) {
      this._error = "Handlingen blev ikke gennemført. Kontrollér API-nøgler og adgangskode.";
    } finally {
      this._busy = false;
      this._render();
    }
  }

  _render() {
    if (!this.shadowRoot) this.attachShadow({mode: "open"});
    const root = this.shadowRoot;
    root.replaceChildren();
    const style = document.createElement("style");
    style.textContent = `
      :host{display:block;color:var(--primary-text-color)}
      article{background:var(--ha-card-background,var(--card-background-color));border-radius:16px;padding:20px;box-shadow:var(--ha-card-box-shadow)}
      header{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
      h2{margin:0;font-size:1.35rem}
      select,button{font:inherit;border:1px solid var(--divider-color,#aaa);border-radius:9px;padding:9px;background:var(--card-background-color);color:inherit;min-height:44px}
      button{cursor:pointer;background:var(--primary-color,#387e68);color:white;border:0}
      button:disabled{opacity:.45;cursor:default}
      .item{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:13px 0;border-bottom:1px solid var(--divider-color,#ddd)}
      .item span{display:block;color:var(--secondary-text-color);font-size:.87rem;margin-top:3px}
      .item strong{display:block}
      .actions{display:flex;gap:7px;flex-wrap:wrap}
      .warn{color:var(--error-color,#b00020)}
      .balance{font-size:1.25rem;font-weight:bold}
      h3{margin:22px 0 3px}
      .empty{color:var(--secondary-text-color)}
    `;
    root.appendChild(style);
    const article = document.createElement("article");
    root.appendChild(article);
    const title = document.createElement("h2");
    title.textContent = "Familieopgaver";
    article.appendChild(title);
    if (this._error) {
      const err = document.createElement("p");
      err.className = "warn";
      err.textContent = this._error;
      article.appendChild(err);
    }
    if (!this._data) {
      const p = document.createElement("p");
      p.textContent = "Henter familiens opgaver…";
      article.appendChild(p);
      return;
    }

    const children = (this._data.children || []);
    if (!children.length) return;
    if (!children.some(c => c.id === this._childId)) this._childId = children[0].id;
    const current = children.find(c => c.id === this._childId);
    if (!current) return;

    const header = document.createElement("header");
    const selector = document.createElement("select");
    selector.setAttribute("aria-label", "Vælg barn");
    for (const child of children) {
      const opt = document.createElement("option");
      opt.value = String(child.id);
      opt.textContent = child.name;
      opt.selected = child.id === this._childId;
      selector.appendChild(opt);
    }
    selector.addEventListener("change", () => {
      this._childId = Number(selector.value);
      this._render();
    });
    header.appendChild(selector);
    const balance = document.createElement("div");
    balance.className = "balance";
    balance.textContent = `🪙 ${current.coins} coins`;
    header.appendChild(balance);
    article.appendChild(header);
    if (this._hass?.user?.is_admin) {
      const row = document.createElement("div");
      row.className = "actions";
      const btn = document.createElement("button");
      btn.textContent = "Justér coins";
      btn.onclick = () => {
        const input = window.prompt("Antal coins (+ eller -):");
        if (input === null) return;
        const delta = Number(input);
        if (!Number.isInteger(delta) || delta === 0 || Math.abs(delta) > 10000) {
          this._error = "Skriv et helt tal mellem -10000 og 10000 (ikke nul).";
          this._render();
          return;
        }
        this._do("adjust-coins", current.id, 0,
          `Justér saldoen med ${delta} coins?`, delta);
      };
      row.appendChild(btn);
      article.appendChild(row);
    }

    const addHeader = value => {
      const h = document.createElement("h3");
      h.textContent = value;
      article.appendChild(h);
    };
    const addButton = (container, text, disabled, callback) => {
      const button = document.createElement("button");
      button.textContent = text;
      button.disabled = disabled || Boolean(this._busy);
      button.addEventListener("click", callback);
      container.appendChild(button);
    };

    addHeader("Dagens opgaver");
    const tasks = current.tasks || [];
    if (!tasks.length) {
      const p = document.createElement("p");
      p.className = "empty";
      p.textContent = "Ingen opgaver i dag.";
      article.appendChild(p);
    }
    for (const task of tasks) {
      const row = document.createElement("div");
      row.className = "item";
      const info = document.createElement("div");
      const heading = document.createElement("strong");
      heading.textContent = task.title;
      info.appendChild(heading);
      const detail = document.createElement("span");
      detail.textContent = `${task.period || "Hele dagen"} · ${task.status} · 🪙 ${task.coins}`;
      info.appendChild(detail);
      if (task.comment) {
        const comment = document.createElement("span");
        comment.textContent = task.comment;
        info.appendChild(comment);
      }
      row.appendChild(info);
      const buttons = document.createElement("div");
      buttons.className = "actions";
      if (task.status === "open" && task.visible_now) {
        addButton(buttons, "Udfør", false, () => this._do("complete", current.id, task.id, "Markér opgaven som udført?"));
        if (this._hass?.user?.is_admin) {
          addButton(buttons, "Udfør som forælder", false, () =>
            this._do("parent-complete", current.id, task.id, "Godkend som gennemført uden barnets adgangskode?"));
        }
      } else if (task.status === "pending" && this._hass?.user?.is_admin) {
        addButton(buttons, "Godkend", false, () => this._do("approve", current.id, task.id, "Godkend opgaven?"));
        addButton(buttons, "Afvis", false, () => this._do("reject", current.id, task.id, "Afvis opgaven?"));
      }
      row.appendChild(buttons);
      article.appendChild(row);
    }

    addHeader("Belønninger");
    const rewards = (this._data.rewards || []).filter(r => r.active && (r.eligible_child_ids || []).includes(current.id));
    if (!rewards.length) {
      const p = document.createElement("p");
      p.className = "empty";
      p.textContent = "Ingen belønninger tilgængelige.";
      article.appendChild(p);
    }
    for (const reward of rewards) {
      const row = document.createElement("div");
      row.className = "item";
      const info = document.createElement("div");
      const heading = document.createElement("strong");
      heading.textContent = reward.title;
      info.appendChild(heading);
      const detail = document.createElement("span");
      detail.textContent = `🪙 ${reward.cost} coins`;
      info.appendChild(detail);
      row.appendChild(info);
      addButton(row, "Indløs", current.coins < reward.cost, () =>
        this._do("redeem", current.id, reward.id,
          `Køb ${reward.title} for ${reward.cost} coins?`));
      article.appendChild(row);
    }

    addHeader("Ugens opgaver");
    const weekly = (this._data.week?.children || []).find(c => c.id === current.id);
    const weeklyTasks = weekly?.tasks || [];
    if (!weeklyTasks.length) {
      const note = document.createElement("p");
      note.className = "empty";
      note.textContent = "Ingen planlagte opgaver.";
      article.appendChild(note);
    }
    for (const task of weeklyTasks.slice(0, 40)) {
      const row = document.createElement("div");
      row.className = "item";
      const info = document.createElement("div");
      const heading = document.createElement("strong");
      heading.textContent = task.title;
      info.appendChild(heading);
      const detail = document.createElement("span");
      detail.textContent = `${task.day} · ${task.status} · 🪙 ${task.coins}`;
      info.appendChild(detail);
      row.appendChild(info);
      article.appendChild(row);
    }

    addHeader("Indløste belønninger");
    const redemptions = (this._data.redemptions?.items || [])
      .filter(x => x.child_id === current.id);
    if (!redemptions.length) {
      const p = document.createElement("p");
      p.className = "empty";
      p.textContent = "Ingen indløsninger endnu.";
      article.appendChild(p);
    }
    for (const redemption of redemptions.slice(0, 30)) {
      const row = document.createElement("div");
      row.className = "item";
      const info = document.createElement("div");
      const name = document.createElement("strong");
      name.textContent = redemption.title || "Belønning";
      info.appendChild(name);
      const detail = document.createElement("span");
      detail.textContent = `${redemption.day} · ${redemption.status} · 🪙 ${redemption.paid}`;
      info.appendChild(detail);
      row.appendChild(info);
      if (this._hass?.user?.is_admin && redemption.status === "pending") {
        const actions = document.createElement("div");
        actions.className = "actions";
        addButton(actions, "Udlevér", false, () => this._do("deliver", current.id, redemption.id,
          "Registrér belønningen som udleveret?"));
        addButton(actions, "Refundér", false, () => this._do("refund", current.id, redemption.id,
          "Refundér coins for belønningen?"));
        row.appendChild(actions);
      }
      article.appendChild(row);
    }

    addHeader("Historik over opgaver");
    const completions = (this._data.completions?.items || []).filter(x => x.child_id === current.id);
    for (const task of completions.slice(0, 30)) {
      const row = document.createElement("div");
      row.className = "item";
      const label = document.createElement("div");
      label.textContent = `${task.title || "Opgave"} · ${task.day} · ${task.status}`;
      row.appendChild(label);
      article.appendChild(row);
    }
  }

  getCardSize() { return 5; }
}
customElements.define("familieopgaver-kitchen-card", FamilieopgaverKitchenCard);
window.customCards = window.customCards || [];
window.customCards.push({
  type: "familieopgaver-kitchen-card",
  name: "Familieopgaver – køkkenskærm",
  description: "Opgaver og belønninger med bekræftede handlinger.",
});
