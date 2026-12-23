"""Бот-напоминалка: «завтра в 9 позвонить маме»."""
from __future__ import annotations

import asyncio
import logging
import re
from datetime import date, datetime, time, timedelta
from itertools import groupby
from sqlite3 import Row

from aiogram import F
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, ChatMemberUpdated, InlineKeyboardMarkup, Message

from bot import store
from bot.clock import ON_WEEKDAY, say_day, say_moment, zone_by_clock, zone_rows, zone_title
from bot.kit import About, Alert, App, Blocked, Tap, answer_to, keys, quote, reach, show
from bot.store import STEPS, User
from bot.when import Plan, describe, following, understand
from bot.words import count, esc, short, upper_first

__all__ = ["ABOUT", "STEPS", "build"]
log = logging.getLogger("bot")

ABOUT = About(
    description="Напоминаю о делах вовремя.\n\nПишите обычными словами: «завтра в 9 позвонить маме», «по будням в 7:30 зарядка». "
    "Понимаю даты, дни недели, «через полтора часа» и повторы.",
    short="Напоминания обычными словами: «завтра в 9 позвонить маме»",
    commands={"list": "Все напоминания", "settings": "Часовой пояс и утро", "help": "Что я понимаю"},
)
LIMIT = 200  # напоминаний у одного человека
PAGE = 10
EXAMPLES = "<blockquote>завтра в 9 позвонить маме\nчерез 20 минут вынуть пирог\nпо будням в 7:30 зарядка\n5 мая поздравить Олю</blockquote>"
HELP = f"""Напишите, о чём и когда напомнить:
{EXAMPLES}
<b>Время:</b> в 18:30, в половине девятого, в 9 вечера, через полтора часа, утром, в полдень
<b>День:</b> завтра, в пятницу, 25 декабря, 31.12, в конце месяца
<b>Повторы:</b> каждый день, по вт и чт, каждые 2 часа с 9 до 21, 15 числа каждого месяца, каждый год

Несколько дел можно прислать одним сообщением, каждое с новой строки.

Ошиблись? Исправьте своё сообщение, и напоминание изменится.

Перешлите сообщение, фото или голосовое: верну его вам в нужный момент."""
KINDS = {
    "photo": "Фото", "voice": "Голосовое сообщение", "video": "Видео", "document": "Файл", "audio": "Аудио", "video_note": "Видеосообщение",
    "sticker": "Стикер", "location": "Место на карте", "venue": "Место на карте", "contact": "Контакт", "animation": "Гифка", "poll": "Опрос",
}


class Ask(StatesGroup):
    when = State()  # ждём время для напоминания data["id"]
    what = State()  # время есть, ждём текст
    clock = State()  # ждём, который у человека час


# ---------- как всё выглядит ----------
def card(row: Row, user: User, app: App, note: str = "") -> str:
    now, at = user.now(app), user.at(row["at"])
    rule = store.unpack(row["rule"])
    if rule:
        lines = [f"🔁 <b>{esc(row['text'])}</b>", upper_first(describe(rule, at)), f"Ближайшее: {say_moment(at, now)}"]
    else:
        lines = [f"🔔 <b>{esc(row['text'])}</b>", upper_first(say_moment(at, now))]
    return "\n".join(lines + ([f"<i>{note}</i>"] if note else []))


def card_keys(row: Row, user: User, app: App, other: datetime | None = None, page: int | None = None) -> InlineKeyboardMarkup:
    number, back = row["id"], "" if page is None else f":{page}"
    return keys(
        [(f"Лучше {say_moment(other, user.now(app)).replace(', в ', ' в ')}", f"at:{number}:{int(other.timestamp())}", "primary")] if other else None,
        [("Изменить время", f"change:{number}"), ("Удалить", f"del:{number}{back}")],
        None if page is None else [("‹ К списку", f"list:{page}")],
    )


