import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
from calendar import monthrange
from contextlib import closing
from datetime import date, datetime, time, timedelta
from html import escape
from http.cookies import SimpleCookie, CookieError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

APP_VERSION = "16.4-beta.1"
DB = Path(os.getenv("DB_PATH", "data/familie.sqlite3"))
TZ = ZoneInfo(os.getenv("TZ", "Europe/Copenhagen"))
API_KEY = os.getenv("HA_TOKEN", "")
API_CHILD_ACTION_KEY = os.getenv("HA_CHILD_ACTION_TOKEN", "")
API_PARENT_ACTION_KEY = os.getenv("HA_PARENT_ACTION_TOKEN", "")
SECURE = os.getenv("COOKIE_SECURE") == "1"
STYLE = Path(__file__).with_name("style.css").read_bytes()
PWA_DIR = Path(__file__).with_name("pwa")
ART = json.loads((PWA_DIR / "art/catalog.json").read_text(encoding="utf-8"))
PWA_ASSETS = {
    "/pwa/coin.webp": ("coin.webp", "image/webp"),
    **{f"/pwa/celebration-{name}.webp": (f"celebration-{name}.webp", "image/webp")
       for name in ("complete", "requested", "approved")},
    "/pwa/thumb-troll.svg": ("thumb-troll.svg", "image/svg+xml"),
    "/pwa/thumb-troll.png": ("thumb-troll.png", "image/png"),
    "/pwa/redeem-troll.svg": ("redeem-troll.svg", "image/svg+xml"),
    "/pwa/redeem-troll.png": ("redeem-troll.png", "image/png"),
    **{f"/pwa/art/{key}.webp": (f"art/{key}.webp", "image/webp")
       for choices in ART.values() for key in choices},
    "/pwa/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
    **{f"/pwa/icon-{size}.png": (f"icon-{size}.png", "image/png") for size in (180, 192, 512)},
}


