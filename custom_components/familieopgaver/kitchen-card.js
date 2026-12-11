/* Familieopgaver child cards: only children act from Home Assistant.
 * Parents review pending chores in the original Familieopgaver app.
 */
const FO_STYLE = `
:host{display:block;color:var(--primary-text-color)}
ha-card{display:block;padding:18px;border-radius:16px}
h2{font-size:1.28rem;margin:0} h3{margin:20px 0 8px;font-size:1.04rem}
.identity{display:flex;align-items:center;gap:12px;min-width:0}
.avatar{width:62px;height:62px;flex-shrink:0;object-fit:cover;border-radius:50%;background:var(--secondary-background-color,#e4e6e9)}
.avatar-fallback{display:grid;place-items:center;font-size:1.5rem;font-weight:700}
.status-pending{color:var(--warning-color,#a66a00);font-weight:600}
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
    // The avatar is served as a data URI from Home Assistant, not directly
    // from the private Docker app on a potentially different protocol.
    top.firstChild.remove();
    const identity=foText("div","","identity");
    if (typeof chosen.avatar_image==="string" && chosen.avatar_image.startsWith("data:image/webp;base64,")) {
      const avatar=document.createElement("img");
      avatar.className="avatar";avatar.src=chosen.avatar_image;
      avatar.alt=`${chosen.name}s avatar`;
      identity.append(avatar);
    } else {
      const fallback=foText("div",chosen.name.slice(0,1).toUpperCase(),"avatar avatar-fallback");
      fallback.setAttribute("aria-hidden","true");identity.append(fallback);
    }
    identity.append(foText("h2",chosen.name));
    top.prepend(identity);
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

if(!customElements.get("familieopgaver-child-card"))
  customElements.define("familieopgaver-child-card",FamilieopgaverChildCard);
window.customCards=window.customCards||[];
window.customCards.push(
  {type:"familieopgaver-child-card",name:"Familieopgaver – barn",description:"Avatar, dagens opgaver og belønninger. Godkendelser foretages i Familieopgaver."}
);