def when_keys(number: int, user: User, app: App, day: date | None = None, hint: datetime | None = None) -> InlineKeyboardMarkup:
    """Готовые варианты времени. Если день уже известен, остаётся выбрать час."""
    now = user.now(app)
    moment = lambda d, t: datetime.combine(d, t, tzinfo=now.tzinfo)  # noqa: E731
    tap = lambda title, at: (title, f"at:{number}:{int(at.timestamp())}")  # noqa: E731
    if day:
        hours = [h for h in (9, 11, 13, 15, 17, 18, 19, 20, 21, 22, 23) if moment(day, time(h)) > now + timedelta(minutes=5)][:8]
        buttons = [tap(f"{h}:00", moment(day, time(h))) for h in hours]
        return keys(*(buttons[i : i + 4] for i in range(0, len(buttons), 4)), [("Отмена", f"drop:{number}")])
    today, evening = now.date(), moment(now.date(), time(19))
    saturday = today + timedelta(days=(5 - today.weekday()) % 7 or 7)
    return keys(
        [tap(upper_first(say_moment(hint, now)), hint) + ("primary",)] if hint else None,
        [tap("Через 10 минут", now + timedelta(minutes=10)), tap("Через час", now + timedelta(hours=1))],
        [
            tap("Вечером в 19:00", evening) if evening > now + timedelta(minutes=30) else tap("Через 3 часа", now + timedelta(hours=3)),
            tap(f"Завтра в {user.morning:%H:%M}", moment(today + timedelta(days=1), user.morning)),
        ],
        [tap("В субботу", moment(saturday, user.morning)), tap("Через неделю", moment(today + timedelta(days=7), user.morning))],
        [("Отмена", f"drop:{number}")],
    )


def ring_keys(shot: int) -> InlineKeyboardMarkup:
    return keys([("✅ Готово", f"done:{shot}", "success")], [("+10 мин", f"later:{shot}:10"), ("+1 час", f"later:{shot}:60"), ("Завтра", f"later:{shot}:day")])


async def board(app: App, user: User, page: int = 0) -> tuple[str, InlineKeyboardMarkup]:
    """Список напоминаний по дням."""
    rows = await store.active(app.db, user.id)
    if not rows:
        return f"Напоминаний нет. Напишите, о чём и когда напомнить:\n{EXAMPLES}", keys()
    pages = (len(rows) - 1) // PAGE + 1
    page = min(max(page, 0), pages - 1)
    now, shown = user.now(app), list(enumerate(rows, 1))[page * PAGE : (page + 1) * PAGE]

    def section(item: tuple[int, Row]) -> str:
        return "Повторяются" if item[1]["rule"] else upper_first(say_day(user.at(item[1]["at"]).date(), now.date()))

    parts = []
    for title, items in groupby(shown, section):
        lines = [f"<b>{title}</b>"]
        for n, r in items:
            at, rule = user.at(r["at"]), store.unpack(r["rule"])
            lines.append(f"{n}. {esc(short(r['text'], 60))}, {describe(rule, at)}" if rule else f"{n}. {at:%H:%M} {esc(short(r['text'], 60))}")
        parts.append("\n".join(lines))
    buttons = [(str(n), f"open:{r['id']}:{page}") for n, r in shown]
    turn = [("‹", f"list:{page - 1}")] * (page > 0) + [(f"{page + 1} из {pages}", f"list:{page}"), ("›", f"list:{page + 1}")][: 1 + (page < pages - 1)]
    return "\n\n".join(parts), keys(buttons[:5], buttons[5:], turn if pages > 1 else None)


