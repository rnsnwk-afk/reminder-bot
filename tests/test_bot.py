"""Разговоры с ботом целиком: что человек пишет и что видит."""
import unittest
import unittest.mock
from datetime import timedelta

from aiogram.exceptions import TelegramNetworkError

from tests.fake import BotCase


class Reminders(BotCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.anna = self.person("Аня")
        await self.anna.says("/start")

    async def test_simple(self):
        anna = self.anna
        await anna.says("завтра в 9 позвонить маме")
        self.assertEqual(str(anna.last), "🔔 Позвонить маме\nЗавтра, 24 декабря, в 09:00\n[Изменить время] [Удалить]")
        await self.forward(hours=18, minutes=59)
        self.assertNotIn("⏰", anna.screen)
        await self.forward(minutes=1)
        self.assertEqual(str(anna.last), "⏰ Позвонить маме\n[✅ Готово]\n[+10 мин] [+1 час] [Завтра]")
        self.assertEqual(await anna.taps("Готово"), "Отлично!")
        self.assertEqual(str(anna.last), "✅ Позвонить маме")
        count = len(anna.notes)
        await self.forward(days=3)
        self.assertEqual(len(anna.notes), count)

    async def test_snooze(self):
        anna = self.anna
        await anna.says("через 20 минут вынуть пирог")
        await self.forward(minutes=20)
        await anna.taps("+10 мин")
        self.assertEqual(str(anna.last), "⏳ Вынуть пирог\nНапомню ещё раз в 14:30\n[✅ Уже сделано]")
        await self.forward(minutes=10)
        self.assertIn("⏰ Вынуть пирог", str(anna.last))
        await anna.taps("Завтра")
        self.assertIn("Напомню ещё раз завтра, 24 декабря, в 14:30", str(anna.last))
        await anna.taps("Уже сделано")
        count = len(anna.notes)
        await self.forward(days=2)
        self.assertEqual(len(anna.notes), count, "отложенное напоминание отменено вместе с делом")

    async def test_double_tap(self):
        anna = self.anna
        await anna.says("через 5 минут чай")
        await self.forward(minutes=5)
        note = anna.last
        await anna.taps("+10 мин")
        note.keyboard = self.tg.of("SendMessage")[-1].reply_markup  # старая клавиатура на втором телефоне
        self.assertEqual(await anna.taps("+10 мин", note=note), "Уже отмечено")
        self.assertEqual(await self.db.value("SELECT count(*) FROM reminders WHERE state = 'on'"), 1)

    async def test_repeating(self):
        anna = self.anna
        await anna.says("по будням в 7:30 зарядка")
        self.assertIn("🔁 Зарядка\nПо будням в 07:30\nБлижайшее: завтра, 24 декабря, в 07:30", str(anna.last))
        await self.forward(hours=17, minutes=30)
        await anna.taps("Готово")
        self.assertIn("Следующее: завтра, 25 декабря, в 07:30", str(anna.last))
        await self.forward(days=1)
        self.assertIn("⏰ Зарядка", str(anna.last))
        before = len(anna.notes)
        await self.forward(days=1)
        self.assertEqual(len(anna.notes), before, "в субботу зарядки нет")

    async def test_asks_when(self):
        anna = self.anna
        await anna.says("купить молоко")
        self.assertIn("Когда напомнить?", anna.last.text)
        await anna.taps("Через час")
        self.assertIn("🔔 Купить молоко\nСегодня в 15:00", str(anna.last))
        await anna.says("сегодня забрать посылку")
        self.assertIn("Во сколько напомнить?", anna.last.text)
        self.assertNotIn("13:00", str(anna.last), "прошедшие часы не предлагаются")
        await anna.says("9 вечера")
        self.assertIn("🔔 Забрать посылку\nСегодня в 21:00", str(anna.last))

    async def test_asks_what(self):
        anna = self.anna
        await anna.says("завтра в 10")
        self.assertIn("Завтра, 24 декабря, в 10:00. О чём напомнить?", anna.last.text)
        await anna.says("Паспорт взять")
        self.assertIn("🔔 Паспорт взять\nЗавтра, 24 декабря, в 10:00", str(anna.last))
        await anna.says("через 20 минут")
        await anna.taps("Просто напомнить")
        await self.forward(minutes=20)
        self.assertIn("⏰ Пора!", str(anna.last))

    async def test_new_reminder_instead_of_answer(self):
        anna = self.anna
        await anna.says("купить молоко")
        await anna.says("завтра в 12 к врачу")
        self.assertIn("🔔 К врачу", str(anna.last))
        await anna.taps("Через час")  # вопрос про молоко остался в чате и работает
        self.assertIn("🔔 Купить молоко\nСегодня в 15:00", anna.screen)

    async def test_second_guess(self):
        anna = self.anna
        await anna.says("в 9 позвонить")
        self.assertIn("Завтра, 24 декабря, в 09:00\n[Лучше сегодня в 21:00]", str(anna.last))
        await anna.taps("Лучше сегодня")
        self.assertIn("Сегодня в 21:00\n[Изменить время]", str(anna.last))

    async def test_edit_own_message(self):
        anna = self.anna
        note = await anna.says("завтра в 9 позвонить маме")
        card = anna.last
        await anna.edits(note, "завтра в 11 позвонить папе")
        self.assertIn("🔔 Позвонить папе\nЗавтра, 24 декабря, в 11:00\nИсправил", card.text)
        await anna.edits(note, "вчера в 9")
        self.assertIn("осталось прежним", anna.last.text)
        self.assertEqual(await self.db.value("SELECT count(*) FROM reminders WHERE state = 'on'"), 1)

    async def test_several_lines(self):
        anna = self.anna
        await anna.says("завтра в 9 врач\nв пятницу в 18 кино\nпо вт в 19 английский")
        self.assertIn("Записал 3 напоминания:\n• Врач: завтра, 24 декабря, в 09:00\n• Кино: послезавтра, 25 декабря, в 18:00", anna.last.text)
        await anna.taps("Открыть список")
        self.assertIn("Повторяются\n3. Английский, по вторникам в 19:00", anna.last.text)

    async def test_forwarded_message_comes_back(self):
        anna = self.anna
        origin = {"type": "hidden_user", "sender_user_name": "Олег", "date": 1}
        note = await anna.says("Встречаемся завтра в 18:00 у кинотеатра", forward_origin=origin)
        self.assertIn("[Завтра, 24 декабря, в 18:00]", str(anna.last))
        await anna.taps("Через час")
        await self.forward(hours=1)
        self.assertEqual(anna.last.reply, note.id)
        voice = await anna.sends("voice")
        self.assertIn("Голосовое сообщение\nКогда напомнить?", anna.last.text)
        await anna.taps("Через 10 минут")
        await self.forward(minutes=10)
        self.assertEqual((anna.last.reply, anna.last.text), (voice.id, "⏰ Голосовое сообщение"))
        photo = await anna.sends("photo", caption="завтра в 9 оплатить счёт")
        self.assertIn("🔔 Оплатить счёт", anna.last.text)
        await self.forward(days=1)
        self.assertEqual(anna.last.reply, photo.id)

    async def test_list_change_delete_restore(self):
        anna = self.anna
        for i in range(12):
            await anna.says(f"завтра в {9 + i} дело {i + 1}")
        await anna.says("/list")
        self.assertIn("Завтра, 24 декабря\n1. 09:00 Дело 1\n", anna.last.text)
        await anna.taps("›")
        self.assertIn("11. 19:00 Дело 11\n12. 20:00 Дело 12", anna.last.text)
        await anna.taps("12")
        await anna.taps("Удалить")
        self.assertNotIn("Дело 12", anna.last.text)
        await anna.taps("11")
        await anna.taps("Изменить время")
        await anna.says("в пятницу в 15")
        self.assertIn("🔔 Дело 11\nПослезавтра, 25 декабря, в 15:00", anna.last.text)
        await anna.taps("Удалить")
        self.assertIn("Удалено: Дело 11", anna.last.text)
        await anna.taps("Вернуть")
        self.assertIn("🔔 Дело 11\nПослезавтра", anna.last.text)

    async def test_cancel(self):
        anna = self.anna
        await anna.says("купить молоко")
        await anna.taps("Отмена")
        self.assertEqual(anna.last.text, "Хорошо, не напоминаю.")
        self.assertEqual(await self.db.value("SELECT count(*) FROM reminders"), 0)
        await anna.says("завтра в 9 чай")
        await anna.taps("Изменить время")
        await anna.taps("Отмена")
        self.assertIn("🔔 Чай\nЗавтра", anna.last.text)

    async def test_strange_messages(self):
        anna = self.anna
        for text in ("<b>завтра</b> в 9 a < b & c", "вчера в 9 ужин", "/nope", "🙂", "завтра в 9 " + "очень " * 700):
            await anna.says(text)
        self.assertIn("a < b & c", anna.screen)
        await self.forward(days=1)
        self.assertIn("⏰", anna.last.text)

    async def test_strangers_cannot_touch(self):
        """Номера напоминаний легко подобрать, поэтому каждый запрос проверяет владельца."""
        await self.anna.says("завтра в 9 секрет")
        oleg, note = self.person("Олег"), self.anna.last
        await oleg.says("/start")
        for label in ("Изменить время", "Удалить"):
            await oleg.taps(label, note=note)
        self.assertNotIn("секрет", oleg.screen.lower())
        self.assertEqual(await self.db.value("SELECT state FROM reminders"), "on")

    async def test_zone(self):
        anna = self.anna
        await anna.says("завтра в 9 утра звонок")
        await anna.says("через 2 часа таймер")
        await anna.says("/settings")
        await anna.taps("Часовой пояс")
        self.assertIn("[Алматы, Астана 14:00] [Москва 12:00]", str(anna.last))
        await anna.taps("Москва")
        self.assertIn("Время: Москва, сейчас 12:00", anna.last.text)
        await anna.says("/list")
        self.assertIn("Сегодня\n1. 14:00 Таймер\n\nЗавтра, 24 декабря\n2. 09:00 Звонок", anna.last.text)
        await anna.says("/start")
        await anna.taps("Другой часовой пояс")
        await anna.says("14:32")
        self.assertIn("Время: UTC+05:30, сейчас 14:30", anna.last.text)

    async def test_morning(self):
        anna = self.anna
        await anna.says("/settings")
        await anna.taps("7:00")
        await anna.says("завтра пробежка")
        self.assertIn("Завтра, 24 декабря, в 07:00\nВремя не указано, поставил 07:00", anna.last.text)

    async def test_first_start_without_zone(self):
        self.app.env.pop("TIMEZONE")
        oleg = self.person("Олег")
        await oleg.says("завтра в 9 чай")
        self.assertIn("Сначала сверим часы", oleg.last.text)
        await oleg.taps("Ташкент")
        await oleg.says("завтра в 9 чай")
        self.assertIn("🔔 Чай", oleg.last.text)


class Delivery(BotCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.anna = self.person("Аня")
        await self.anna.says("завтра в 9 позвонить маме")

    async def test_late_after_downtime(self):
        await self.forward(hours=30)
        self.assertIn("⏰ Позвонить маме\nОпоздал: должно было прийти сегодня в 09:00", str(self.anna.last))

    async def test_retry_when_telegram_is_down(self):
        self.tg.trouble = [lambda m: TelegramNetworkError(method=m, message="нет связи")] * 4
        with unittest.mock.patch("bot.kit.asyncio.sleep", unittest.mock.AsyncMock()), self.assertLogs("bot", "WARNING"):
            await self.forward(hours=19)
        self.assertNotIn("⏰", self.anna.screen)
        await self.forward(minutes=1)
        self.assertIn("⏰ Позвонить маме", str(self.anna.last))
        count = len(self.anna.notes)
        await self.forward(minutes=30)
        self.assertEqual(len(self.anna.notes), count, "повторная отправка не дублирует")

    async def test_crash_between_queue_and_sending(self):
        """Бот упал, когда напоминание уже в очереди, но ещё не ушло."""
        await self.db.run("UPDATE reminders SET state = 'off'")
        await self.db.add("INSERT INTO shots(reminder_id, user_id, text, at, try_at) VALUES(1, ?, 'Позвонить маме', ?, 0)", self.anna.id, self.clock.timestamp())
        await self.forward(seconds=1)
        self.assertIn("⏰ Позвонить маме", str(self.anna.last))

    async def test_blocked_and_back(self):
        await self.anna.says("каждый день в 8 таблетки")
        await self.anna.leaves()
        calls = len(self.tg.calls)
        await self.forward(days=2)
        self.assertEqual(len(self.tg.calls), calls, "тому, кто остановил бота, не пишем")
        await self.anna.leaves(back=True)
        await self.anna.says("/start")
        await self.forward(minutes=1)
        self.assertEqual(self.anna.screen.count("⏰"), 2)

    async def test_two_ticks_at_once(self):
        import asyncio

        from bot.app import ring

        self.clock += timedelta(hours=19)
        await asyncio.gather(*(ring(self.app) for _ in range(5)))
        self.assertEqual(self.anna.screen.count("⏰"), 1)

    async def test_cleaning(self):
        await self.anna.says("купить молоко")
        await self.forward(days=2)
        self.assertEqual(await self.db.value("SELECT count(*) FROM reminders WHERE state = 'draft'"), 0)
        await self.forward(days=40)
        self.assertEqual(await self.db.value("SELECT count(*) FROM reminders") + await self.db.value("SELECT count(*) FROM shots"), 0)


if __name__ == "__main__":
    unittest.main()