def connect():
    db = sqlite3.connect(DB, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


def password_hash(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1).hex()


def add_user(db, name, password, parent=False, avatar=""):
    if not name or len(name) > 40 or len(password) < (12 if parent else 8):
        raise ValueError("Brug et navn på højst 40 tegn og en adgangskode på mindst 8 tegn (12 for voksne).")
    salt = secrets.token_bytes(16)
    db.execute("INSERT INTO users(name,salt,password,parent,avatar) VALUES(?,?,?,?,?)",
               (name, salt, password_hash(password, salt), parent, avatar))


def initialize():
    DB.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect()) as db, db:
        db.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY, name TEXT UNIQUE COLLATE NOCASE,
            salt BLOB, password TEXT, parent INTEGER, coins INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS sessions(
            token TEXT PRIMARY KEY, user_id INTEGER REFERENCES users(id), expires INTEGER);
        CREATE TABLE IF NOT EXISTS tasks(
            id INTEGER PRIMARY KEY, title TEXT, coins INTEGER, approval INTEGER,
            daily INTEGER, created TEXT, active INTEGER DEFAULT 1);
        CREATE TABLE IF NOT EXISTS assignments(
            task_id INTEGER REFERENCES tasks(id), child_id INTEGER REFERENCES users(id),
            PRIMARY KEY(task_id,child_id));
        CREATE TABLE IF NOT EXISTS weekly_assignments(
            task_id INTEGER, child_id INTEGER, weekday INTEGER CHECK(weekday BETWEEN 0 AND 6),
            PRIMARY KEY(task_id,weekday),
            FOREIGN KEY(task_id,child_id) REFERENCES assignments(task_id,child_id));
        CREATE TABLE IF NOT EXISTS completions(
            task_id INTEGER, child_id INTEGER, day TEXT, status TEXT,
            PRIMARY KEY(task_id,child_id,day),
            FOREIGN KEY(task_id,child_id) REFERENCES assignments(task_id,child_id));
        CREATE TABLE IF NOT EXISTS rewards(
            id INTEGER PRIMARY KEY, title TEXT, cost INTEGER, active INTEGER DEFAULT 1);
        CREATE TABLE IF NOT EXISTS reward_children(
            reward_id INTEGER NOT NULL REFERENCES rewards(id),
            child_id INTEGER NOT NULL REFERENCES users(id),
            PRIMARY KEY(reward_id,child_id));
        CREATE TABLE IF NOT EXISTS redemptions(
            id INTEGER PRIMARY KEY, reward_id INTEGER REFERENCES rewards(id),
            child_id INTEGER REFERENCES users(id), day TEXT,
            status TEXT DEFAULT 'pending', request_id TEXT UNIQUE);
        """)
        db.execute("BEGIN IMMEDIATE")
        for table, columns in (
            ("users", {"avatar": "TEXT NOT NULL DEFAULT ''"}),
            ("rewards", {"icon": "TEXT NOT NULL DEFAULT ''", "selected_only": "INTEGER NOT NULL DEFAULT 0"}),
            ("redemptions", {"paid": "INTEGER", "title": "TEXT", "icon": "TEXT"}),
            ("tasks", {"icon": "TEXT NOT NULL DEFAULT ''", "scheduled_day": "TEXT", "repeat": "TEXT",
                       "period": "TEXT NOT NULL DEFAULT 'any'", "comment": "TEXT NOT NULL DEFAULT ''"}),
            ("assignments", {"active": "INTEGER NOT NULL DEFAULT 1"}),
            ("completions", {"completed_on": "TEXT", "earned": "INTEGER", "title": "TEXT"}),
        ):
            existing = {column["name"] for column in db.execute(f"PRAGMA table_info({table})")}
            for column, definition in columns.items():
                if column not in existing:
                    db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
        db.execute("""UPDATE redemptions SET
            paid=(SELECT cost FROM rewards WHERE id=reward_id),
            title=(SELECT title FROM rewards WHERE id=reward_id),
            icon=(SELECT icon FROM rewards WHERE id=reward_id)
            WHERE paid IS NULL""")
        db.execute("""UPDATE tasks SET repeat=CASE
            WHEN EXISTS (SELECT 1 FROM weekly_assignments w WHERE w.task_id=tasks.id) THEN 'weekly'
            WHEN daily=1 THEN 'daily' ELSE 'once' END WHERE repeat IS NULL""")
        if not db.execute("SELECT 1 FROM users WHERE parent=1").fetchone():
            add_user(db, os.getenv("ADMIN_NAME", "admin"), os.getenv("ADMIN_PASSWORD", ""), True)


def today():
    return datetime.now(TZ).date().isoformat()


WEEKDAYS = ("Mandag", "Tirsdag", "Onsdag", "Torsdag", "Fredag", "Lørdag", "Søndag")


REPEATS = {"once": "Gentages ikke", "daily": "Dagligt", "weekly": "Ugentligt", "monthly": "Månedligt"}
PERIODS = {"any": ("Hele dagen", 0, 24), "morning": ("Morgen", 5, 11),
           "midday": ("Middag", 11, 16), "evening": ("Aften", 16, 24)}


def occurs(task, day):
    start = task["scheduled_day"] or task["created"]
    current = day.isoformat()
    if current < start:
        return False
    repeat = task["repeat"]
    if repeat == "once":
        return task["scheduled_day"] in (None, current)
    if repeat == "weekly":
        return bool((task["weekdays"] or 0) & (1 << day.weekday()))
    if repeat == "monthly":
        target = min(date.fromisoformat(start).day, monthrange(day.year, day.month)[1])
        return day.day == target
    return True


def tasks_for(db, child_id, day, include_future=False, hour=None):
    current = date.fromisoformat(day)
    tasks = db.execute("""
        SELECT t.*,
               (SELECT SUM(1 << w.weekday) FROM weekly_assignments w
                WHERE w.task_id=t.id AND w.child_id=a.child_id) AS weekdays,
               (SELECT c.status FROM completions c
                WHERE c.task_id=t.id AND c.child_id=a.child_id
                  AND (c.day=? OR c.completed_on=?
                       OR (t.repeat='once' AND t.scheduled_day IS NULL AND c.day=''))
                ORDER BY c.status='done' DESC LIMIT 1) AS completion
        FROM tasks t JOIN assignments a ON a.task_id=t.id
        WHERE a.child_id=? AND a.active=1 AND t.active=1
        ORDER BY t.id DESC
    """, (day, day, child_id)).fetchall()
    visible = []
    for task in tasks:
        scheduled = occurs(task, current)
        if not scheduled and not include_future:
            continue
        if (not scheduled and task["repeat"] == "once"
                and task["scheduled_day"] and task["scheduled_day"] < day):
            continue
        status = task["completion"] or ("open" if scheduled else "planned")
        _, start, end = PERIODS[task["period"]]
        if hour is not None and status == "open" and not start <= hour < end:
            continue
        visible.append(dict(task) | {"status": status})
    return visible


def e(value):
    return escape(str(value), quote=True)


def field(name, label, kind="text", attrs=""):
    return f'<label>{label}<input name="{name}" type="{kind}" required {attrs}></label>'


def action(csrf, route, label, fields="", body="", quiet=False, *, button_class="", disabled=False):
    css_class = "quiet" if quiet else button_class
    return f'''<form method="post" action="/{route}">
    <input type="hidden" name="csrf" value="{csrf}">{fields}{body}
    <button class="{css_class}"{' disabled' if disabled else ''}>{label}</button></form>'''


def hidden(name, value):
    return f'<input type="hidden" name="{name}" value="{e(value)}">'


def card(title, content, *, green_heading=False):
    heading = ' class="green-heading"' if green_heading else ''
    return f'<section><h2{heading}>{title}</h2>{content}</section>'


LABELS = {"open": "Åben", "pending": "Afventer godkendelse", "done": "Klaret", "planned": "Planlagt"}
TASK_COMMENT_LIMIT = 1000


def coin_amount(amount, label="Coins"):
    return (f'<span class="coin-amount"><span class="visually-hidden">{label}: </span>{amount}'
            '<img src="/pwa/coin.webp" alt="" width="24" height="24"></span>')


def task_comment(comment):
    return f'<small class="task-comment">{e(comment)}</small>' if comment else ""


def task_disclosure(heading, comment):
    if not comment:
        return f'<div>{heading}</div>'
    return f'<details class="task-disclosure"><summary>{heading}</summary>{task_comment(comment)}</details>'


def task_list(tasks, child, csrf, day, *, parent=False, week_view=False, empty="Ingen opgaver endnu."):
    rows = []
    for task in tasks:
        control = ""
        if task["status"] == "open" and not week_view:
            key = hidden("id", task["id"]) + hidden("day", day)
            if parent:
                control = action(csrf, "parent-complete", "Godkend som løst", key + hidden("child", child["id"]))
            else:
                control = action(csrf, "complete", "Markér klaret", key)
        period = PERIODS[task["period"]][0]
        status = LABELS[task["status"]]
        title = f'<strong class="with-art">{artwork(task["icon"])}{e(task["title"])}</strong>'
        metadata = f'{period} · {status}'
        if parent and not week_view:
            frequency = REPEATS[task["repeat"]]
            if task["weekdays"]:
                days = [name for index, name in enumerate(WEEKDAYS) if task["weekdays"] & (1 << index)]
                frequency += " · " + ", ".join(days)
            metadata = f'{frequency} · {period}'
            if task["status"] != "open":
                metadata += f' · {status}'
        task_content = task_disclosure(f'{title}<small>{metadata}</small>', task["comment"])
        rows.append(f'<li class="coin-row">{task_content}{coin_amount(task["coins"])}{control}</li>')
    if not rows:
        return f'<p>{empty}</p>'
    list_class = ' class="no-row-dividers"' if parent else ''
    return f'<ul{list_class}>' + "".join(rows) + '</ul>'


def task_rows(db, child, csrf):
    now = datetime.now(TZ)
    day = now.date().isoformat()
    tasks = tasks_for(db, child["id"], day, hour=now.hour)
    return task_list(tasks, child, csrf, day)


def select(name, label, choices, selected):
    options = "".join(
        f'<option value="{e(value)}"{" selected" if value == selected else ""}>{e(text)}</option>'
        for value, text in choices.items()
    )
    return f'<label>{label}<select name="{name}">{options}</select></label>'


def artwork(key):
    if not key:
        return ""
    return f'<img class="illustration" src="/pwa/art/{e(key)}.webp" alt="" width="48" height="48">'


def art_choice(group, value):
    if value and value not in ART[group]:
        raise ValueError("Vælg et gyldigt ikon.")
    return value


def art_picker(group, current=""):
    avatar = group == "avatar"
    field_name = "avatar" if avatar else "icon"
    title = "Vælg troldeavatar" if avatar else "Vælg ikon"
    options = {"": "Ingen avatar" if avatar else "Intet ikon"} | ART[group]
    choices = "".join(
        f'<label><input type="radio" name="{field_name}" value="{key}"'
        f'{" checked" if key == current else ""}><span>{artwork(key)}{e(name)}</span></label>'
        for key, name in options.items()
    )
    return f'<details><summary>{title}</summary><fieldset class="art-picker"><legend>{title}</legend>{choices}</fieldset></details>'


def task_form(db, csrf, children, task=None):
    values = dict(task) if task else {"title": "", "coins": 5, "approval": 0,
                                     "scheduled_day": today(), "repeat": "once", "period": "any"}
    body = field("title", "Opgavens navn", attrs=f'maxlength="120" value="{e(values["title"])}"')
    body += (f'<label>Kommentar (valgfri)<textarea name="comment" rows="3" maxlength="{TASK_COMMENT_LIMIT}">'
             f'{e(values.get("comment", ""))}</textarea></label>')
    body += field("coins", "Coins", "number", f'min="0" max="1000" value="{values["coins"]}"')
    scheduled = values["scheduled_day"] or ""
    body += f'<label>Dato / startdato<input name="scheduled_day" type="date" value="{e(scheduled)}"{" required" if scheduled else ""}></label>'
    body += select("repeat", "Gentagelse", REPEATS, values["repeat"])
    body += art_picker("task", values.get("icon", ""))
    body += select("period", "Tidspunkt", {
        key: f"{label} ({start:02d}–{end:02d})" if key != "any" else label
        for key, (label, start, end) in PERIODS.items()
    }, values["period"])
    checked = " checked" if values["approval"] else ""
    body += f'<label class="check"><input type="checkbox" name="approval"{checked}>Kræv godkendelse</label>'
    assigned = set()
    week = {}
    if task:
        assigned = {row["child_id"] for row in db.execute(
            "SELECT child_id FROM assignments WHERE task_id=? AND active=1", (task["id"],))}
        week = {row["weekday"]: str(row["child_id"]) for row in db.execute(
            "SELECT weekday,child_id FROM weekly_assignments WHERE task_id=?", (task["id"],))}
    checks = "".join(
        f'<label class="check"><input type="checkbox" name="child" value="{child["id"]}"'
        f'{" checked" if child["id"] in assigned else ""}>{e(child["name"])}</label>'
        for child in children
    )
    options = {"": "Ingen opgave"} | {str(child["id"]): child["name"] for child in children}
    weekdays = "".join(select(f"weekday_{index}", name, options, week.get(index, ""))
                       for index, name in enumerate(WEEKDAYS))
    body += (f'<fieldset><legend>Tildel til</legend>{checks}'
             '<small>Bruges til engangsopgaver samt daglige og månedlige opgaver.</small></fieldset>')
    body += ('<fieldset><legend>Ugeplan – ét barn pr. ugedag</legend>'
             '<p>Vælg <strong>Ugentligt</strong> under Gentagelse, og fordel opgaven her.</p>'
             f'{weekdays}</fieldset>')
    if task:
        return action(csrf, "edit-task", "Gem opgave", hidden("id", task["id"]), body)
    return action(csrf, "task", "Opret opgave", body=body)


def users_card(db, csrf):
    rows = []
    roles = {"child": "Barn", "parent": "Voksen"}
    multiple_parents = db.execute("SELECT COUNT(*) FROM users WHERE parent=1").fetchone()[0] > 1
    for user in db.execute("SELECT id,name,parent,avatar FROM users WHERE name IS NOT NULL ORDER BY name"):
        key = hidden("id", user["id"])
        role = "parent" if user["parent"] else "child"
        name = field("name", "Navn", attrs=f'maxlength="40" value="{e(user["name"])}"')
        role_field = select("role", "Rolle", roles, role)
        password = field("password", "Ny adgangskode", "password",
                         f'minlength="{12 if user["parent"] else 8}" maxlength="256" autocomplete="new-password"')
        forms = action(csrf, "edit-user", "Gem medlem", key, name + role_field + art_picker("avatar", user["avatar"]))
        forms += action(csrf, "reset-password", "Nulstil adgangskode", key, password)
        if not user["parent"]:
            delta = field("delta", "Ændring i coins (fx 10 eller -5)", "number", 'step="1"')
            forms += action(csrf, "adjust-coins", "Opdatér saldo", key, delta)
        if not user["parent"] or multiple_parents:
            warning = (f'<p>Vil du slette {e(user["name"])}? Kontoen, saldoen og afventende indløsninger '
                       'og godkendelser fjernes. Afsluttet historik vises under Slettet medlem.</p>')
            deletion = action(csrf, "delete-user", "Bekræft sletning", key, warning, button_class="danger")
            forms += f'<details class="member-delete"><summary>Slet medlem</summary>{deletion}</details>'
        rows.append(f'<details class="member"><summary class="with-art">{artwork(user["avatar"])}{e(user["name"])}</summary>{forms}</details>')
    return '<section aria-label="Familiemedlemmer">' + "".join(rows) + "</section>"


def history_card(db):
    rows = []
    for item in db.execute("""SELECT COALESCE(c.title,t.title) AS title,COALESCE(u.name,'Slettet medlem') AS name,
        COALESCE(c.completed_on,NULLIF(c.day,'')) AS solved_date
        FROM completions c JOIN tasks t ON t.id=c.task_id JOIN users u ON u.id=c.child_id
        WHERE c.status='done' ORDER BY solved_date DESC,c.rowid DESC"""):
        shown = date.fromisoformat(item["solved_date"]).strftime("%d.%m.%Y") if item["solved_date"] else "Dato ukendt"
        rows.append(f'<li><div><strong>{e(item["title"])}</strong><small>{e(item["name"])} · {shown}</small></div></li>')
    content = '<ul class="no-row-dividers">' + "".join(rows) + '</ul>' if rows else '<p>Ingen løste opgaver endnu.</p>'
    if len(rows) > 5:
        content = f'<div class="history-scroll" tabindex="0" role="region" aria-label="Løste opgaver">{content}</div>'
    return card("Opgavehistorik", content, green_heading=True)


PARENT_TABS = {"overblik": "Familien", "opgaver": "Opgaver",
               "beloenninger": "Belønninger", "brugere": "Rediger"}
EDIT_SECTIONS = {"opgaver": "Opgaver", "beloenninger": "Belønninger", "medlemmer": "Medlemmer"}
EDIT_ACTION_SECTIONS = {
    "task": "opgaver", "edit-task": "opgaver", "archive-task": "opgaver",
    "reward": "beloenninger", "edit-reward": "beloenninger", "archive-reward": "beloenninger",
    "user": "medlemmer", "edit-user": "medlemmer", "reset-password": "medlemmer",
    "adjust-coins": "medlemmer", "delete-user": "medlemmer",
}
ACTION_TABS = {
    "parent-redeem": "beloenninger", "deliver": "beloenninger", "refund": "beloenninger",
    "approve-redeem": "beloenninger", "reject-redeem": "beloenninger",
}


def member_overview(db, child, csrf, current):
    today = current.isoformat()
    monday = current - timedelta(days=current.weekday())
    completion_days = {row["task_id"]: row["completed_on"] for row in db.execute(
        "SELECT task_id,completed_on FROM completions WHERE child_id=? AND day='' AND completed_on IS NOT NULL",
        (child["id"],))}
    week = []
    for offset, weekday in enumerate(WEEKDAYS):
        date_in_week = monday + timedelta(days=offset)
        day = date_in_week.isoformat()
        tasks = tasks_for(db, child["id"], day)
        # Older one-off tasks without a date stay open until completed.
        # Show each once in the week, on its completion date or today's date.
        tasks = [task for task in tasks if task["repeat"] != "once" or task["scheduled_day"]
                 or day == completion_days.get(task["id"], max(today, task["created"]))]
        shown_date = date_in_week.strftime("%d.%m.")
        label = " · I dag" if date_in_week == current else ""
        rows = task_list(tasks, child, csrf, day, parent=True, week_view=True, empty="Ingen opgaver")
        week.append(f'<div class="week-day"><h4>{weekday} {shown_date}{label}</h4>{rows}</div>')
    daily = task_list(tasks_for(db, child["id"], today), child, csrf, today,
                      parent=True, empty="Ingen opgaver i dag")
    name = f'<span class="with-art">{artwork(child["avatar"])}{e(child["name"])}</span>'
    balance = coin_amount(child["coins"], "Saldo i coins")
    return ('<section class="member-overview"><details class="member-week">'
            f'<summary class="green-heading">{name}{balance}'
            '<span class="member-week-toggle">Vis i dag</span></summary>'
            f'<h3>Uge {current.isocalendar().week}</h3>{"".join(week)}</details>'
            f'<div class="member-today">{daily}</div></section>')


def parent_overview(db, csrf, children):
    pending = []
    for item in db.execute("""SELECT c.*, COALESCE(c.title,t.title) AS display_title, t.comment, u.name FROM completions c
        JOIN tasks t ON t.id=c.task_id JOIN users u ON u.id=c.child_id WHERE c.status='pending'"""):
        key = hidden("id", item["task_id"]) + hidden("child", item["child_id"]) + hidden("day", item["day"])
        buttons = action(csrf, "approve", "Godkend", key) + action(csrf, "reject", "Send tilbage", key, quiet=True)
        completed_on = item["completed_on"] or item["day"]
        shown_date = f" · {completed_on}" if completed_on else ""
        heading = f'<strong>{e(item["display_title"])}</strong><small>{e(item["name"])}{shown_date}</small>'
        pending.append(f'<li>{task_disclosure(heading, item["comment"])}<div class="buttons">{buttons}</div></li>')
    approvals = '<ul>' + "".join(pending) + '</ul>' if pending else '<p>Ingen opgaver afventer godkendelse.</p>'
    current = datetime.now(TZ).date()
    overview = "".join(member_overview(db, child, csrf, current) for child in children)
    return (card("Til godkendelse", approvals, green_heading=True)
            + '<div class="grid">' + (overview or '<p>Der er ingen børnebrugere endnu.</p>') + '</div>')


def task_heading(task):
    return (f'<span class="with-art">{artwork(task["icon"])}{e(task["title"])}</span>'
            f'{coin_amount(task["coins"])}')


def edit_tasks(db, csrf, children):
    create_task = task_form(db, csrf, children) if children else '<p>Opret en børnebruger for at tildele opgaver.</p>'
    tasks = []
    for item in db.execute("SELECT * FROM tasks WHERE active=1 ORDER BY id DESC"):
        archive = action(csrf, "archive-task", "Arkivér", hidden("id", item["id"]), quiet=True)
        edit = task_form(db, csrf, children, item)
        tasks.append(f'<details class="active-task"><summary class="coin-row">{task_heading(item)}</summary>{edit}{archive}</details>')
    return ('<div class="grid">' + card("Rediger opgaver", "".join(tasks) or '<p>Ingen aktive opgaver.</p>', green_heading=True)
            + card("Opret opgave", create_task, green_heading=True) + '</div>')


def parent_tasks(db):
    tasks = []
    for item in db.execute("SELECT * FROM tasks WHERE active=1 ORDER BY id DESC"):
        heading = task_heading(item)
        if item["comment"]:
            tasks.append(f'<details class="active-task"><summary class="coin-row">{heading}</summary>'
                         f'{task_comment(item["comment"])}</details>')
        else:
            tasks.append(f'<div class="coin-row task-title">{heading}</div>')
    archived = "".join(f'<li>{e(item["title"])}</li>' for item in db.execute(
        "SELECT title FROM tasks WHERE active=0 ORDER BY id DESC"))
    archive_card = (card("Arkiverede opgaver", f'<details><summary>Se arkivet</summary><ul>{archived}</ul></details>')
                    if archived else "")
    return ('<div class="grid">' + card("Aktive opgaver", "".join(tasks) or '<p>Ingen aktive opgaver.</p>', green_heading=True)
            + history_card(db) + archive_card + '</div>')


REDEMPTION_STATUS = {"requested": "Afventer forældregodkendelse", "pending": "Afventer udlevering", "done": "Udleveret", "refunded": "Refunderet", "rejected": "Afvist"}


def reward_form(db, csrf, children, reward=None):
    title = reward["title"] if reward else ""
    cost = reward["cost"] if reward else 1
    body = field("title", "Belønningens navn", attrs=f'maxlength="120" value="{e(title)}"')
    body += field("cost", "Pris i coins", "number", f'min="1" max="10000" value="{cost}"')
    body += art_picker("reward", reward["icon"] if reward else "")
    selected = bool(reward and reward["selected_only"])
    body += select("audience", "Gælder for", {"all": "Alle børn", "selected": "Udvalgte børn"},
                   "selected" if selected else "all")
    ids = set()
    if reward:
        ids = {row["child_id"] for row in db.execute(
            "SELECT child_id FROM reward_children WHERE reward_id=?", (reward["id"],))}
    checks = "".join(
        f'<label class="check"><input type="checkbox" name="reward_child" value="{child["id"]}"'
        f'{" checked" if child["id"] in ids else ""}>{e(child["name"])}</label>' for child in children
    )
    body += '<fieldset><legend>Udvalgte børn</legend><small>Bruges, når belønningen gælder udvalgte børn.</small>' + checks + "</fieldset>"
    if reward:
        return action(csrf, "edit-reward", "Gem belønning", hidden("id", reward["id"]), body)
    return action(csrf, "reward", "Opret belønning", body=body)


def edit_rewards(db, csrf, children):
    rewards = []
    for item in db.execute("SELECT * FROM rewards WHERE active=1 ORDER BY id DESC"):
        title = f'<span class="with-art">{artwork(item["icon"])}{e(item["title"])}</span>'
        edit = reward_form(db, csrf, children, item)
        archive = action(csrf, "archive-reward", "Arkivér", hidden("id", item["id"]), quiet=True)
        rewards.append(f'<details class="active-reward"><summary class="coin-row">{title}'
                       f'{coin_amount(item["cost"])}</summary>{edit}{archive}</details>')
    return ('<div class="grid">' + card("Rediger belønninger", "".join(rewards) or '<p>Ingen aktive belønninger.</p>', green_heading=True)
            + card("Opret belønning", reward_form(db, csrf, children), green_heading=True) + '</div>')


def parent_rewards(db, csrf, children):
    pending = []
    finished = []
    for item in db.execute("""SELECT d.*,COALESCE(u.name,'Slettet medlem') AS name FROM redemptions d
        JOIN users u ON u.id=d.child_id ORDER BY d.id DESC"""):
        title = f'<strong class="with-art">{artwork(item["icon"])}{e(item["title"])}</strong>'
        information = f'<small>{e(item["name"])} · {e(item["day"])} · {REDEMPTION_STATUS[item["status"]]}</small>'
        if item["status"] == "requested":
            key = hidden("id", item["id"])
            buttons = (action(csrf, "approve-redeem", "Godkend", key)
                       + action(csrf, "reject-redeem", "Afvis", key, quiet=True))
            pending.append(f'<li class="coin-row"><div>{title}{information}</div>{coin_amount(item["paid"])}<div class="buttons">{buttons}</div></li>')
        elif item["status"] == "pending":
            key = hidden("id", item["id"])
            buttons = action(csrf, "deliver", "Markér udleveret", key) + action(csrf, "refund", "Annullér og refundér", key, quiet=True)
            pending.append(f'<li class="coin-row"><div>{title}{information}</div>{coin_amount(item["paid"])}<div class="buttons">{buttons}</div></li>')
        else:
            finished.append(f'<li class="coin-row"><div>{title}{information}</div>{coin_amount(item["paid"])}</li>')
    redemptions = '<ul class="no-row-dividers">' + "".join(pending) + '</ul>' if pending else '<p>Ingen belønninger afventer udlevering.</p>'
    if finished:
        redemptions += '<details><summary>Se afsluttede indløsninger</summary><ul class="no-row-dividers">' + "".join(finished) + '</ul></details>'
    active = []
    archived = []
    for item in db.execute("SELECT * FROM rewards ORDER BY id DESC"):
        title = f'<span class="with-art">{artwork(item["icon"])}{e(item["title"])}</span>'
        if item["active"]:
            selected = {row["child_id"] for row in db.execute(
                "SELECT child_id FROM reward_children WHERE reward_id=?", (item["id"],))}
            eligible = [child for child in children if not item["selected_only"] or child["id"] in selected]
            audience = ", ".join(child["name"] for child in eligible) or "Ingen børn"
            key = hidden("id", item["id"])
            recipients = []
            for child in eligible:
                avatar = artwork(child["avatar"]) or (
                    f'<span class="avatar-initial" aria-hidden="true">{e(child["name"][0].upper())}</span>'
                )
                label = f'<span class="with-art">{avatar}{e(child["name"])}</span>{coin_amount(child["coins"], "Saldo i coins")}'
                request = key + hidden("child", child["id"]) + hidden("request_id", secrets.token_hex(16))
                recipients.append(action(csrf, "parent-redeem", label, request, button_class="reward-recipient",
                                         disabled=child["coins"] < item["cost"]))
            redeem = "".join(recipients) or '<p>Ingen børn kan indløse belønningen.</p>'
            active.append(
                f'<details class="active-reward"><summary class="coin-row">'
                f'<div>{title}<small>{e(audience)}</small></div>{coin_amount(item["cost"])}</summary>'
                f'<div class="reward-actions">'
                f'<div class="reward-recipients" role="group" aria-label="Indløs {e(item["title"])} for">{redeem}</div>'
                '</div></details>'
            )
        else:
            archived.append(f'<li class="coin-row">{title}{coin_amount(item["cost"])}</li>')
    archive_card = card("Arkiverede belønninger", '<details><summary>Se arkivet</summary><ul>' +
                        "".join(archived) + '</ul></details>') if archived else ""
    return ('<div class="grid">' + card("Indløsninger", redemptions, green_heading=True)
            + card("Aktive belønninger", "".join(active) or '<p>Ingen aktive belønninger.</p>', green_heading=True)
            + archive_card + '</div>')


def available_rewards(db, child_id, reward_id=None):
    return db.execute("""SELECT r.* FROM rewards r
        WHERE r.active=1 AND (? IS NULL OR r.id=?)
          AND (r.selected_only=0 OR EXISTS (
              SELECT 1 FROM reward_children a WHERE a.reward_id=r.id AND a.child_id=?))
        ORDER BY r.cost,r.id""", (reward_id, reward_id, child_id))


def parent_users(db, csrf):
    accounts = field("name", "Navn", attrs='maxlength="40"') + field("password", "Adgangskode", "password", 'minlength="8" maxlength="256" autocomplete="new-password"')
    accounts += select("role", "Rolle", {"child": "Barn", "parent": "Voksen"}, "child")
    accounts += art_picker("avatar")
    account_card = card("Opret medlem", action(csrf, "user", "Opret medlem", body=accounts))
    return '<div class="grid">' + users_card(db, csrf) + account_card + '</div>'


def parent_editor(db, csrf, children, section):
    current = ' aria-current="page"'
    links = "".join(
        f'<a href="/?fane=brugere&amp;sektion={key}"{current if key == section else ""}>{label}</a>'
        for key, label in EDIT_SECTIONS.items()
    )
    navigation = f'<nav class="edit-nav" aria-label="Rediger">{links}</nav>'
    if section == "opgaver":
        return navigation + edit_tasks(db, csrf, children)
    if section == "beloenninger":
        return navigation + edit_rewards(db, csrf, children)
    return navigation + parent_users(db, csrf)


def parent_view(db, csrf, tab="overblik", section="medlemmer"):
    current = ' aria-current="page"'
    links = "".join(
        f'<a href="/?fane={key}"{current if key == tab else ""}>{label}</a>'
        for key, label in PARENT_TABS.items()
    )
    navigation = f'<nav class="parent-nav" aria-label="Forældrefaner">{links}</nav>'
    children = db.execute("SELECT id,name,coins,avatar FROM users WHERE parent=0 ORDER BY name").fetchall()
    if tab == "brugere":
        return navigation + parent_editor(db, csrf, children, section)
    if tab == "beloenninger":
        return navigation + parent_rewards(db, csrf, children)
    if tab == "opgaver":
        return navigation + parent_tasks(db)
    return navigation + parent_overview(db, csrf, children)


def child_view(db, user, csrf):
    rewards = []
    for reward in available_rewards(db, user["id"]):
        title = e(reward["title"])
        label = f'<span class="visually-hidden">Indløs {title}. </span>{coin_amount(reward["cost"], "Pris i coins")}'
        key = hidden("id", reward["id"]) + hidden("request_id", secrets.token_hex(16))
        pending = db.execute("""SELECT 1 FROM redemptions
            WHERE child_id=? AND reward_id=? AND status='requested'""",
            (user["id"], reward["id"])).fetchone()
        button = (
            '<span class="reward-pending">Afventer forælder</span>'
            if pending else action(csrf, "redeem", label, key, button_class="reward-price",
                                   disabled=user["coins"] < reward["cost"])
        )
        rewards.append(f'<li class="child-reward"><strong class="with-art">{artwork(reward["icon"])}{title}</strong>{button}</li>')
    return ('<div class="grid child-grid">' + card("Mine opgaver", task_rows(db, user, csrf), green_heading=True)
            + card("Belønninger", '<ul>' + "".join(rewards) + '</ul>' if rewards else '<p>Der er ingen belønninger endnu.</p>', green_heading=True)
            + '</div>')


class Handler(BaseHTTPRequestHandler):
    def reply(self, body=b"", status=200, kind="text/html; charset=utf-8", headers=()):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'self'; manifest-src 'self'; img-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
        for key, value in headers:
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def redirect(self, cookie=None, tab=None, section=None, celebration=None):
        location = f"/?fane={tab}" if tab else "/"
        if section:
            location += f"&sektion={section}"
        if celebration in ("complete", "requested", "approved"):
            location += ("&" if "?" in location else "?") + f"celebrate={celebration}"
        headers = [("Location", location)]
        if cookie is not None:
            headers.append(("Set-Cookie", cookie))
        self.reply(status=303, headers=headers)

    def cookie(self, key, value, age):
        return f"{key}={value}; Path=/; HttpOnly; SameSite=Strict; Max-Age={age}" + ("; Secure" if SECURE else "")

    def cookies(self):
        jar = SimpleCookie()
        try:
            jar.load(self.headers.get("Cookie", ""))
        except CookieError:
            pass
        return {key: item.value for key, item in jar.items()}

    def page(self, db, user=None, csrf="", message="", status=200, tab="overblik", section="medlemmer", celebration=None):
        headers = []
        if user is None:
            csrf = secrets.token_urlsafe(32)
            headers.append(("Set-Cookie", self.cookie("login_csrf", csrf, 3600)))
            fields = field("name", "Navn", attrs='maxlength="40" autocomplete="username"')
            fields += field("password", "Adgangskode", "password", 'maxlength="256" autocomplete="current-password"')
            content = card("Log ind", action(csrf, "login", "Log ind", body=fields))
            hero = '<h1>Jeres opgaver, samlet ét sted</h1><p>Se dagens opgaver, optjen coins og vælg en belønning.</p>'
            topbar = '<header><div class="shell bar"><strong>Familieoverblik</strong></div></header>'
        else:
            hero = ""
            if not user["parent"]:
                hero = f'<h1 class="with-art">{artwork(user["avatar"])}Hej, {e(user["name"])}</h1>'
                hero += f'<p class="balance">{coin_amount(user["coins"], "Saldo i coins")}</p>'
            topbar = ""
            content = parent_view(db, csrf, tab, section) if user["parent"] else child_view(db, user, csrf)
            if not user["parent"] or tab == "brugere":
                logout = action(csrf, "logout", "Log ud", quiet=True)
                footer_class = "logout-footer" if user["parent"] else "logout-footer child-logout"
                content += f'<footer class="{footer_class}">{logout}</footer>'
        hero_block = f'<div class="hero">{hero}</div>' if hero else ""
        error = f'<p role="alert" class="error">{e(message)}</p>' if message else ""
        refresh = ""
        if user is not None and not user["parent"]:
            now = datetime.now(TZ)
            next_hour = next(hour for hour in (5, 11, 16, 24) if hour > now.hour)
            boundary_day = now.date() + timedelta(days=next_hour == 24)
            boundary = datetime.combine(boundary_day, time(next_hour % 24), TZ)
            seconds = max(1, int(boundary.timestamp() - now.timestamp()) + 1)
            refresh = f'<meta http-equiv="refresh" content="{seconds};url=/">'
        celebration_block = ""
        if user is not None and celebration in ("complete", "requested", "approved"):
            heading = {"complete": "Godt klaret!", "requested": "Ønske sendt!", "approved": "Belønning godkendt!"}[celebration]
            celebration_block = (
                f'<div class="celebration celebration-{celebration}" role="status" aria-live="polite">'
                f'<div class="celebration-stars" aria-hidden="true">✦ ✨ ✦</div>'
                f'<img src="/pwa/celebration-{celebration}.webp" alt="" width="210" height="210">'
                f'<strong>{heading}</strong></div>'
            )
        html = f'''<!doctype html><html lang="da"><head><meta charset="utf-8">
        {refresh}<meta name="viewport" content="width=device-width,initial-scale=1">
        <meta name="theme-color" content="#18372f"><title>Familieopgaver</title>
        <link rel="manifest" href="/pwa/manifest.webmanifest">
        <link rel="apple-touch-icon" href="/pwa/icon-180.png">
        <link rel="icon" href="/pwa/icon-192.png" type="image/png">
        <link rel="stylesheet" href="/style.css?v={APP_VERSION}"></head><body>
        {topbar}
        <main class="shell {'login' if user is None else ''}">{hero_block}
        {error}{content}</main>{celebration_block}</body></html>'''
        self.reply(html.encode(), status, headers=headers)

    def user(self, db):
        token = self.cookies().get("session", "")
        digest = hashlib.sha256(token.encode()).hexdigest()
        user = db.execute("""SELECT u.* FROM users u JOIN sessions s ON s.user_id=u.id
            WHERE s.token=? AND s.expires>unixepoch()""", (digest,)).fetchone()
        return user, token, digest

    def api_v1(self, db, url):
        def send(data, status=200):
            return self.reply(json.dumps(data, ensure_ascii=False).encode(), status, "application/json; charset=utf-8")
        if not API_KEY or not hmac.compare_digest(self.headers.get("Authorization", "").encode(), f"Bearer {API_KEY}".encode()):
            return send({"error": "unauthorized"}, 401)
        route = url.path.removeprefix("/api/v1/").rstrip("/")
        q = parse_qs(url.query)
        now = datetime.now(TZ)
        def rows(sql, args=()):
            return [dict(r) for r in db.execute(sql, args)]
        def art(key):
            return f"/pwa/art/{key}.webp" if key and f"/pwa/art/{key}.webp" in PWA_ASSETS else None
        def members():
            return [r | {"avatar_url": art(r["avatar"])} for r in rows("SELECT id,name,parent,coins,avatar FROM users WHERE name IS NOT NULL ORDER BY id")]
        def tasks():
            return [r | {"icon_url": art(r["icon"]), "assignments": rows("SELECT child_id,active FROM assignments WHERE task_id=?", (r["id"],)), "rotation": rows("SELECT child_id,weekday FROM weekly_assignments WHERE task_id=?", (r["id"],))} for r in rows("SELECT * FROM tasks ORDER BY id")]
        def rewards():
            return [r | {"icon_url": art(r["icon"]), "eligible_child_ids": [m["id"] for m in members() if not m["parent"] and db.execute("SELECT 1 FROM rewards WHERE id=? AND (selected_only=0 OR EXISTS (SELECT 1 FROM reward_children WHERE reward_id=? AND child_id=?))", (r["id"],r["id"],m["id"])).fetchone()]} for r in rows("SELECT * FROM rewards ORDER BY id")]
        def schedule(start, days):
            result = []
            for m in members():
                if m["parent"]: continue
                entries = []
                for offset in range(days):
                    d = (start + timedelta(days=offset)).isoformat()
                    for t in tasks_for(db,m["id"],d):
                        _, begin, end = PERIODS[t["period"]]
                        entries.append(t | {"day":d,"icon_url":art(t["icon"]),"visible_now":d==now.date().isoformat() and (t["status"]!="open" or begin<=now.hour<end)})
                result.append(m | {"tasks":entries})
            return result
        def history(table):
            limit = int(q.get("limit", ["100"])[0]); offset = int(q.get("offset", ["0"])[0])
            if not 1<=limit<=500 or offset<0: raise ValueError()
            order = "day DESC, task_id, child_id" if table=="completions" else "id DESC"
            fields = "task_id,child_id,day,status,completed_on,earned,title" if table=="completions" else "id,reward_id,child_id,day,status,paid,title,icon"
            return {"items":rows(f"SELECT {fields} FROM {table} ORDER BY {order} LIMIT ? OFFSET ?",(limit,offset)),"total":db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0],"limit":limit,"offset":offset}
        try:
            db.execute("BEGIN")
            if route == "members": data = {"members":members()}
            elif route == "tasks": data = {"tasks":tasks()}
            elif route == "rewards": data = {"rewards":rewards()}
            elif route == "completions": data = history("completions")
            elif route == "redemptions": data = history("redemptions")
            elif route in ("today","week","schedule"):
                start = now.date() if route=="today" else now.date()-timedelta(days=now.weekday()) if route=="week" else date.fromisoformat(q.get("start",[now.date().isoformat()])[0])
                days = 1 if route=="today" else 7 if route=="week" else int(q.get("days",["7"])[0])
                if not 1<=days<=31: raise ValueError()
                data = {"start":start.isoformat(),"days":days,"children":schedule(start,days)}
            elif route == "overview":
                children = schedule(now.date(),1)
                for c in children:
                    ts=c["tasks"]
                    c["statistics"]={"total":len(ts),"done":sum(t["status"]=="done" for t in ts),"pending":sum(t["status"]=="pending" for t in ts),"open":sum(t["status"]=="open" for t in ts)}
                data={"date":now.date().isoformat(),"children":children,"members":members(),"rewards":rewards(),
                      "action_icons":{"complete":"/pwa/thumb-troll.png",
                                      "redeem":"/pwa/redeem-troll.png"},
                      "celebration_icons":{name:f"/pwa/celebration-{name}.webp"
                                           for name in ("complete","requested","approved")}}
            elif route == "": data={"api_version":1,"app_version":APP_VERSION,"timezone":str(TZ),"periods":PERIODS,"repeats":REPEATS,"art":ART,"endpoints":["overview","members","tasks","rewards","today","week","schedule","completions","redemptions"]}
            else: return send({"error":"not_found"},404)
            return send(data)
        except (ValueError, OverflowError):
            return send({"error":"invalid_parameters"},400)

    def api_v1_action(self, db, url):
        """Mutations for Home Assistant: distinct child/parent keys, no configuration CRUD."""
        def send(data, status=200):
            return self.reply(json.dumps(data, ensure_ascii=False).encode(), status,
                              "application/json; charset=utf-8")

        supplied = self.headers.get("Authorization", "")
        child_key = bool(API_CHILD_ACTION_KEY) and hmac.compare_digest(
            supplied.encode(), f"Bearer {API_CHILD_ACTION_KEY}".encode())
        parent_key = bool(API_PARENT_ACTION_KEY) and hmac.compare_digest(
            supplied.encode(), f"Bearer {API_PARENT_ACTION_KEY}".encode())
        if not (child_key or parent_key):
            return send({"error": "unauthorized"}, 401)
        if API_CHILD_ACTION_KEY and API_PARENT_ACTION_KEY and hmac.compare_digest(
                API_CHILD_ACTION_KEY, API_PARENT_ACTION_KEY):
            return send({"error": "server_configuration_error"}, 503)

        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 1 <= size <= 4096:
                raise ValueError("invalid_body")
            if self.headers.get("Content-Type", "").split(";")[0].strip().lower() != "application/json":
                return send({"error": "expected_json"}, 415)
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError("invalid_body")
            action = url.path.removeprefix("/api/v1/actions/").strip("/")
            if action not in {"complete", "redeem", "approve", "reject",
                              "parent-complete", "adjust-coins", "deliver", "refund"}:
                return send({"error": "not_found"}, 404)

            def get_id(field):
                value = data.get(field)
                if type(value) is not int or not 1 <= value <= 999999999999:
                    raise ValueError("invalid_" + field)
                return value

            child_id = get_id("child_id") if action in {
                "complete", "redeem", "approve", "reject", "parent-complete", "adjust-coins"
            } else None
            # A trusted HA kiosk can complete chores in one tap using its
            # dedicated child-action bearer token. Only redemption still
            # requires the child's own password.
            if action in {"complete", "redeem"}:
                # The dedicated kiosk token permits one-tap child requests.
                # Reward requests are not purchases; a parent must approve.
                if not db.execute("SELECT 1 FROM users WHERE id=? AND parent=0", (child_id,)).fetchone():
                    return send({"error": "invalid_child"}, 400)
            elif not parent_key:
                return send({"error": "parent_permission_required"}, 403)

            # Transactions reuse the app's validated business logic.
            with db:
                db.execute("BEGIN IMMEDIATE")
                if action == "complete":
                    submit_completion(db, get_id("task_id"), child_id, today())
                elif action == "parent-complete":
                    submit_completion(db, get_id("task_id"), child_id, today(), by_parent=True)
                elif action == "redeem":
                    reward_id = get_id("reward_id")
                    request_id = data.get("request_id")
                    if not isinstance(request_id, str) or not re.fullmatch(r"[0-9a-f]{32}", request_id):
                        raise ValueError("invalid_request_id")
                    existing = db.execute(
                        "SELECT reward_id,child_id FROM redemptions WHERE request_id=?",
                        (request_id,)
                    ).fetchone()
                    if existing and (existing["reward_id"] != reward_id or existing["child_id"] != child_id):
                        raise ValueError("request_id_conflict")
                    request_reward(db, reward_id, child_id, request_id)
                elif action in {"approve", "reject"}:
                    day = data.get("day")
                    if not isinstance(day, str) or (day and date.fromisoformat(day).isoformat() != day):
                        raise ValueError("invalid_day")
                    review_completion(db, get_id("task_id"), child_id, day, action)
                elif action == "adjust-coins":
                    delta = data.get("delta")
                    if type(delta) is not int or delta == 0 or not -10000 <= delta <= 10000:
                        raise ValueError("invalid_delta")
                    result = db.execute(
                        "UPDATE users SET coins=coins+? WHERE id=? AND parent=0 AND coins+?>=0",
                        (delta, child_id, delta)
                    )
                    if not result.rowcount:
                        raise ValueError("invalid_balance_or_child")
                elif action in {"deliver", "refund"}:
                    changed = db.execute(
                        "UPDATE redemptions SET status=? WHERE id=? AND status='pending' "
                        "RETURNING child_id,paid",
                        ("done" if action == "deliver" else "refunded", get_id("redemption_id"))
                    ).fetchone()
                    if changed and action == "refund":
                        db.execute("UPDATE users SET coins=coins+? WHERE id=?",
                                   (changed["paid"], changed["child_id"]))
            return send({"ok": True, "action": action})
        except (ValueError, TypeError) as err:
            return send({"error": "invalid_request", "detail": str(err)}, 400)
        except sqlite3.IntegrityError:
            return send({"error": "conflict"}, 409)

    def do_GET(self):
        url = urlsplit(self.path)
        route = url.path
        if route == "/style.css":
            return self.reply(STYLE, kind="text/css; charset=utf-8")
        if route in PWA_ASSETS:
            filename, kind = PWA_ASSETS[route]
            return self.reply((PWA_DIR / filename).read_bytes(), kind=kind)
        if route == "/health":
            return self.reply(b"ok", kind="text/plain")
        with closing(connect()) as db:
            if route == "/api/v1" or route.startswith("/api/v1/"):
                return self.api_v1(db, url._replace(path="/api/v1/") if route == "/api/v1" else url)
            if route == "/api/today":
                if not API_KEY or not hmac.compare_digest(self.headers.get("Authorization", "").encode(), f"Bearer {API_KEY}".encode()):
                    return self.reply(b'{"error":"unauthorized"}', 401, "application/json")
                now = datetime.now(TZ)
                day = now.date().isoformat()
                children = []
                for child in db.execute("SELECT id,name,coins FROM users WHERE parent=0 ORDER BY name"):
                    tasks = [{key: task[key] for key in ("id", "title", "coins", "status")}
                             for task in tasks_for(db, child["id"], day, hour=now.hour)]
                    children.append(dict(child) | {"tasks": tasks})
                payload = json.dumps({"date": day, "children": children}, ensure_ascii=False).encode()
                return self.reply(payload, kind="application/json; charset=utf-8")
            if route == "/":
                user, token, _ = self.user(db)
                query = parse_qs(url.query)
                tab = query.get("fane", ["overblik"])[0]
                section = query.get("sektion", ["medlemmer"])[0]
                return self.page(db, user, token, tab=tab if tab in PARENT_TABS else "overblik",
                                 section=section if section in EDIT_SECTIONS else "medlemmer",
                                 celebration=query.get("celebrate", [""])[0])
            self.reply(b"Siden findes ikke", status=404, kind="text/plain")

    def do_POST(self):
        url = urlsplit(self.path)
        if url.path.startswith("/api/v1/actions/"):
            with closing(connect()) as db:
                return self.api_v1_action(db, url)
        route = url.path.strip("/")
        section = EDIT_ACTION_SECTIONS.get(route)
        tab = "brugere" if section else ACTION_TABS.get(route, "overblik")
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 16384:
                raise ValueError()
            form = parse_qs(self.rfile.read(size).decode(), keep_blank_values=True, max_num_fields=500)
        except ValueError:
            return self.reply(status=400)

        def get(key):
            return form.get(key, [""])[0]

        with closing(connect()) as db:
            user, token, digest = self.user(db)
            if route == "login":
                expected = self.cookies().get("login_csrf", "")
            else:
                expected = token if user else ""
            if not expected or not hmac.compare_digest(expected.encode(), get("csrf").encode()):
                return self.reply(status=403)
            try:
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    if route == "login":
                        account = db.execute("SELECT * FROM users WHERE name=?", (get("name").strip(),)).fetchone()
                        salt = account["salt"] if account else bytes(16)
                        password = get("password")
                        valid_hash = password_hash(password, salt) if len(password) <= 256 else ""
                        if not account or not hmac.compare_digest(account["password"], valid_hash):
                            raise ValueError("Navnet eller adgangskoden er forkert.")
                        token = secrets.token_urlsafe(32)
                        db.execute("DELETE FROM sessions WHERE expires<=unixepoch()")
                        db.execute("INSERT INTO sessions VALUES(?,?,unixepoch()+?)",
                                   (hashlib.sha256(token.encode()).hexdigest(), account["id"], 604800))
                    elif route == "logout":
                        db.execute("DELETE FROM sessions WHERE token=?", (digest,))
                    else:
                        user, _, _ = self.user(db)
                        if user is None:
                            return self.reply(status=403)
                        mutate(db, route, user, get, form)
            except ValueError as error:
                return self.page(db, user if route != "login" else None, token, str(error) or "Kontrollér de indtastede oplysninger.", 400, tab, section)
            except sqlite3.IntegrityError:
                return self.page(db, user, token, "Handlingen kunne ikke gemmes. Kontrollér at navnet er ledigt og valgene stadig er gyldige.", 400, tab, section)
            if route == "login":
                return self.redirect(self.cookie("session", token, 604800))
            if route == "logout":
                return self.redirect(self.cookie("session", "", 0))
            if route == "delete-user" and int(get("id")) == user["id"]:
                return self.redirect(self.cookie("session", "", 0))
            celebration = {
                "complete": "complete",
                "redeem": "requested",
                "approve-redeem": "approved",
                "parent-redeem": "approved",
            }.get(route)
            self.redirect(tab=tab if user["parent"] else None,
                          section=section if user["parent"] else None,
                          celebration=celebration)


def number(raw, low, high):
    if not re.fullmatch(r"[0-9]{1,12}", raw) or not low <= int(raw) <= high:
        raise ValueError("Tallet ligger uden for det tilladte interval.")
    return int(raw)


def mutate(db, route, user, get, form):
    parent = bool(user["parent"])
    allowed = {"user", "task", "reward", "edit-reward", "approve", "reject", "parent-complete", "archive-task", "archive-reward",
               "deliver", "refund", "approve-redeem", "reject-redeem", "parent-redeem", "edit-task", "edit-user", "reset-password", "adjust-coins",
               "delete-user"} if parent else {"complete", "redeem"}
    if route not in allowed:
        raise ValueError("Du har ikke adgang til denne handling.")
    if route == "user":
        if len(get("password")) > 256:
            raise ValueError("Adgangskoden må højst være 256 tegn.")
        add_user(db, get("name").strip(), get("password"), get("role") == "parent", art_choice("avatar", get("avatar")))
        return
    if route in {"task", "edit-task", "reward", "edit-reward"}:
        title = get("title").strip()
        if not 1 <= len(title) <= 120:
            raise ValueError("Skriv et navn på højst 120 tegn.")
        if route in {"reward", "edit-reward"}:
            save_reward(db, route, get, form, title)
        else:
            save_task(db, route, get, form, title)
        return

    item = number(get("id"), 1, 999999999999)
    if route in {"edit-user", "reset-password", "adjust-coins"}:
        update_user(db, route, item, get)
    elif route == "delete-user":
        delete_user(db, item)
    elif route in {"archive-task", "archive-reward"}:
        table = "tasks" if route == "archive-task" else "rewards"
        db.execute(f"UPDATE {table} SET active=0 WHERE id=?", (item,))
    elif route == "complete":
        submit_completion(db, item, user["id"], get("day"))
    elif route == "parent-complete":
        child = number(get("child"), 1, 999999999999)
        if not db.execute("SELECT 1 FROM users WHERE id=? AND parent=0", (child,)).fetchone():
            raise ValueError("Vælg en børnebruger.")
        submit_completion(db, item, child, get("day"), by_parent=True)
    elif route in {"approve", "reject"}:
        review_completion(db, item, number(get("child"), 1, 999999999999), get("day"), route)
    elif route in {"redeem", "parent-redeem"}:
        child_id = number(get("child"), 1, 999999999999) if parent else user["id"]
        if parent:
            redeem_reward(db, item, child_id, get("request_id"))
        else:
            # Child requests need the same parent approval as HA kiosk requests.
            request_reward(db, item, child_id, get("request_id"))
    elif route in {"approve-redeem", "reject-redeem"}:
        review_reward_request(db, item, approve=route == "approve-redeem")
    else:
        status = "done" if route == "deliver" else "refunded"
        changed = db.execute("UPDATE redemptions SET status=? WHERE id=? AND status='pending' RETURNING child_id,paid",
                             (status, item)).fetchone()
        if changed and route == "refund":
            db.execute("UPDATE users SET coins=coins+? WHERE id=?", (changed["paid"], changed["child_id"]))



def request_reward(db, item, child_id, request_id):
    """Create an approval request from HA; do not deduct coins yet."""
    if not re.fullmatch(r"[0-9a-f]{32}", request_id):
        raise ValueError("Ugyldigt anmodningsnummer.")
    existing = db.execute("SELECT reward_id,child_id FROM redemptions WHERE request_id=?",
                          (request_id,)).fetchone()
    if existing:
        if existing["reward_id"] != item or existing["child_id"] != child_id:
            raise ValueError("Anmodningen stemmer ikke overens.")
        return
    reward = available_rewards(db, child_id, item).fetchone()
    if not reward:
        raise ValueError("Belønningen er ikke længere tilgængelig.")
    coins = db.execute("SELECT coins FROM users WHERE id=? AND parent=0",
                       (child_id,)).fetchone()
    if not coins or coins["coins"] < reward["cost"]:
        raise ValueError("Barnet har ikke coins nok.")
    # Prevent several simultaneous approvals for the same reward. Other
    # rewards remain selectable, subject to balance check at approval time.
    if db.execute("""SELECT 1 FROM redemptions
        WHERE reward_id=? AND child_id=? AND status='requested'""", (item, child_id)).fetchone():
        return
    db.execute("""INSERT INTO redemptions(reward_id,child_id,day,request_id,paid,title,icon,status)
        VALUES(?,?,?,?,?,?,?,'requested')""",
        (item, child_id, today(), request_id, reward["cost"], reward["title"], reward["icon"]))


def review_reward_request(db, item, approve):
    """Approve (deduct coins) or reject a kiosk redemption request."""
    request = db.execute(
        "SELECT child_id, paid FROM redemptions WHERE id=? AND status='requested'",
        (item,)
    ).fetchone()
    if not request:
        return
    if approve:
        changed = db.execute("""UPDATE users SET coins=coins-?
            WHERE id=? AND parent=0 AND coins>=?""",
            (request["paid"], request["child_id"], request["paid"]))
        if not changed.rowcount:
            raise ValueError("Barnet har ikke længere coins nok.")
        status = "pending"
    else:
        status = "rejected"
    db.execute("UPDATE redemptions SET status=? WHERE id=? AND status='requested'",
               (status, item))


def redeem_reward(db, item, child_id, request_id):
    if not db.execute("SELECT 1 FROM users WHERE id=? AND parent=0", (child_id,)).fetchone():
        raise ValueError("Vælg et barn til indløsningen.")
    if not re.fullmatch(r"[0-9a-f]{32}", request_id):
        raise ValueError("Åbn belønningen igen.")
    if db.execute("SELECT 1 FROM redemptions WHERE request_id=?", (request_id,)).fetchone():
        return
    reward = available_rewards(db, child_id, item).fetchone()
    if not reward:
        raise ValueError("Belønningen er ikke længere tilgængelig.")
    cost = reward["cost"]
    changed = db.execute("UPDATE users SET coins=coins-? WHERE id=? AND parent=0 AND coins>=?", (cost, child_id, cost))
    if not changed.rowcount:
        raise ValueError("Barnet har ikke coins nok.")
    db.execute("""INSERT INTO redemptions(reward_id,child_id,day,request_id,paid,title,icon)
        VALUES(?,?,?,?,?,?,?)""", (item, child_id, today(), request_id, cost, reward["title"], reward["icon"]))


def save_reward(db, route, get, form, title):
    audience = get("audience") or "all"
    if audience not in {"all", "selected"}:
        raise ValueError("Vælg, hvem belønningen gælder for.")
    ids = set()
    if audience == "selected":
        ids = {number(value, 1, 999999999999) for value in form.get("reward_child", [])}
        valid = {row["id"] for row in db.execute("SELECT id FROM users WHERE parent=0")}
        if not ids or not ids <= valid:
            raise ValueError("Vælg mindst ét barn til belønningen.")
    values = (title, number(get("cost"), 1, 10000), art_choice("reward", get("icon")), audience == "selected")
    if route == "reward":
        reward_id = db.execute("INSERT INTO rewards(title,cost,icon,selected_only) VALUES(?,?,?,?)", values).lastrowid
    else:
        reward_id = number(get("id"), 1, 999999999999)
        changed = db.execute("UPDATE rewards SET title=?,cost=?,icon=?,selected_only=? WHERE id=? AND active=1",
                             (*values, reward_id))
        if not changed.rowcount:
            raise ValueError("Belønningen er ikke længere aktiv.")
        db.execute("DELETE FROM reward_children WHERE reward_id=?", (reward_id,))
    db.executemany("INSERT INTO reward_children(reward_id,child_id) VALUES(?,?)",
                   [(reward_id, child) for child in ids])


def save_task(db, route, get, form, title):
    repeat = get("repeat")
    period = get("period")
    if repeat not in REPEATS or period not in PERIODS:
        raise ValueError("Vælg gentagelse og tidspunkt.")
    week = {}
    if repeat == "weekly":
        for weekday in range(len(WEEKDAYS)):
            value = get(f"weekday_{weekday}")
            if value:
                week[weekday] = number(value, 1, 999999999999)
        children = set(week.values())
    else:
        children = {number(value, 1, 999999999999) for value in form.get("child", [])}
    valid = {row["id"] for row in db.execute("SELECT id FROM users WHERE parent=0")}
    if not children or not children <= valid:
        raise ValueError("Vælg mindst ét barn til opgaven.")
    task_id = None
    if route == "edit-task":
        task_id = number(get("id"), 1, 999999999999)
        original = db.execute("SELECT * FROM tasks WHERE id=? AND active=1", (task_id,)).fetchone()
        if not original:
            raise ValueError("Opgaven er ikke længere aktiv.")
    day = get("scheduled_day")
    if day:
        try:
            if date.fromisoformat(day).isoformat() != day:
                raise ValueError
        except ValueError:
            raise ValueError("Vælg en gyldig dato.") from None
    elif task_id is None or repeat in {"weekly", "monthly"}:
        raise ValueError("Vælg en dato.")
    if day and repeat == "once" and day < today() and (task_id is None or day != original["scheduled_day"]):
        raise ValueError("Vælg i dag eller en fremtidig dato til engangsopgaven.")
    comment = original["comment"] if task_id is not None and "comment" not in form else get("comment").strip()
    if len(comment) > TASK_COMMENT_LIMIT:
        raise ValueError(f"Kommentaren må højst være {TASK_COMMENT_LIMIT} tegn.")
    values = (title, number(get("coins"), 0, 1000), bool(get("approval")),
              repeat != "once", day or None, repeat, period, art_choice("task", get("icon")), comment)
    if task_id is None:
        task_id = db.execute("""INSERT INTO tasks(title,coins,approval,daily,scheduled_day,repeat,period,icon,comment,created)
            VALUES(?,?,?,?,?,?,?,?,?,?)""", (*values, today())).lastrowid
    else:
        db.execute("""UPDATE completions SET title=COALESCE(title,?), earned=COALESCE(earned,?)
            WHERE task_id=?""", (original["title"], original["coins"], task_id))
        db.execute("""UPDATE tasks SET title=?,coins=?,approval=?,daily=?,scheduled_day=?,repeat=?,period=?,icon=?,comment=?
            WHERE id=?""", (*values, task_id))
        db.execute("DELETE FROM weekly_assignments WHERE task_id=?", (task_id,))
        db.execute("UPDATE assignments SET active=0 WHERE task_id=?", (task_id,))
    db.executemany("""INSERT INTO assignments(task_id,child_id,active) VALUES(?,?,1)
        ON CONFLICT(task_id,child_id) DO UPDATE SET active=1""", [(task_id, child) for child in children])
    db.executemany("INSERT INTO weekly_assignments(task_id,child_id,weekday) VALUES(?,?,?)",
                   [(task_id, child, weekday) for weekday, child in week.items()])


def update_user(db, route, user_id, get):
    account = db.execute("SELECT id,parent,coins FROM users WHERE id=? AND name IS NOT NULL", (user_id,)).fetchone()
    if not account:
        raise ValueError("Brugeren findes ikke længere.")
    if route == "edit-user":
        name = get("name").strip()
        role = get("role")
        if not 1 <= len(name) <= 40 or role not in {"child", "parent"}:
            raise ValueError("Vælg en rolle og skriv et navn på højst 40 tegn.")
        parent = role == "parent"
        if account["parent"] and not parent and db.execute(
                "SELECT COUNT(*) FROM users WHERE parent=1").fetchone()[0] <= 1:
            raise ValueError("Der skal være mindst én voksenbruger.")
        db.execute("UPDATE users SET name=?,parent=?,avatar=? WHERE id=?", (name, parent, art_choice("avatar", get("avatar")), user_id))
        if parent != bool(account["parent"]):
            db.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
    elif route == "reset-password":
        password = get("password")
        minimum = 12 if account["parent"] else 8
        if not minimum <= len(password) <= 256:
            raise ValueError(f"Brug en adgangskode på {minimum}–256 tegn.")
        salt = secrets.token_bytes(16)
        db.execute("UPDATE users SET salt=?,password=? WHERE id=?", (salt, password_hash(password, salt), user_id))
        db.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
    else:
        delta = get("delta")
        if account["parent"] or not re.fullmatch(r"-?[0-9]{1,12}", delta):
            raise ValueError("Vælg et barn og indtast en ændring i hele coins.")
        if account["coins"] + int(delta) < 0:
            raise ValueError("Saldoen må ikke komme under 0 coins.")
        db.execute("UPDATE users SET coins=coins+? WHERE id=?", (int(delta), user_id))


def delete_user(db, user_id):
    account = db.execute("SELECT parent FROM users WHERE id=? AND name IS NOT NULL", (user_id,)).fetchone()
    if account is None:
        return
    if account["parent"] and db.execute("SELECT COUNT(*) FROM users WHERE parent=1").fetchone()[0] <= 1:
        raise ValueError("Der skal være mindst én voksenbruger.")
    db.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
    db.execute("DELETE FROM weekly_assignments WHERE child_id=?", (user_id,))
    db.execute("DELETE FROM reward_children WHERE child_id=?", (user_id,))
    db.execute("DELETE FROM completions WHERE child_id=? AND status='pending'", (user_id,))
    db.execute("DELETE FROM redemptions WHERE child_id=? AND status='pending'", (user_id,))
    db.execute("UPDATE assignments SET active=0 WHERE child_id=?", (user_id,))
    # Retain the ID behind completed history while removing the account and its credentials.
    db.execute("UPDATE users SET name=NULL,salt=NULL,password=NULL,parent=NULL,coins=0,avatar='' WHERE id=?", (user_id,))


def submit_completion(db, task_id, child, requested_day, *, by_parent=False):
    now = datetime.now(TZ)
    current_day = now.date().isoformat()
    if requested_day != current_day:
        raise ValueError("Datoen er skiftet. Find opgaven under dagens opgaver.")
    tasks = tasks_for(db, child, current_day, hour=None if by_parent else now.hour)
    task = next((task for task in tasks if task["id"] == task_id), None)
    if not task:
        raise ValueError("Opgaven er ikke længere tilgængelig.")
    if task["status"] != "open":
        return
    day = "" if task["repeat"] == "once" and not task["scheduled_day"] else current_day
    status = "pending" if task["approval"] and not by_parent else "done"
    changed = db.execute("""INSERT INTO completions(task_id,child_id,day,status,completed_on,earned,title)
        VALUES(?,?,?,?,?,?,?) ON CONFLICT DO NOTHING""",
        (task_id, child, day, status, current_day, task["coins"], task["title"]))
    if changed.rowcount and status == "done":
        db.execute("UPDATE users SET coins=coins+? WHERE id=?", (task["coins"], child))


def review_completion(db, task_id, child, day, route):
    if route == "reject":
        db.execute("DELETE FROM completions WHERE task_id=? AND child_id=? AND day=? AND status='pending'",
                   (task_id, child, day))
        return
    changed = db.execute("""UPDATE completions SET status='done'
        WHERE task_id=? AND child_id=? AND day=? AND status='pending'
        RETURNING COALESCE(earned,(SELECT coins FROM tasks WHERE id=?)) AS amount""",
        (task_id, child, day, task_id)).fetchone()
    if changed:
        db.execute("UPDATE users SET coins=coins+? WHERE id=?", (changed["amount"], child))


if __name__ == "__main__":
    os.umask(0o077)
    initialize()
    ThreadingHTTPServer(("0.0.0.0", int(os.getenv("PORT", "8080"))), Handler).serve_forever()
