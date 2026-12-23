"""Что бот хранит: люди, напоминания и очередь отправки."""
from __future__ import annotations

import json
from dataclasses import asdict
from datetime import datetime
from sqlite3 import Row

from bot.clock import zone
from bot.kit import App, Database
from bot.when import Plan, Repeat

STEPS = [
    """
    CREATE TABLE users(
        id INTEGER PRIMARY KEY, zone TEXT, morning TEXT NOT NULL DEFAULT '09:00', blocked INTEGER NOT NULL DEFAULT 0, since REAL NOT NULL
    );
    -- local: время на часах человека; пусто, если напоминание не привязано к часам («через 20 минут»)
    -- source: сообщение, из которого сделано напоминание; keep: сообщение, которое нужно вернуть; card: ответ бота
    CREATE TABLE reminders(
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id), text TEXT NOT NULL,
        state TEXT NOT NULL CHECK(state IN ('draft', 'on', 'off')), at REAL, local TEXT, rule TEXT,
        source INTEGER, keep INTEGER, card INTEGER, made REAL NOT NULL
    );
    CREATE INDEX reminders_due ON reminders(at) WHERE state = 'on';
    CREATE INDEX reminders_of ON reminders(user_id, state);
    -- очередь: напоминание сначала попадает сюда и только потом уходит, поэтому сбой посередине его не теряет
    CREATE TABLE shots(
        id INTEGER PRIMARY KEY AUTOINCREMENT, reminder_id INTEGER NOT NULL, user_id INTEGER NOT NULL, text TEXT NOT NULL, at REAL NOT NULL,
        keep INTEGER, state TEXT NOT NULL DEFAULT 'due' CHECK(state IN ('due', 'sent', 'snoozed', 'done', 'lost')),
        try_at REAL NOT NULL, tries INTEGER NOT NULL DEFAULT 0, next_id INTEGER
    );
    CREATE INDEX shots_due ON shots(try_at) WHERE state = 'due';
    """
]


class User:
    def __init__(self, row: Row) -> None:
        self.id, self.zone_name, self.morning = row["id"], row["zone"], datetime.strptime(row["morning"], "%H:%M").time()

    @property
    def zone(self):
        return zone(self.zone_name)

    def now(self, app: App) -> datetime:
        return app.now().astimezone(self.zone)

    def at(self, moment: float) -> datetime:
        return datetime.fromtimestamp(moment, self.zone)


async def user(app: App, number: int) -> User:
    """Человек из базы. Новый получает часовой пояс из настроек бота."""
    row = await app.db.one("SELECT * FROM users WHERE id = ?", number)
    if not row:
        await app.db.run("INSERT OR IGNORE INTO users(id, zone, since) VALUES(?, ?, ?)", number, app.env.get("TIMEZONE") or None, app.now().timestamp())
        row = await app.db.one("SELECT * FROM users WHERE id = ?", number)
    return User(row)


def pack(rule: Repeat | None) -> str | None:
    return json.dumps(asdict(rule), ensure_ascii=False) if rule else None


def unpack(rule: str | None) -> Repeat | None:
    if not rule:
        return None
    values = json.loads(rule)
    return Repeat(**{**values, "days": tuple(values["days"]), "window": tuple(values["window"]) if values["window"] else None})


def timing(plan: Plan) -> tuple:
    """Поля at, local и rule для записи в базу."""
    if not plan.at:
        return None, None, None
    return plan.at.timestamp(), plan.at.replace(tzinfo=None).isoformat() if plan.fixed else None, pack(plan.repeat)


async def add(db: Database, owner: int, plan: Plan, now: datetime, source: int | None = None, keep: int | None = None, state: str = "on") -> int:
    return await db.add(
        "INSERT INTO reminders(user_id, text, state, at, local, rule, source, keep, made) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
        owner, plan.text, state, *timing(plan), source, keep, now.timestamp(),
    )


async def get(db: Database, owner: int, number: int | str) -> Row | None:
    """Напоминание, только если оно принадлежит этому человеку."""
    return await db.one("SELECT * FROM reminders WHERE id = ? AND user_id = ?", int(number), owner)


async def active(db: Database, owner: int) -> list[Row]:
    return await db.all("SELECT * FROM reminders WHERE user_id = ? AND state = 'on' ORDER BY rule IS NOT NULL, at", owner)


async def move_zone(app: App, owner: int, name: str) -> None:
    """Новый часовой пояс. «В 9 утра» остаётся в 9 утра, «через час» не сдвигается."""
    async with app.db.together():
        await app.db.run("UPDATE users SET zone = ? WHERE id = ?", name, owner)
        for r in await app.db.all("SELECT id, local FROM reminders WHERE user_id = ? AND state != 'off' AND local IS NOT NULL", owner):
            at = datetime.fromisoformat(r["local"]).replace(tzinfo=zone(name))
            await app.db.run("UPDATE reminders SET at = ? WHERE id = ?", at.timestamp(), r["id"])