# ---------- обработчики ----------
def build(app: App) -> None:
    r, db = app.router, app.db
    r.message.filter(F.chat.type == "private")

    async def greet(event: Message | CallbackQuery, user: User) -> None:
        clock = f"Время: {zone_title(user.zone_name)}, сейчас {user.now(app):%H:%M}."
        await show(event, f"Напишите, о чём и когда напомнить, как сказали бы другу:\n{EXAMPLES}\n{clock}", keys([("Другой часовой пояс", "zones")]))

    async def ask_zone(event: Message | CallbackQuery, state: FSMContext, hello: str = "") -> None:
        await state.set_state(Ask.clock)
        text = f"{hello}Выберите город, где часы идут так же, как у вас. Или напишите, который у вас час, например {app.now():%H:%M}."
        await show(event, text, keys(*zone_rows(app.now(), "zone")))

    @r.my_chat_member()
    async def stopped_or_back(event: ChatMemberUpdated) -> None:
        await db.run("UPDATE users SET blocked = ? WHERE id = ?", event.new_chat_member.status == "kicked", event.from_user.id)

    @r.message(CommandStart())
    async def start(message: Message, state: FSMContext) -> None:
        await state.clear()
        user = await store.user(app, message.from_user.id)
        await db.run("UPDATE users SET blocked = 0 WHERE id = ?", user.id)
        if user.zone_name:
            await greet(message, user)
        else:
            await ask_zone(message, state, "Привет! Я напоминаю о делах вовремя, поэтому сначала сверим часы.\n\n")

    @r.message(Command("help"))
    async def helps(message: Message) -> None:
        await message.answer(HELP)

    @r.message(Command("cancel"))
    async def cancel(message: Message, state: FSMContext) -> None:
        await state.clear()
        await message.answer("Хорошо, ничего не меняю.")

    # --- список и карточка
    @r.message(Command("list"))
    async def listing(message: Message, state: FSMContext) -> None:
        await state.clear()
        await show(message, *await board(app, await store.user(app, message.from_user.id)))

    @r.callback_query(Tap("list"))
    async def turn_page(call: CallbackQuery, args: list[str]) -> None:
        await show(call, *await board(app, await store.user(app, call.from_user.id), int(args[0])))

    @r.callback_query(Tap("open"))
    async def open_card(call: CallbackQuery, args: list[str]) -> str | None:
        user, row = await store.user(app, call.from_user.id), await store.get(db, call.from_user.id, args[0])
        if not row or row["state"] != "on":
            await show(call, *await board(app, user, int(args[1])))
            return "Этого напоминания уже нет"
        await show(call, card(row, user, app), card_keys(row, user, app, page=int(args[1])))

    @r.callback_query(Tap("del"))
    async def delete(call: CallbackQuery, args: list[str]) -> str | None:
        user, row = await store.user(app, call.from_user.id), await store.get(db, call.from_user.id, args[0])
        if not row or not await db.run("UPDATE reminders SET state = 'off' WHERE id = ? AND state = 'on'", row["id"]):
            return "Уже удалено"
        if len(args) > 1:
            await show(call, *await board(app, user, int(args[1])))
            return "Удалено"
        await show(call, f"Удалено: <s>{esc(row['text'])}</s>", keys([("Вернуть", f"back:{row['id']}")]))

    @r.callback_query(Tap("back"))
    async def restore(call: CallbackQuery, args: list[str]) -> str | None:
        user, row = await store.user(app, call.from_user.id), await store.get(db, call.from_user.id, args[0])
        if not row or row["at"] <= app.now().timestamp():
            return "Время уже прошло. Напишите напоминание заново"
        await db.run("UPDATE reminders SET state = 'on' WHERE id = ?", row["id"])
        await show(call, card(row, user, app), card_keys(row, user, app))

    # --- настройки
    async def settings_page(event: Message | CallbackQuery, user: User) -> None:
        text = (
            f"<b>Часовой пояс:</b> {zone_title(user.zone_name)}, сейчас {user.now(app):%H:%M}\n"
            f"<b>Утро:</b> {user.morning:%H:%M}. Так я понимаю «утром» и дела, у которых есть день, но нет времени."
        )
        hours = [(f"{'• ' if user.morning.hour == h else ''}{h}:00", f"morning:{h}") for h in (6, 7, 8, 9, 10)]
        await show(event, text, keys(hours, [("Часовой пояс", "zones")]))

    @r.message(Command("settings"))
    async def settings(message: Message, state: FSMContext) -> None:
        await state.clear()
        await settings_page(message, await store.user(app, message.from_user.id))

    @r.callback_query(Tap("morning"))
    async def set_morning(call: CallbackQuery, args: list[str]) -> str:
        await store.user(app, call.from_user.id)
        await db.run("UPDATE users SET morning = ? WHERE id = ?", f"{int(args[0]):02d}:00", call.from_user.id)
        await settings_page(call, await store.user(app, call.from_user.id))
        return "Запомнил"

    @r.callback_query(Tap("zones"))
    async def zones(call: CallbackQuery, state: FSMContext) -> None:
        await ask_zone(call, state)

    @r.callback_query(Tap("zone"))
    async def set_zone(call: CallbackQuery, args: list[str], state: FSMContext) -> str:
        await state.clear()
        await store.user(app, call.from_user.id)
        await store.move_zone(app, call.from_user.id, ":".join(args))
        await greet(call, await store.user(app, call.from_user.id))
        return "Часы сверили"

    @r.message(Ask.clock, F.text, ~F.text.startswith("/"))
    async def zone_from_clock(message: Message, state: FSMContext) -> None:
        name = zone_by_clock(message.text, app.now())
        if not name:
            await message.answer(f"Напишите время цифрами, например {app.now():%H:%M}, или выберите город выше.")
            return
        await state.clear()
        await store.user(app, message.from_user.id)
        await store.move_zone(app, message.from_user.id, name)
        await greet(message, await store.user(app, message.from_user.id))

    # --- создание
    async def save(message: Message, user: User, plan: Plan, keep: int | None = None) -> None:
        number = await store.add(db, user.id, plan, app.now(), source=message.message_id, keep=keep)
        row = await store.get(db, user.id, number)
        sent = await message.answer(card(row, user, app, plan.note), reply_markup=card_keys(row, user, app, plan.other))
        await db.run("UPDATE reminders SET card = ? WHERE id = ?", sent.message_id, number)

    async def ask_when(message: Message, state: FSMContext, user: User, plan: Plan, keep: int | None = None, hint: datetime | None = None) -> None:
        number = await store.add(db, user.id, plan, app.now(), source=message.message_id, keep=keep, state="draft")
        text = f"<b>{esc(short(plan.text, 200))}</b>\n" + ("Во сколько напомнить?" if plan.day else "Когда напомнить? Выберите или напишите: завтра в 9")
        sent = await message.answer(text, reply_markup=when_keys(number, user, app, plan.day, hint))
        await db.run("UPDATE reminders SET card = ? WHERE id = ?", sent.message_id, number)
        await state.set_state(Ask.when)
        await state.set_data({"id": number, "day": plan.day.isoformat() if plan.day else None})

    async def full(message: Message, user: User) -> bool:
        if await db.value("SELECT count(*) FROM reminders WHERE user_id = ? AND state = 'on'", user.id) < LIMIT:
            return False
        await message.answer(f"У вас уже {LIMIT} напоминаний, это предел. Удалите лишние в /list")
        return True

    @r.message(StateFilter(None), F.text.startswith("/"))
    async def unknown_command(message: Message) -> None:
        await message.answer("Такой команды нет. Список команд — в кнопке «Меню» слева от поля ввода.")

    @r.message(Ask.what)
    async def got_subject(message: Message, state: FSMContext) -> None:
        """Время уже известно, это сообщение — о чём напомнить."""
        user, row = await store.user(app, message.from_user.id), await store.get(db, message.from_user.id, (await state.get_data())["id"])
        if message.text and message.text.startswith("/") or not row or row["state"] != "draft":
            return await new(message, state)
        if message.text and not message.forward_origin and (plan := understand(message.text, user.now(app), user.morning)).at and plan.text:
            return await new(message, state)  # вместо ответа пришло новое напоминание целиком
        await state.clear()
        if row["at"] <= app.now().timestamp():
            await message.answer("Пока вы думали, это время прошло. Напишите напоминание заново.")
            return
        await db.run("UPDATE reminders SET text = ?, keep = ?, state = 'on' WHERE id = ?", content(message), kept(message), row["id"])
        row = await store.get(db, user.id, row["id"])
        await message.answer(card(row, user, app), reply_markup=card_keys(row, user, app))

    @r.message(Ask.when, F.text, ~F.text.startswith("/"), F.forward_origin.is_(None))
    async def got_time(message: Message, state: FSMContext) -> None:
        user, data = await store.user(app, message.from_user.id), await state.get_data()
        row, text = await store.get(db, user.id, data["id"]), message.text.strip()
        if re.fullmatch(r"\d{1,2}([:. -]\d\d)?(\s*(утра|дня|вечера|ночи))?", text.lower()):
            text = f"в {text}"
        plan = understand(f"{text} {say_exact(data['day'])}".strip() if data.get("day") else text, user.now(app), user.morning)
        if not row or row["state"] == "off" or (plan.text and not plan.problem):
            return await new(message, state)
        if not plan.at:
            await message.answer(plan.problem or "Не понял время. Напишите, например: завтра в 9, через 20 минут, в пятницу в 18:30")
            return
        await state.clear()
        await db.run("UPDATE reminders SET at = ?, local = ?, rule = ?, state = 'on' WHERE id = ?", *store.timing(plan), row["id"])
        row = await store.get(db, user.id, row["id"])
        await message.answer(card(row, user, app, plan.note), reply_markup=card_keys(row, user, app, plan.other))

    def say_exact(day: str) -> str:
        return f"{date.fromisoformat(day):%d.%m.%Y}"

    def content(message: Message) -> str:
        words = message.text or message.caption or KINDS.get(message.content_type, "Сообщение")
        return words if len(words) <= 1000 else words[:999] + "…"

    def kept(message: Message) -> int | None:
        """Сообщение, к которому нужно вернуться: пересланное или с вложением."""
        return message.message_id if message.forward_origin or not message.text else None

    @r.message()
    async def new(message: Message, state: FSMContext) -> None:
        user = await store.user(app, message.from_user.id)
        if not user.zone_name:
            return await ask_zone(message, state, "Сначала сверим часы.\n\n")
        if await full(message, user):
            return
        await state.clear()
        now, text = user.now(app), content(message)
        if message.forward_origin or not (message.text or message.caption):
            # в чужом сообщении тоже может быть время: предлагаем его первой кнопкой
            guess = understand(text, now, user.morning).at if message.forward_origin else None
            return await ask_when(message, state, user, Plan(text), keep=message.message_id, hint=guess)
        lines = [x for x in text.splitlines() if x.strip()]
        if message.text and 1 < len(lines) <= 20:
            plans = [understand(x, now, user.morning) for x in lines]
            if all(p.at and p.text for p in plans):
                return await several(message, user, plans)
        plan = understand(text, now, user.morning)
        if plan.problem:
            await message.answer(f"{plan.problem}.")
        elif not plan.text and not message.text:
            plan.text = KINDS.get(message.content_type, "Сообщение")
            await save(message, user, plan, keep=kept(message))
        elif not plan.text and plan.at:
            number = await store.add(db, user.id, plan, app.now(), source=message.message_id, state="draft")
            await state.set_state(Ask.what)
            await state.set_data({"id": number})
            words = describe(plan.repeat, plan.at) if plan.repeat else say_moment(plan.at, now)
            await message.answer(f"{upper_first(words)}. О чём напомнить?", reply_markup=keys([("Просто напомнить", f"just:{number}"), ("Отмена", f"drop:{number}")]))
        elif plan.at:
            await save(message, user, plan, keep=kept(message))
        elif plan.text:
            await ask_when(message, state, user, plan, keep=kept(message))
        else:
            await message.answer(f"Напишите, о чём и когда напомнить:\n{EXAMPLES}")

    async def several(message: Message, user: User, plans: list[Plan]) -> None:
        now = user.now(app)
        async with db.together():
            for plan in plans:
                await store.add(db, user.id, plan, app.now(), source=message.message_id)
        lines = [f"• {esc(short(p.text, 60))}: {describe(p.repeat, p.at) if p.repeat else say_moment(p.at, now)}" for p in plans]
        await message.answer(f"Записал {count(len(plans), 'напоминание', 'напоминания', 'напоминаний')}:\n" + "\n".join(lines), reply_markup=keys([("Открыть список", "list:0")]))

    @r.edited_message(F.text)
    async def edited(message: Message) -> None:
        """Человек исправил своё сообщение: меняем напоминание."""
        rows = await db.all("SELECT * FROM reminders WHERE user_id = ? AND source = ? AND state = 'on' AND card IS NOT NULL", message.from_user.id, message.message_id)
        if len(rows) != 1:
            return
        user = await store.user(app, message.from_user.id)
        plan = understand(message.text, user.now(app), user.morning)
        if not plan.at or not plan.text:
            await answer_to(message, f"{plan.problem or 'Не понял новое время'}. Напоминание осталось прежним.")
            return
        await db.run("UPDATE reminders SET text = ?, at = ?, local = ?, rule = ? WHERE id = ?", plan.text, *store.timing(plan), rows[0]["id"])
        row = await store.get(db, user.id, rows[0]["id"])
        text, kb = card(row, user, app, "Исправил по вашему сообщению"), card_keys(row, user, app, plan.other)
        try:
            await app.bot.edit_message_text(text, chat_id=user.id, message_id=row["card"], reply_markup=kb)
        except TelegramAPIError:
            await message.answer(text, reply_markup=kb)

    @r.callback_query(Tap("at"))
    async def pick_time(call: CallbackQuery, args: list[str], state: FSMContext) -> str | None:
        user, row, at = await store.user(app, call.from_user.id), await store.get(db, call.from_user.id, args[0]), user_time(args[1])
        if not row or row["state"] == "off":
            return "Этого напоминания уже нет"
        if at <= app.now().timestamp():
            return "Это время уже прошло"
        moment = user.at(at)
        async with db.together():
            await db.run(
                "UPDATE reminders SET at = ?, local = ?, rule = NULL, state = 'on' WHERE id = ?", at, moment.replace(tzinfo=None).isoformat(), row["id"],
            )
        await state.clear()
        row = await store.get(db, user.id, row["id"])
        await show(call, card(row, user, app), card_keys(row, user, app))

    def user_time(text: str) -> float:
        return float(int(text))

    @r.callback_query(Tap("just"))
    async def without_text(call: CallbackQuery, args: list[str], state: FSMContext) -> str | None:
        user, row = await store.user(app, call.from_user.id), await store.get(db, call.from_user.id, args[0])
        if not row or row["at"] <= app.now().timestamp():
            return "Это время уже прошло"
        await db.run("UPDATE reminders SET text = 'Пора!', state = 'on' WHERE id = ? AND state = 'draft'", row["id"])
        await state.clear()
        row = await store.get(db, user.id, row["id"])
        await show(call, card(row, user, app), card_keys(row, user, app))

    @r.callback_query(Tap("drop"))
    async def drop(call: CallbackQuery, args: list[str], state: FSMContext) -> None:
        """Отмена вопроса «когда». Готовое напоминание при этом остаётся."""
        await state.clear()
        user, row = await store.user(app, call.from_user.id), await store.get(db, call.from_user.id, args[0])
        if row and row["state"] == "on":
            await show(call, card(row, user, app), card_keys(row, user, app))
        else:
            await db.run("DELETE FROM reminders WHERE id = ? AND user_id = ? AND state = 'draft'", int(args[0]), user.id)
            await show(call, "Хорошо, не напоминаю.")

    @r.callback_query(Tap("change"))
    async def change(call: CallbackQuery, args: list[str], state: FSMContext) -> str | None:
        user, row = await store.user(app, call.from_user.id), await store.get(db, call.from_user.id, args[0])
        if not row or row["state"] != "on":
            return "Этого напоминания уже нет"
        await state.set_state(Ask.when)
        await state.set_data({"id": row["id"]})
        await show(call, f"{card(row, user, app)}\n\nНа какое время перенести? Выберите или напишите: завтра в 9", when_keys(row["id"], user, app))

    # --- когда напоминание пришло
    @r.callback_query(Tap("done"))
    async def done(call: CallbackQuery, args: list[str]) -> str:
        user, shot = await store.user(app, call.from_user.id), await db.one("SELECT * FROM shots WHERE id = ? AND user_id = ?", int(args[0]), call.from_user.id)
        if not shot or not await db.run("UPDATE shots SET state = 'done' WHERE id = ? AND state != 'done'", shot["id"]):
            return "Уже отмечено"
        await db.run("UPDATE reminders SET state = 'off' WHERE id = ? AND rule IS NULL", shot["next_id"] or 0)
        row, text = await store.get(db, user.id, shot["reminder_id"]), f"✅ <s>{esc(shot['text'])}</s>"
        if row and row["rule"] and row["state"] == "on":
            text += f"\nСледующее: {say_moment(user.at(row['at']), user.now(app))}"
        await show(call, text)
        return "Отлично!"

    @r.callback_query(Tap("later"))
    async def later(call: CallbackQuery, args: list[str]) -> str | None:
        user, now = await store.user(app, call.from_user.id), app.now()
        shot = await db.one("SELECT * FROM shots WHERE id = ? AND user_id = ?", int(args[0]), user.id)
        if args[1] == "day":  # завтра в то же время, на которое было назначено
            planned = user.at(shot["at"]) if shot else user.now(app)
            at = datetime.combine(user.now(app).date() + timedelta(days=1), planned.time(), tzinfo=user.zone)
        else:
            at = user.now(app) + timedelta(minutes=int(args[1]))
        async with db.together():
            if not shot or not await db.run("UPDATE shots SET state = 'snoozed' WHERE id = ? AND state IN ('due', 'sent')", shot["id"]):
                return "Уже отмечено"
            number = await store.add(db, user.id, Plan(shot["text"], at, fixed=args[1] == "day"), now, keep=shot["keep"])
            await db.run("UPDATE shots SET next_id = ? WHERE id = ?", number, shot["id"])
        text = f"⏳ <b>{esc(shot['text'])}</b>\nНапомню ещё раз {say_moment(at, user.now(app)).replace('сегодня ', '')}"
        await show(call, text, keys([("✅ Уже сделано", f"done:{shot['id']}", "success")]))

    # --- фоновые задачи
    app.every(1, ring)
    app.every(3600, clean)


