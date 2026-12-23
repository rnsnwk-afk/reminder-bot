<a id="top"></a>

<p align="center">
  <a href="https://rnsnwk-afk.github.io/reminder-bot/"><picture><source media="(max-width: 576px) and (prefers-color-scheme: light)" srcset="docs/look/compact-light.svg"><source media="(max-width: 576px)" srcset="docs/look/compact.svg"><source media="(prefers-color-scheme: light)" srcset="docs/look/cover-light.svg"><img src="docs/look/cover.svg" alt="Напоминалка. Понимает время словами" width="100%"></picture></a>
</p>

<p align="center">
  <a href="#demo"><img src="docs/look/open.svg" alt="Смотреть демо" height="42"></a> &nbsp;
  <a href="#start"><img src="docs/look/start.svg" alt="Запуск" height="42"></a> &nbsp;
  <a href="#more"><img src="docs/look/all.svg" alt="Другие боты" height="42"></a>
</p>

<p align="center">
  <strong>Telegram-бот, которому пишут как другу: «завтра в 9 позвонить маме», «по будням в 7:30 зарядка», «через 20 минут вынуть пирог». Дату, время и повтор он находит в тексте сам.</strong>
</p>

<p align="center">
  <a href="https://github.com/rnsnwk-afk/reminder-bot/actions/workflows/tests.yml"><img src="https://github.com/rnsnwk-afk/reminder-bot/actions/workflows/tests.yml/badge.svg" alt="Тесты"></a>
  <img src="https://img.shields.io/badge/Python-3776AB?logo=python&amp;logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/aiogram_3-2188ca?logo=telegram&amp;logoColor=white" alt="aiogram 3">
  <img src="https://img.shields.io/badge/SQLite-0b668d?logo=sqlite&amp;logoColor=white" alt="SQLite">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-lightgrey" alt="MIT"></a>
</p>

<p align="center">
  <picture><source media="(prefers-color-scheme: light)" srcset="docs/look/flow-light.svg"><img src="docs/look/flow.svg" alt="Напиши задачу · Проверь время · Получи сигнал" width="100%"></picture>
</p>

<a id="demo"></a>

<p align="center">
  <picture>
    <source media="(max-width: 640px)" srcset="docs/demo-phone.webp">
    <img src="docs/demo.webp" alt="Человек пишет три напоминания обычными словами, бот отвечает датой и временем, а через 20 минут напоминает про пирог" width="100%">
  </picture>
</p>

## <a><img src="docs/look/star.svg" width="34" alt="" align="absmiddle"></a>&nbsp; Что умеет

- **Понимает живую речь.** «В половине шестого», «в конце месяца», «без четверти семь вечера», «каждые 2 часа с 9 до 21».
- **Догадывается.** Днём «в 5» значит 17:00. Если фразу можно понять двояко, рядом будет кнопка со вторым вариантом.
- **Исправляется вместе с вами.** Поправьте своё сообщение, и напоминание изменится. Удалённое возвращается одной кнопкой.
- **Откладывает** на 10 минут, на час или до завтра.
- **Вернёт что угодно.** Перешлите сообщение, фото или голосовое и напишите, когда о нём вспомнить.
- **Часовой пояс у каждого свой.** Достаточно написать, который у вас час.
- **Ничего не теряет.** Если сервер лежал, напоминание придёт сразу после запуска и ровно один раз.

<img src="docs/screens.webp" alt="Напоминания после трёх сообщений, список всех дел и сработавшее напоминание" width="100%">

<a id="start"></a>

## <a><img src="docs/look/terminal.svg" width="34" alt="" align="absmiddle"></a>&nbsp; Запуск

<p align="center">
  <picture><source media="(prefers-color-scheme: light)" srcset="docs/look/terminal-light.svg"><img src="docs/look/terminal.svg" alt="Как склонировать репозиторий" width="100%"></picture>
</p>

