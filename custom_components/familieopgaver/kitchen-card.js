/* Familieopgaver: separate child and parent cards for Home Assistant.
 * Credentials are never stored. Parent mutations are checked server-side.
 */
const FO_STYLE = `
:host{display:block;color:var(--primary-text-color)}
ha-card{display:block;padding:18px;border-radius:16px}
h2{font-size:1.28rem;margin:0} h3{margin:20px 0 8px;font-size:1.04rem}
.top{display:flex;align-items:center;justify-content:space-between;gap:12px}
.coins{font-weight:750;font-size:1.25rem;white-space:nowrap}
.item{display:flex;align-items:center;justify-content:space-between;gap:14px;padding:13px 0;border-bottom:1px solid var(--divider-color,#ddd)}
.item:last-child{border-bottom:0}
.name{font-weight:650} .meta{font-size:.87rem;color:var(--secondary-text-color);margin-top:5px}
button{border:0;border-radius:10px;background:var(--primary-color,#477869);color:white;min-height:44px;padding:9px 13px;font:inherit;cursor:pointer}
button:disabled{opacity:.42;cursor:default}
.actions{display:flex;gap:7px;flex-wrap:wrap;justify-content:flex-end}
.note{font-size:.9rem;color:var(--secondary-text-color)}
.error{color:var(--error-color,#b00020)}
details{max-width:100%} summary{cursor:pointer} .pill{font-size:.8rem}
`;
const FO_LABELS = {open:"Ikke udført",pending:"Afventer forælder",done:"Godkendt",planned:"Planlagt"};
const foText = (tag, content, cls) => {
  const el=document.createElement(tag); el.textContent=content ?? "";
  if(cls)el.className=cls; return el;
};
const foButton=(label,click,disabled=false)=>{
  const el=foText("button",label);el.type="button";el.disabled=disabled;
  el.addEventListener("click",click);return el;
};
class FamilieopgaverBaseCard extends HTMLElement {
  setConfig(config) {
    this.config=config || {};this._data=null;this._error="";this._busy=false;
    this._lastFetch=0;this._fetching=false;this._render();
  }
  set hass(value) {
    this._hass=value;
    if(!this._fetching && (!this._data || Date.now()-this._lastFetch>12000)) this._refresh();
  }
  async _refresh() {
    if(!this._hass || this._fetching)return;
    this._fetching=true;
    try {
      this._data=await this._hass.connection.sendMessagePromise({
        type:"familieopgaver/data",...(this.config.entry_id?{entry_id:this.config.entry_id}:{})
      });
      this._error="";this._lastFetch=Date.now();
    } catch(e) {this._error="Kunne ikke hente data. Kontrollér Familieopgaver-integrationen.";}
    finally {this._fetching=false;this._render();}
  }
  async _action(action,payload,question,{needsPassword=false}={}) {
    if(this._busy)return;
    if(!window.confirm(question))return;
    if(needsPassword) {
      const password=window.prompt("Barnets adgangskode til Familieopgaver:");
      if(password===null)return;
      if(!password){this._error="Adgangskode mangler.";this._render();return;}
      payload.child_password=password;
    }
    if(action==="redeem") {
      // Create exactly one purchase id for this button press.
      payload.request_id=crypto.randomUUID().replace(/-/g,"");
    }
    this._busy=true;this._render();
    try {
      await this._hass.connection.sendMessagePromise({
        type:"familieopgaver/action", action,...payload,
        ...(this.config.entry_id?{entry_id:this.config.entry_id}:{})
      });
      this._error="";this._lastFetch=0;
      await this._refresh();
    } catch(e) {this._error="Handlingen mislykkedes. Kontrollér adgangskode og API-nøgler.";}
    finally {this._busy=false;this._render();}
  }
  _shell(heading) {
    if(!this.shadowRoot)this.attachShadow({mode:"open"});
    this.shadowRoot.replaceChildren();
    const st=document.createElement("style");st.textContent=FO_STYLE;this.shadowRoot.append(st);
    const card=document.createElement("ha-card");this.shadowRoot.append(card);
    const top=foText("div","", "top");
    top.append(foText("h2",heading));card.append(top);
    if(this._error)card.append(foText("p",this._error,"error"));
    if(!this._data)card.append(foText("p","Indlæser…","note"));
    return {card,top};
  }
  getCardSize(){return 4;}
}