# ---------- отправка ----------
async def ring(app: App) -> None:
    """Переносит наступившие напоминания в очередь и отправляет всё, что в ней есть."""
    db, now = app.db, app.now()
    due = await db.all(
        "SELECT r.*, u.zone, u.morning FROM reminders r JOIN users u ON u.id = r.user_id"
        " WHERE r.state = 'on' AND r.at <= ? AND NOT u.blocked ORDER BY r.at LIMIT 200", now.timestamp(),
    )
    for r in due:
        rule = store.unpack(r["rule"])
        async with db.together():
            if rule:
                local = now.astimezone(store.zone(r["zone"]))
                at = following(rule, datetime.fromtimestamp(r["at"], local.tzinfo), local)
                moved = await db.run(
                    "UPDATE reminders SET at = ?, local = ? WHERE id = ? AND state = 'on' AND at = ?",
                    at.timestamp(), at.replace(tzinfo=None).isoformat() if r["local"] else None, r["id"], r["at"],
                )
            else:
                moved = await db.run("UPDATE reminders SET state = 'off' WHERE id = ? AND state = 'on' AND at = ?", r["id"], r["at"])
            if moved:
                await db.add(
                    "INSERT INTO shots(reminder_id, user_id, text, at, keep, try_at) VALUES(?, ?, ?, ?, ?, ?)",
                    r["id"], r["user_id"], r["text"], r["at"], r["keep"], now.timestamp(),
                )
    shots = await db.all("SELECT s.*, u.zone FROM shots s JOIN users u ON u.id = s.user_id WHERE s.state = 'due' AND s.try_at <= ? ORDER BY s.at LIMIT 200", now.timestamp())
    for i in range(0, len(shots), 20):  # Telegram принимает около 30 сообщений в секунду
        await asyncio.gather(*(deliver(app, shot, now) for shot in shots[i : i + 20]))
        if len(shots) > i + 20:
            await asyncio.sleep(1)