Нужен Python 3.12 или новее и токен: откройте [@BotFather](https://t.me/BotFather), отправьте `/newbot` и придумайте имя.

```bash
git clone https://github.com/rnsnwk-afk/reminder-bot
cd reminder-bot
pip install -r requirements.txt
cp .env.example .env    # впишите сюда токен
python -m bot
```

Команды, описание и аватар бот поставит себе сам. Если описание или аватар у него уже есть, он их не тронет.

С Docker достаточно заполнить `.env` и выполнить `docker compose up -d`.

### Настройки

| В файле `.env` | По умолчанию | Что значит |
|---|---|---|
| `BOT_TOKEN` |  | Токен от [@BotFather](https://t.me/BotFather), обязательно |
| `TIMEZONE` | `Asia/Almaty` | Часовой пояс для новых людей. Каждый может сменить его в /settings |
| `DB_PATH` | `data/bot.db` | Где хранить базу |

## <a><img src="docs/look/plug.svg" width="34" alt="" align="absmiddle"></a>&nbsp; Как устроен

Python, [aiogram 3](https://docs.aiogram.dev) и SQLite, отдельный сервер базы не нужен. Разбор времени написан без нейросетей и сторонних библиотек: `bot/when.py`, больше ста фраз в тестах. Диалоги лежат в `bot/app.py`, общий каркас в `bot/kit.py`: база, повторы при сбоях связи, защита от частых нажатий.

Тесты разговаривают с ботом через `tests/fake.py`. Это Telegram понарошку: он хранит чаты в памяти и отказывает там же, где отказал бы настоящий. Токен и интернет для них не нужны.

```bash
python -m unittest discover -s tests -t .
```

Лицензия MIT.

<p align="center">
  <img src="docs/look/line.svg" alt="" width="100%">
</p>

<details>

<summary><strong>Статистика проекта</strong></summary>

<p align="center">
  <a href="https://github.com/rnsnwk-afk/reminder-bot/commits/main"><img src="https://img.shields.io/github/last-commit/rnsnwk-afk/reminder-bot?style=flat&amp;color=f0644a" alt="Последний коммит"></a>
  <a href="https://github.com/rnsnwk-afk/reminder-bot/stargazers"><img src="https://img.shields.io/github/stars/rnsnwk-afk/reminder-bot?style=flat&amp;color=f0644a" alt="Звёзды"></a>
  <a href="https://github.com/rnsnwk-afk/reminder-bot/forks"><img src="https://img.shields.io/github/forks/rnsnwk-afk/reminder-bot?style=flat&amp;color=f0644a" alt="Форки"></a>
  <a href="https://github.com/rnsnwk-afk/reminder-bot/issues"><img src="https://img.shields.io/github/issues/rnsnwk-afk/reminder-bot?style=flat&amp;color=f0644a" alt="Открытые задачи"></a>
  <a href="https://github.com/rnsnwk-afk/reminder-bot/"><img src="https://img.shields.io/github/repo-size/rnsnwk-afk/reminder-bot?style=flat&amp;color=f0644a" alt="Размер репозитория"></a>
</p>

<p align="center">
  <a href="https://github.com/rnsnwk-afk/reminder-bot/graphs/contributors"><picture><source media="(prefers-color-scheme: light)" srcset="docs/showcase/chart-light.svg"><img src="docs/showcase/chart.svg" alt="Языки и коммиты проекта" width="100%"></picture></a>
</p>

<p align="center">
  <a href="https://github.com/rnsnwk-afk/reminder-bot/commits/main/"><picture><source media="(prefers-color-scheme: light)" srcset="docs/showcase/events-light.svg"><img src="docs/showcase/events.svg" alt="Коммиты за 30 дней" width="100%"></picture></a>
</p>

<p align="center">
  <a href="https://github.com/rnsnwk-afk/reminder-bot/commits/main/"><picture><source media="(prefers-color-scheme: light)" srcset="docs/showcase/grid-light.svg"><img src="docs/showcase/grid.svg" alt="Календарь коммитов" width="100%"></picture></a>
</p>

<p align="center">
  <sub>Графики на 23.12.2026 · <a href="docs/showcase/">Галерея оформления</a></sub>
</p>

</details>

<a id="more"></a>

<h3 align="center">Другие боты</h3>

<p align="center">
  <a href="https://github.com/rnsnwk-afk/quiz-bot"><img src="docs/look/tile-quiz-bot.svg" alt="Викторина" width="114"></a>
  <a href="https://github.com/rnsnwk-afk/shopping-list-bot"><img src="docs/look/tile-shopping-list-bot.svg" alt="Список покупок" width="114"></a>
  <a href="https://github.com/rnsnwk-afk/habit-bot"><img src="docs/look/tile-habit-bot.svg" alt="Привычки" width="114"></a>
  <a href="https://github.com/rnsnwk-afk/anon-questions-bot"><img src="docs/look/tile-anon-questions-bot.svg" alt="Анонимные вопросы" width="114"></a>
  <a href="https://github.com/rnsnwk-afk/time-capsule-bot"><img src="docs/look/tile-time-capsule-bot.svg" alt="Капсула времени" width="114"></a>
  <a href="https://github.com/rnsnwk-afk/expense-bot"><img src="docs/look/tile-expense-bot.svg" alt="Расходы" width="114"></a>
  <a href="https://github.com/rnsnwk-afk/sticker-bot"><img src="docs/look/tile-sticker-bot.svg" alt="Стикер из фото" width="114"></a>
</p>

<p align="center">
  <a href="https://rnsnwk-afk.github.io/reminder-bot/">Страница проекта</a> &nbsp;·&nbsp; <a href="https://rnsnwk-afk.github.io/rnsnwk-afk/?category=everyday#catalog">Боты для жизни</a> &nbsp;·&nbsp; <a href="https://github.com/rnsnwk-afk/reminder-bot/discussions">Обсуждения</a> &nbsp;·&nbsp; <a href="https://github.com/rnsnwk-afk/reminder-bot/releases/tag/showcase-2026.12">Скачать оформление</a>
</p>

<p align="center">
  <a href="https://github.com/rnsnwk-afk">Все проекты</a> · <a href="https://github.com/rnsnwk-afk/reminder-bot/issues">Сообщить об ошибке</a> · <a href="LICENSE">MIT</a>
</p>

<p align="center">
  <a href="#top"><picture><source media="(prefers-color-scheme: light)" srcset="docs/look/footer-light.svg"><img src="docs/look/footer.svg" alt="Наверх" width="100%"></picture></a>
</p>