class FamilieopgaverChildCard extends FamilieopgaverBaseCard {
  _render() {
    const {card,top}=this._shell(this.config?.child_name||"Barn");
    if(!this._data)return;
    const children=this._data.children||[];
    const chosen=this.config.child_id
      ? children.find(x=>Number(x.id)===Number(this.config.child_id))
      : children.find(x=>String(x.name).toLocaleLowerCase("da")===String(this.config.child_name||"").toLocaleLowerCase("da"));
    if(!chosen) {
      card.append(foText("p","Barnet blev ikke fundet. Angiv child_name eller child_id i kortets YAML.","error"));
      return;
    }
    top.firstChild.textContent=chosen.name;
    top.append(foText("div",`🪙 ${chosen.coins} coins`,"coins"));
    card.append(foText("h3","Dagens opgaver"));
    const tasks=chosen.tasks||[];
    if(!tasks.length)card.append(foText("p","Ingen opgaver i dag.","note"));
    for(const task of tasks) {
      const row=foText("div","","item"),left=foText("div");
      left.append(foText("div",task.title,"name"));
      const details=foText("div",`${task.period||"any"} · ${FO_LABELS[task.status]||task.status} · 🪙 ${task.coins}`,"meta");
      left.append(details);
      if(task.comment) {
        const d=document.createElement("details"),s=foText("summary","Kommentar");
        d.append(s,foText("p",task.comment,"note"));left.append(d);
      }
      row.append(left);
      if(task.status==="open" && task.visible_now) {
        row.append(foButton("Markér udført",()=>this._action("complete",
          {child_id:chosen.id,task_id:task.id},
          `Har ${chosen.name} udført: ${task.title}?`,{needsPassword:true}),this._busy));
      } else {
        row.append(foText("span",FO_LABELS[task.status]||task.status,"pill"));
      }
      card.append(row);
    }
    card.append(foText("h3","Indløs belønninger"));
    const rewards=(this._data.rewards||[]).filter(r=>r.active &&
      (r.eligible_child_ids||[]).includes(chosen.id));
    if(!rewards.length)card.append(foText("p","Ingen belønninger tilgængelige.","note"));
    for(const reward of rewards) {
      const row=foText("div","","item"),left=foText("div");
      left.append(foText("div",reward.title,"name"));
      left.append(foText("div",`🪙 ${reward.cost} coins`,"meta"));
      row.append(left);
      row.append(foButton("Indløs",()=>this._action("redeem",
        {child_id:chosen.id,reward_id:reward.id},
        `Indløs ${reward.title} for ${reward.cost} coins fra ${chosen.name}s saldo?`,
        {needsPassword:true}),this._busy || chosen.coins<reward.cost));
      card.append(row);
    }
  }
}

class FamilieopgaverParentCard extends FamilieopgaverBaseCard {
  _render() {
    const {card}=this._shell("Forældregodkendelser");
    if(!this._hass?.user?.is_admin) {
      card.append(foText("p","Log ind i Home Assistant med din egen administratorkonto for at godkende opgaver.","note"));
      return;
    }
    if(!this._data)return;
    const children=this._data.children||[];
    const names=new Map(children.map(c=>[c.id,c.name]));
    const all=(this._data.completions?.items||[]);
    const pending=all.filter(x=>x.status==="pending");
    card.append(foText("h3",`Opgaver til godkendelse (${pending.length})`));
    if(!pending.length)card.append(foText("p","Ingen opgaver afventer godkendelse.","note"));
    for(const task of pending) {
      const row=foText("div","","item"),left=foText("div");
      left.append(foText("div",`${names.get(task.child_id)||"Barn"} · ${task.title||"Opgave"}`,"name"));
      left.append(foText("div",`${task.completed_on||task.day||"I dag"} · 🪙 ${task.earned||0}`,"meta"));
      const actions=foText("div","","actions");
      actions.append(foButton("Godkend",()=>this._action("approve",{
        child_id:task.child_id,task_id:task.task_id,day:task.day
      },`Godkend ${task.title||"opgaven"} for ${names.get(task.child_id)||"barnet"}?`),this._busy));
      actions.append(foButton("Afvis",()=>this._action("reject",{
        child_id:task.child_id,task_id:task.task_id,day:task.day
      },`Afvis ${task.title||"opgaven"}?`),this._busy));
      row.append(left,actions);card.append(row);
    }
    const rewards=(this._data.redemptions?.items||[]).filter(r=>r.status==="pending");
    card.append(foText("h3",`Belønninger til udlevering (${rewards.length})`));
    if(!rewards.length)card.append(foText("p","Ingen belønninger afventer.","note"));
    for(const reward of rewards) {
      const row=foText("div","","item"),left=foText("div");
      left.append(foText("div",`${names.get(reward.child_id)||"Barn"} · ${reward.title||"Belønning"}`,"name"));
      left.append(foText("div",`🪙 ${reward.paid} · ${reward.day}`,"meta"));
      const actions=foText("div","","actions");
      actions.append(foButton("Udleveret",()=>this._action("deliver",
        {redemption_id:reward.id},`Registrér ${reward.title||"belønningen"} som udleveret?`),this._busy));
      actions.append(foButton("Refundér",()=>this._action("refund",
        {redemption_id:reward.id},`Refundér ${reward.paid} coins?`),this._busy));
      row.append(left,actions);card.append(row);
    }
  }
}
if(!customElements.get("familieopgaver-child-card"))
  customElements.define("familieopgaver-child-card",FamilieopgaverChildCard);
if(!customElements.get("familieopgaver-parent-card"))
  customElements.define("familieopgaver-parent-card",FamilieopgaverParentCard);
window.customCards=window.customCards||[];
window.customCards.push(
  {type:"familieopgaver-child-card",name:"Familieopgaver – barn",description:"Et barn, dagens opgaver og belønninger."},
  {type:"familieopgaver-parent-card",name:"Familieopgaver – forælder",description:"Godkend opgaver og udlever belønninger."}
);