async def deliver(app: App, shot: Row, now: datetime) -> None:
    # сначала занимаем отправку на минуту: второй такой же проход её уже не возьмёт, а после сбоя она освободится сама
    tries, lease = shot["tries"] + 1, now.timestamp() + 60
    if not await app.db.run(
        "UPDATE shots SET tries = ?, try_at = ? WHERE id = ? AND state = 'due' AND tries = ?", tries, lease, shot["id"], shot["tries"],
    ):
        return
    text = f"⏰ <b>{esc(shot['text'])}</b>"
    if now.timestamp() - shot["at"] > 180:
        planned = datetime.fromtimestamp(shot["at"], store.zone(shot["zone"]))
        text += f"\n<i>Опоздал: должно было прийти {say_moment(planned, now.astimezone(planned.tzinfo))}</i>"
    try:
        await reach(app.bot.send_message(shot["user_id"], text, reply_markup=ring_keys(shot["id"]), reply_parameters=quote(shot["keep"])))
    except Blocked:
        await app.db.run("UPDATE users SET blocked = 1 WHERE id = ?", shot["user_id"])
        await app.db.run("UPDATE shots SET state = 'lost' WHERE id = ?", shot["id"])
    except TelegramAPIError as e:
        log.warning("Напоминание %s не ушло с %s-й попытки: %s", shot["id"], tries, e)
        await app.db.run(
            "UPDATE shots SET try_at = ?, state = ? WHERE id = ? AND state = 'due'",
            now.timestamp() + min(600, 10 * 2**tries), "due" if tries < 12 else "lost", shot["id"],
        )
    else:
        await app.db.run("UPDATE shots SET state = 'sent' WHERE id = ? AND state = 'due'", shot["id"])


async def clean(app: App) -> None:
    """Старое не копится: черновики живут сутки, отработанное — месяц."""
    now = app.now().timestamp()
    await app.db.run("DELETE FROM reminders WHERE state = 'draft' AND made < ?", now - 86400)
    await app.db.run("DELETE FROM reminders WHERE state = 'off' AND max(made, coalesce(at, 0)) < ?", now - 30 * 86400)
    await app.db.run("DELETE FROM shots WHERE state != 'due' AND at < ?", now - 30 * 86400)
