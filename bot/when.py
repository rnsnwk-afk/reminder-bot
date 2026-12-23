"""Понимает время, написанное обычными словами.

    understand("завтра в 9 позвонить маме", now)  →  24 декабря 09:00, «Позвонить маме»
    understand("по будням в 7:30 зарядка", now)   →  завтра 07:30 и дальше каждый будний день
"""
from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from bot.clock import MONTHS, say_date
from bot.words import plural, upper_first

ONES = {
    "ноль": 0, "один": 1, "одну": 1, "одна": 1, "одного": 1, "два": 2, "две": 2, "три": 3, "четыре": 4, "пять": 5, "шесть": 6,
    "семь": 7, "восемь": 8, "девять": 9, "десять": 10, "одиннадцать": 11, "двенадцать": 12, "тринадцать": 13, "четырнадцать": 14,
    "пятнадцать": 15, "шестнадцать": 16, "семнадцать": 17, "восемнадцать": 18, "девятнадцать": 19,
}
BEFORE = {"пяти": 5, "десяти": 10, "четверти": 15, "пятнадцати": 15, "двадцати": 20, "двадцати пяти": 25}
TENS = {"двадцать": 20, "тридцать": 30, "сорок": 40, "пятьдесят": 50}
NTH = {
    "первого": 1, "второго": 2, "третьего": 3, "четвертого": 4, "пятого": 5, "шестого": 6, "седьмого": 7, "восьмого": 8,
    "девятого": 9, "десятого": 10, "одиннадцатого": 11, "двенадцатого": 12, "тринадцатого": 13, "четырнадцатого": 14,
    "пятнадцатого": 15, "шестнадцатого": 16, "семнадцатого": 17, "восемнадцатого": 18, "девятнадцатого": 19,
    "двадцатого": 20, "тридцатого": 30,
}
MONTH = {"янв": 1, "фев": 2, "мар": 3, "апр": 4, "мая": 5, "май": 5, "июн": 6, "июл": 7, "авг": 8, "сен": 9, "окт": 10, "ноя": 11, "дек": 12}
DAYS = ("понедельник", "вторник", "сред", "четверг", "пятниц", "суббот", "воскресен")
SHORT_DAYS = ("пн", "вт", "ср", "чт", "пт", "сб", "вс")
BY_DAYS = ("понедельникам", "вторникам", "средам", "четвергам", "пятницам", "субботам", "воскресеньям")

# кусочки выражений
_words = lambda names: "|".join(sorted(names, key=len, reverse=True))  # noqa: E731
N = rf"(?:\d{{1,4}}|(?:{_words(TENS)})(?:\s+(?:{_words(ONES)}))?|{_words(ONES)})"
UNIT = (
    r"(?:секунд[уы]?|сек|минут[уы]?|минуточ\w+|мин|час(?:а|ов|ик|ика|иков)?|ч|день|дня|дней|сутки|суток|недел[юяиь]|недельк\w+"
    r"|месяц(?:а|ев)?|год(?:а|ик)?|лет)"
)
FULL_DAY = (
    r"(?:понедельник(?:ам|а|у)?|вторник(?:ам|а|у)?|сред(?:ам|а|у|ы)|четверг(?:ам|а|у)?|пятниц(?:ам|а|у|ы)"
    r"|суббот(?:ам|а|у|ы)|воскресень(?:ям|е|я|ю))"
)
DAY = rf"(?:{FULL_DAY}|{'|'.join(SHORT_DAYS)})"
DAY_LIST = rf"{DAY}(?:(?:\s*,\s*|\s+и\s+|\s+)(?:(?:по|в|во|каждую|каждый|каждое)\s+)?{DAY}\b)*"
MONTH_WORD = r"(?:янв(?:аря)?|фев(?:раля)?|мар(?:та)?|апр(?:еля)?|мая|июн[яь]?|июл[яь]?|авг(?:уста)?|сент?(?:ября)?|окт(?:ября)?|нояб?(?:ря)?|дек(?:абря)?)"
PART = r"(?:\s+(утра|дня|вечера|ночи))"
NTH_WORD = rf"(?:(?:двадцать|тридцать)\s+)?(?:{_words(NTH)})"
NOT_TIME = (
    r"(?!\s*(?:%|(?:раза?|км|кг|руб\w*|тенге|тг|процент\w*|экземпляр\w*|класс[ае]?|лет|года?|квартир[уые]?|кабинет[ае]?|дом[ае]?|этаж[ае]?"
    r"|банк[аи]|магазин(?:а|ов|ах)|школ[уые]?|мест[ао]?х?|человек\w*|групп[уые]?|вариант\w*|сторон[ыу]?|част[иейь]+|комнат[уые]?"
    r"|минут[уы]?|мин|дн[ея]й?|недел\w+|месяц\w*|числ\w+)\b))"
)


@dataclass(frozen=True)
class Repeat:
    """Правило повтора. kind: minutes, days, week, month или year."""

    kind: str
    step: int = 1
    days: tuple[int, ...] = ()  # дни недели, понедельник — 0
    day: int = 0  # число месяца; 31 значит последний день
    month: int = 0
    window: tuple[str, str] | None = None  # «с 9 до 21» для частых повторов


@dataclass
class Plan:
    """Что удалось понять из фразы."""

    text: str = ""
    at: datetime | None = None
    repeat: Repeat | None = None
    fixed: bool = True  # привязано к часам на стене; «через 20 минут» — нет
    note: str = ""  # что пришлось додумать
    other: datetime | None = None  # второе возможное время
    day: date | None = None  # день известен, а время нет
    problem: str = ""  # почему так нельзя


class Mistake(Exception):
    """Дату поняли, но напомнить в это время не выйдет."""


def number(text: str) -> int:
    return int(text) if text.isdigit() else sum(ONES.get(w, TENS.get(w, 0)) for w in text.split())


def nth(text: str) -> int:
    return sum(NTH.get(w, TENS.get(w, 0)) for w in text.split())


def weekday(text: str) -> int:
    return SHORT_DAYS.index(text) if text in SHORT_DAYS else next(i for i, stem in enumerate(DAYS) if text.startswith(stem))


def unit(text: str) -> str:
    for stem, code in (("сек", "s"), ("мин", "m"), ("ч", "h"), ("д", "d"), ("сут", "d"), ("нед", "w"), ("мес", "M"), ("год", "y"), ("лет", "y")):
        if text.startswith(stem):
            return code
    raise ValueError(text)


def last_day(year: int, month: int) -> int:
    return calendar.monthrange(year, month)[1]


def add_months(day: date, months: int, wish: int = 0) -> date:
    """Сдвиг на месяцы. 31 января + 1 месяц = последний день февраля."""
    index = day.year * 12 + day.month - 1 + months
    year, month = index // 12, index % 12 + 1
    return date(year, month, min(wish or day.day, last_day(year, month)))


class Phrase:
    """Фраза, из которой по очереди вынимаются понятые куски."""

    def __init__(self, text: str) -> None:
        self.source = text
        low = "".join(c.lower() if len(c.lower()) == 1 else c for c in text).replace("ё", "е")
        self.low = low
        self.taken: list[tuple[int, int]] = []

    def search(self, pattern: str) -> re.Match | None:
        return re.search(pattern, self.low)

    def every(self, pattern: str) -> list[re.Match]:
        return list(re.finditer(pattern, self.low))

    def take(self, m: re.Match) -> re.Match:
        start, end = m.span()
        self.low = self.low[:start] + "\0" * (end - start) + self.low[end:]
        self.taken.append((start, end))
        return m

    def grab(self, pattern: str) -> re.Match | None:
        m = self.search(pattern)
        return self.take(m) if m else None

    def near(self, m: re.Match) -> bool:
        """Стоит ли кусок рядом с уже понятым: «завтра в 9»"""
        gap = lambda a, b: not self.source[a:b].strip(" ,")  # noqa: E731
        return any((end <= m.start() and gap(end, m.start())) or (m.end() <= start and gap(m.end(), start)) for start, end in self.taken)

    def rest(self) -> str:
        """То, что осталось: сам текст напоминания."""
        text = "".join("\0" if any(a <= i < b for a, b in self.taken) else c for i, c in enumerate(self.source))
        text = re.sub(r"[ \t]*\0+[ \t]*(?=[,.;:!?])", "", text)
        text = re.sub(r"[ \t]*\0+[ \t]*", " ", text)
        text = re.sub(r"[ \t]+", " ", text).strip(" \n\t,;:-–—")
        text = re.sub(
            r"(?i)^(?:пожалуйста,?\s+)?(?:напомни(?:ть|те)?|напоминай(?:те)?|поставь(?:те)?\s+напоминание|не\s+забыть|не\s+забудь)\b"
            r"(?:\s+мне\b)?(?:,?\s+пожалуйста\b)?[\s,:]*(?:(?:о\s+том,?\s+)?что(?:бы)?\s+)?", "", text,
        ).strip(" ,;:-–—")
        text = re.sub(r"(?<=[^.])\.$", "", text)
        return upper_first(text)


# ---------- повторы ----------
def find_repeat(p: Phrase) -> tuple[Repeat | None, str]:
    """Правило повтора и часть дня из него: «каждое утро» → (каждый день, «утра»)"""
    if m := p.grab(r"\b(?:каждые|раз\s+в)\s+(полчаса|пол\s+часа|полтора\s+часа|полгода)\b"):
        return (Repeat("month", step=6) if "год" in m[1] else Repeat("minutes", step=90 if "полтора" in m[1] else 30)), ""
    if m := p.grab(rf"\b(?:кажд(?:ые|ый|ую)|раз\s+в)\s+(?:({N})\s*)?(минут[уы]?|мин|час(?:а|ов)?)\b"):
        return repeat_by(number(m[1]) if m[1] else 1, unit(m[2])), ""
    if m := p.grab(
        r"\b(?:каждого\s+(\d{1,2})(?:-?го)?(?:\s+числа)?|каждое\s+(\d{1,2})(?:-?е)?\s+число"
        r"|(\d{1,2})(?:-?го)?(?:\s+числа)?\s+каждого\s+месяца)\b"
    ):
        day = int(next(g for g in m.groups() if g))
        if not 1 <= day <= 31:
            raise Mistake(f"В месяце нет {day} числа")
        return Repeat("month", day=day), ""
    if p.grab(r"\b(?:в\s+)?(?:последний\s+день|конце)\s+каждого\s+месяца\b") or p.grab(r"\bкаждый\s+последний\s+день\s+месяца\b"):
        return Repeat("month", day=31), ""
    if p.grab(
        r"\b(?:по\s+(?:будням|будним(?:\s+дням)?|рабочим(?:\s+дням)?)|в\s+(?:будни|рабочие\s+дни)"
        r"|кажд(?:ый|ые)\s+(?:будний|будние|рабочий|рабочие)\s+д(?:ень|ни))\b"
    ):
        return Repeat("week", days=(0, 1, 2, 3, 4)), ""
    if p.grab(r"\b(?:по\s+выходным(?:\s+дням)?|кажды[ей]\s+выходны[ей])\b"):
        return Repeat("week", days=(5, 6)), ""
    if m := p.grab(rf"\b(?:по\s+|с\s+)?({'|'.join(SHORT_DAYS)})\s*[-–—]\s*({'|'.join(SHORT_DAYS)})\b"):
        first, last = weekday(m[1]), weekday(m[2])
        return Repeat("week", days=tuple(sorted((first + i) % 7 for i in range((last - first) % 7 + 1)))), ""
    if m := p.grab(rf"\b(?:кажд(?:ый|ую|ое|ые)|по)\s+({DAY_LIST})\b"):
        return Repeat("week", days=tuple(sorted({weekday(x) for x in re.findall(rf"\b{DAY}\b", m[1])}))), ""
    if m := p.grab(r"\b(?:кажд(?:ый|ое|ую)\s+(день|утро|вечер|ночь)|(ежедневно)|по\s+(утрам|вечерам|ночам))\b"):
        word = m[1] or m[3] or ""
        return Repeat("days"), "утра" if word.startswith("утр") else "вечера" if word.startswith("вечер") else "ночи" if word.startswith("ноч") else ""
    if m := p.grab(rf"\b(?:кажд(?:ые|ый|ую|ое)|раз\s+в)\s+(?:({N})\s*)?({UNIT})\b"):
        step, code = number(m[1]) if m[1] else 1, unit(m[2])
        return repeat_by(step, code), ""
    if m := p.grab(r"\b(ежечасно|еженедельно|ежемесячно|ежегодно)\b"):
        return repeat_by(1, {"ежеч": "h", "ежен": "w", "ежем": "M", "ежег": "y"}[m[1][:4]]), ""
    return None, ""


def repeat_by(step: int, code: str) -> Repeat:
    if step < 1:
        raise Mistake("Шаг повтора должен быть больше нуля")
    if code == "s" or (code == "m" and step < 5):
        raise Mistake("Чаще чем раз в 5 минут напоминать не буду: чат превратится в кашу")
    if code in "mh":
        return Repeat("minutes", step=step * (60 if code == "h" else 1))
    return Repeat({"d": "days", "w": "days", "M": "month", "y": "year"}[code], step=step * (7 if code == "w" else 1))


# ---------- день ----------
def find_shift(p: Phrase, now: datetime) -> tuple[datetime | None, bool]:
    """«через 2 часа» → момент и признак, что время точное (не нужно добавлять «в 9»)"""
    if m := p.grab(r"\bчерез\s+пол\s?(часа|часика|года)\b"):
        return (datetime.combine(add_months(now.date(), 6), now.timetz()), False) if "год" in m[1] else (now + timedelta(minutes=30), True)
    m = p.grab(rf"\bчерез\s+(?:(полтор[аы]|пар[уы]|\d+[.,]\d+|{N})\s*)?({UNIT})\b(?:\s+(?:и\s+)?({N})\s*({UNIT})\b)?")
    if m:
        pairs = [(m[1], m[2]), (m[3], m[4])]
    elif m := p.grab(rf"\b({UNIT})\s+через\s+({N})\b"):
        pairs = [(m[2], m[1])]
    else:
        return None, False
    at, exact = now, True
    for amount, name in pairs:
        if not name:
            continue
        code = unit(name)
        if amount is None:
            value = 1.0
        elif amount.startswith("полтор"):
            value = 1.5
        elif amount.startswith("пар"):
            value = 2.0
        else:
            value = float(amount.replace(",", ".")) if re.search(r"[.,]", amount) else float(number(amount))
        if code in "smh":
            at += timedelta(seconds=value * {"s": 1, "m": 60, "h": 3600}[code])
        elif code in "dw":
            at, exact = at + timedelta(days=round(value * (7 if code == "w" else 1))), False
        else:
            months = round(value * (12 if code == "y" else 1))
            if months > 1200:
                raise Mistake("Дальше чем на 10 лет не загадываю")
            at, exact = datetime.combine(add_months(at.date(), months), at.timetz()), False
    return at, exact


def make_date(day: int, month: int, year: int | None, today: date) -> date:
    if not 1 <= month <= 12 or day < 1:
        raise Mistake("Такой даты нет")
    if day > last_day(year or 2028, month):
        raise Mistake(f"Такой даты нет: {MONTHS[month - 1]} заканчивается раньше")
    if year:
        return date(year, month, day)
    year = today.year
    while day > last_day(year, month) or date(year, month, day) < today:
        year += 1
    return date(year, month, day)


@dataclass
class Day:
    date: date
    same_weekday: bool = False  # «в среду», сказанное в среду
    today: bool = False
    number: int = 0  # число месяца, если назвали только его
    is_weekday: bool = False
    has_year: bool = False


def find_day(p: Phrase, now: datetime) -> Day | None:
    today = now.date()
    if m := p.grab(r"\b(\d{4})-(\d{2})-(\d{2})\b"):
        return Day(make_date(int(m[3]), int(m[2]), int(m[1]), today), has_year=True)
    if m := p.grab(rf"\b(?:на\s+|к\s+)?(\d{{1,2}}|{NTH_WORD})(?:-?го|-?е)?\s+({MONTH_WORD})\b\.?(?:\s+(\d{{4}})\b(?:\s*(?:года|г\b\.?))?)?"):
        day = int(m[1]) if m[1].isdigit() else nth(m[1])
        return Day(make_date(day, MONTH[m[2][:3]], int(m[3]) if m[3] else None, today), has_year=bool(m[3]))
    if m := p.grab(r"(?<![\d.:])(?:на\s+|к\s+)?(\d{1,2})[./](\d{1,2})[./](\d{4}|\d{2})\b"):
        year = int(m[3])
        return Day(make_date(int(m[1]), int(m[2]), year + 2000 if year < 100 else year, today), has_year=True)
    for m in p.every(r"(?<![\d.:])\b(\d{1,2})[./](\d{2})\b(?![.:]?\d)"):
        before = p.low[: m.start()].rstrip()
        looks_like_time = int(m[1]) < 24 and re.search(r"\b(?:в|к)$", before)
        if 1 <= int(m[2]) <= 12 and 1 <= int(m[1]) <= 31 and not looks_like_time:
            return Day(make_date(int(p.take(m)[1]), int(m[2]), None, today))
    if m := p.grab(r"\b(?:на\s+|к\s+)?(сегодня|завтра|послезавтра|вчера|позавчера)(?:шний\s+день)?\b"):
        if "вчера" in m[1]:
            raise Mistake("Это уже прошло. Напоминать умею только о будущем")
        return Day(today + timedelta(days=("сегодня", "завтра", "послезавтра").index(m[1])), today=m[1] == "сегодня")
    next_week = p.grab(r"\bна\s+(?:следующей|той)\s+неделе\b")
    if m := (
        p.grab(rf"\b(?:(?:в|во|на|к|ко)\s+)?(?:(следующ\w+|эт[уо]т?|ближайш\w+)\s+)?({FULL_DAY})\b")
        or p.grab(rf"\b(?:в|во|на)\s+()({'|'.join(SHORT_DAYS)})\b")
        or p.grab(rf"^\s*()({'|'.join(SHORT_DAYS)})\b")
    ):
        wanted = weekday(m[2])
        if next_week or (m[1] or "").startswith("следующ"):
            return Day(today + timedelta(days=7 - today.weekday() + wanted), is_weekday=True)
        ahead = (wanted - today.weekday()) % 7
        return Day(today + timedelta(days=ahead or 7), same_weekday=not ahead, is_weekday=True)
    if next_week:
        return Day(today + timedelta(days=7 - today.weekday()))
    if p.grab(r"\b(?:в|на)\s+(?:эти\s+)?выходны[ех]\b"):
        return Day(today + timedelta(days=(5 - today.weekday()) % 7 or 7))
    if p.grab(r"\b(?:в|на)\s+новый\s+год\b"):
        return Day(date(today.year + 1, 1, 1))
    if p.grab(r"\b(?:в\s+конце|в\s+последний\s+день)\s+месяца\b"):
        return Day(date(today.year, today.month, last_day(today.year, today.month)), number=31)
    next_month = p.grab(r"\b(?:в\s+)?следующ(?:ем|его)\s+месяц[еа]\b")
    if m := p.grab(rf"\b(?:на\s+|к\s+)?(\d{{1,2}}|{NTH_WORD})(?:(?:-?го|-?е)?\s+числ[ау]\b|-(?:го|е)\b)"):
        day = int(m[1]) if m[1].isdigit() else nth(m[1])
        if not 1 <= day <= 31:
            raise Mistake(f"В месяце нет {day} числа")
        found = add_months(today, 1, day) if next_month else date(today.year, today.month, min(day, last_day(today.year, today.month)))
        return Day(found if found >= today else add_months(today, 1, day), number=day)
    if next_month:
        return Day(add_months(today, 1, 1))
    return None


# ---------- время ----------
@dataclass
class Clock:
    hour: int
    minute: int
    next_day: bool = False  # полночь — это уже следующий день
    vague: bool = False  # «в 9» без уточнения, утра или вечера
    digits: bool = False  # «5:30», а не «в 5»: тут чаще имеют в виду ровно то, что написали


def by_part(hour: int, minute: int, part: str | None) -> Clock | None:
    if hour > 24 or minute > 59 or (hour == 24 and minute):
        return None
    if part == "утра":
        hour %= 12 if hour == 12 else 24
    elif part == "дня" and 1 <= hour <= 7:
        hour += 12
    elif part == "вечера":
        hour = 24 if hour == 12 else hour + 12 if hour < 12 else hour
    elif part == "ночи":
        hour = 24 if hour in (0, 12) else hour + 12 if 8 <= hour < 12 else hour
    if hour == 24:
        return Clock(0, minute, next_day=True)
    return Clock(hour, minute, vague=not part and 1 <= hour <= 11)


def find_time(p: Phrase, part: str = "") -> Clock | None:
    has_part = re.search(r"\d\s*(?:час\w*\s+)?(?:утра|вечера)\b", p.low)
    hint = None if has_part else p.grab(
        r"\b(?:(рано|поздно)\s+)?(?:(?:с\s+)?(утра)|(?:к\s+)?(утру)|(утром|утречком|днем|вечером|вечерком|ночью)"
        r"|(?:под|к|на|в|ближе\s+к)\s+(вечеру?|ночь)|(?:в|на|до|после|перед|к)\s+(обеда?|обедом|обеду))\b"
    )
    word = next((g for g in hint.groups()[1:] if g), "") if hint else ""
    stem = "утра" if word.startswith("утр") else "вечера" if word.startswith("вечер") else "ночи" if word.startswith("ноч") else "дня" if word else part
    found: list[tuple[float, int, re.Match, Clock]] = []

    def offer(score: float, m: re.Match, hour: int, minute: int, own: str | None) -> None:
        clock = by_part(hour, minute, own or (stem if hour <= 12 else None) or None)
        if clock:
            clock.digits = bool(re.search(r"\d[:.]\d", m[0]))
            clock.vague &= not re.search(r"\b0\d", m[0])  # «05:30» — точно утро
            edge = not p.source[: m.start()].strip(" ,") or not p.source[m.end() :].strip(" ,.!")
            found.append((score + 0.6 * p.near(m) + 0.5 * edge, m.start(), m, clock))

    hours = rf"(?:{N}|час)"
    hour_of = lambda text: 1 if text == "час" else number(text)  # noqa: E731
    for m in p.every(rf"(?<![\d.:])(?:\b(?:ровно\s+в|в|во|к|на|около|до)\s+)?\b([01]?\d|2[0-4])[:.]([0-5]\d)\b(?![.:]\d){PART}?"):
        offer(4, m, int(m[1]), int(m[2]), m[3])
    for m in p.every(rf"\b(?:в|к|на)\s+([01]?\d|2[0-4])-([0-5]\d)\b{PART}?"):
        offer(3, m, int(m[1]), int(m[2]), m[3])
    for m in p.every(rf"\b(?:(?:ровно\s+)?в|к|на|около)\s+(полдень|полночь|полудню|полуночи)\b"):
        offer(4, m, 12, 0, "ночи" if m[1].startswith("поло") or m[1] in ("полночь", "полуночи") else "дня")
    for m in p.every(rf"\b(?:в\s+|к\s+)?пол(?:овин[еу]\s+|\s*-?\s*)({_words(list(NTH)[:12])})\b{PART}?"):
        offer(4, m, (NTH[m[1]] - 1) or 12, 30, m[2])
    for m in p.every(rf"\b(?:в\s+)?без\s+({_words(BEFORE)}|\d{{1,2}})(?:\s+минут\w*)?\s+({hours})\b{PART}?"):
        before = BEFORE.get(m[1]) or int(m[1])
        if 1 <= before < 60:
            offer(4, m, (hour_of(m[2]) - 1) or 12, 60 - before, m[3])
    for m in p.every(rf"\b(?:(?:ровно\s+)?в|к|на|около)\s+({N})\s*(?:часов|часам|часа|час|ч)\b\.?(?:\s*({N})\s*(?:минут[уы]?|мин|м)\b\.?)?{PART}?"):
        offer(3, m, number(m[1]), number(m[2]) if m[2] else 0, m[3])
    for m in p.every(rf"\b(?:(?:ровно\s+)?в|к|на|около)\s+({N}){PART}"):
        offer(3, m, number(m[1]), 0, m[2])
    for m in p.every(rf"\b(?:в|к)\s+час\b(?!\s*пик){PART}?"):
        offer(3, m, 1, 0, m[1] or "дня")
    minutes = r"(?:ноль\s+(?:ноль|пять)|пятнадцать|двадцать(?:\s+пять)?|тридцать(?:\s+пять)?|сорок(?:\s+пять)?|пятьдесят(?:\s+пять)?|десять|пять)"
    for m in p.every(rf"\b(?:в|к)\s+(двадцать\s+(?:один|два|три)|{_words(ONES)}|двадцать)\s+({minutes}|[0-5]\d)\b{NOT_TIME}{PART}?"):
        offer(2.5, m, number(m[1]), number(m[2]), m[3])
    for m in p.every(rf"\b(?:в|к)\s+(\d{{1,2}})\s+([0-5]\d)\b(?!\d){NOT_TIME}{PART}?"):
        offer(2, m, int(m[1]), int(m[2]), m[3])
    for m in p.every(rf"\b(?:(?:ровно\s+)?в|к|около)\s+({N})\b(?![:.\-]\d){NOT_TIME}"):
        offer(1, m, number(m[1]), 0, None)
    if found:
        _, _, m, clock = max(found, key=lambda x: (x[0], x[1]))
        p.take(m)
        return clock
    if hint or part:
        early, late = bool(hint and hint[1] == "рано"), bool(hint and hint[1] == "поздно")
        if stem == "утра":
            return Clock(7 if early else -1, 0)  # -1: «утро» каждый настраивает сам
        return Clock({"вечера": 22 if late else 19, "ночи": 23}.get(stem, 13 if "обед" in word else 14), 0)
    return None


# ---------- всё вместе ----------
def understand(text: str, now: datetime, morning: time = time(9)) -> Plan:
    """now — местное время человека. morning — что он называет утром."""
    p = Phrase(text)
    try:
        plan = _understand(p, now, morning)
    except Mistake as e:
        return Plan(text=p.rest(), problem=str(e))
    if plan.at and plan.at > now + timedelta(days=3660):
        return Plan(text=plan.text, problem="Дальше чем на 10 лет не загадываю")
    return plan


def _understand(p: Phrase, now: datetime, morning: time) -> Plan:
    repeat, part = find_repeat(p)
    if repeat and repeat.kind == "minutes":
        return _often(p, now, repeat)
    shift, exact = (None, False) if repeat else find_shift(p, now)
    if shift and exact:
        return Plan(p.rest(), shift, fixed=False)
    day = Day(shift.date()) if shift else find_day(p, now)
    clock = find_time(p, part)
    note = ""
    if clock and clock.hour < 0:
        clock = Clock(morning.hour, morning.minute)
    if clock is None:
        if shift:
            return Plan(p.rest(), shift)
        if not day and not repeat:
            return Plan(p.rest())
        if day and day.today:
            return Plan(p.rest(), day=day.date)
        clock = Clock(morning.hour, morning.minute)
        if day and (day.date.month, day.date.day) == (1, 1) and "нов" in p.source.lower():
            clock = Clock(0, 0)
        note = f"Время не указано, поставил {clock.hour:02d}:{clock.minute:02d}"
    second = _second_hour(clock, p.source)
    moment = lambda d, hour=None: datetime.combine(  # noqa: E731
        d + timedelta(days=clock.next_day), time(clock.hour if hour is None else hour, clock.minute), tzinfo=now.tzinfo
    )
    if repeat:
        repeat = _merge(repeat, day)
        return Plan(p.rest(), _first(repeat, day, moment, now), repeat, note=note)
    other = None
    if day is None:
        today, tomorrow = moment(now.date()), moment(now.date() + timedelta(days=1))
        at = today if today > now else tomorrow
        if second is not None:
            option = moment(now.date(), second)
            if second < 12:  # днём «в 5» — это 17:00, а в два часа ночи — ближайшие пять утра
                at, other = (option, at) if option > now else (at, option + timedelta(days=1))
            elif today <= now < option:  # утро прошло, вечер впереди: «в 7» — это сегодня, «в 9» — скорее завтра
                at, other = (option, tomorrow) if clock.hour <= 8 else (tomorrow, option)
    else:
        at = moment(day.date)
        if second is not None and (second < 12 or clock.hour <= 7) and moment(day.date, second) > now:
            other = moment(day.date, second)
        if at <= now and day.date == now.date():
            if second is not None and moment(day.date, second) > now:
                at, other = moment(day.date, second), None
            elif clock.hour < 6 and day.today:  # «сегодня в 2 ночи» — это уже завтрашняя дата
                at = moment(day.date + timedelta(days=1))
        if at <= now:
            raise Mistake(f"{'Сегодня' if day.date == now.date() else say_date(day.date, now.date())} {clock.hour:02d}:{clock.minute:02d} уже прошло")
        if day.same_weekday and moment(now.date()) > now:
            other = moment(now.date())
    return Plan(p.rest(), at, note=note, other=other)


def _second_hour(clock: Clock, source: str) -> int | None:
    """«В 5» без уточнения — это 17:00, а не глубокая ночь. Возвращает второй возможный час, если он есть."""
    if not clock.vague:
        return None
    early = re.search(r"подъем|вста[тв]|просн|просып|разбу|будильник|рассвет|рыбалк", source.lower().replace("ё", "е"))
    if clock.hour <= (4 if clock.digits else 5) and not early:
        clock.hour += 12
        return clock.hour - 12 if clock.digits or clock.hour == 17 else None
    return clock.hour + 12


def _often(p: Phrase, now: datetime, repeat: Repeat) -> Plan:
    """«каждые 2 часа с 9 до 21 по будням»"""
    clock = r"(\d{1,2})(?:[:.](\d\d))?(?:\s*(?:часов|ч)\b)?"
    if m := p.grab(rf"\bс\s+{clock}\s+до\s+{clock}"):
        hours = [int(m[1]), int(m[3])]
        if max(hours) > 24 or hours[0] >= hours[1]:
            raise Mistake("Не понял промежуток. Пишите так: каждый час с 9 до 21")
        window = f"{hours[0]:02d}:{m[2] or '00'}", f"{hours[1]:02d}:{m[4] or '00'}" if hours[1] < 24 else "23:59"
        extra, _ = find_repeat(p)
        repeat = Repeat("minutes", repeat.step, days=extra.days if extra and extra.kind == "week" else (), window=window)
    return Plan(p.rest(), following(repeat, now, now), repeat, fixed=bool(repeat.window))


def _merge(repeat: Repeat, day: Day | None) -> Repeat:
    """«каждый месяц» + «15 числа», «каждый год» + «5 мая», «каждую неделю» + «в пятницу»"""
    if not day:
        return repeat
    if repeat.kind == "month" and not repeat.day:
        return Repeat("month", repeat.step, day=day.number or day.date.day)
    if repeat.kind == "year":
        return Repeat("year", repeat.step, day=day.date.day, month=day.date.month)
    if repeat.kind == "days" and repeat.step == 7 and day.is_weekday:
        return Repeat("week", days=(day.date.weekday(),))
    return repeat


def _first(repeat: Repeat, day: Day | None, moment, now: datetime) -> datetime:
    if day and repeat.kind in ("days", "month", "year") and moment(day.date) > now:
        return moment(day.date)
    today = moment(now.date())
    if repeat.kind == "week":
        return next(at for i in range(9) if (at := moment(now.date() + timedelta(days=i))) > now and _origin(at, today, now, i).weekday() in repeat.days)
    if repeat.kind == "month" and repeat.day:
        at = moment(add_months(now.date(), 0, repeat.day))
        return at if at > now else moment(add_months(now.date(), 1, repeat.day))
    if repeat.kind == "year" and repeat.month:
        return moment(make_date(repeat.day, repeat.month, None, now.date() + timedelta(days=1)))
    return today if today > now else moment(now.date() + timedelta(days=1))


def _origin(at: datetime, today: datetime, now: datetime, shift: int) -> date:
    """День, к которому относится напоминание: полночь пятницы наступает уже в субботу."""
    return now.date() + timedelta(days=shift)


def following(rule: Repeat, last: datetime, now: datetime) -> datetime:
    """Следующее срабатывание после last. Пропущенные, пока бот был выключен, не догоняются."""
    if rule.kind == "minutes":
        if not rule.window:
            passed = max(0, int((now - last).total_seconds() // (rule.step * 60)))
            return last + timedelta(minutes=rule.step * (passed + 1))
        start, end = (time.fromisoformat(x) for x in rule.window)
        for shift in range(9):
            day = now.date() + timedelta(days=shift)
            if rule.days and day.weekday() not in rule.days:
                continue
            at, stop = (datetime.combine(day, x, tzinfo=now.tzinfo) for x in (start, end))
            while at <= stop:
                if at > now:
                    return at
                at += timedelta(minutes=rule.step)
        raise ValueError(rule)
    at = last
    while at <= max(now, last):
        day = at.date()
        if rule.kind == "week":
            day += timedelta(days=1)
            while day.weekday() not in rule.days:
                day += timedelta(days=1)
        elif rule.kind == "days":
            day += timedelta(days=rule.step)
        elif rule.kind == "month":
            day = add_months(day, rule.step, rule.day or day.day)
        else:
            year = day.year + rule.step
            month = rule.month or day.month
            day = date(year, month, min(rule.day or day.day, last_day(year, month)))
        at = datetime.combine(day, at.time(), tzinfo=at.tzinfo)
    return at


def describe(rule: Repeat, at: datetime) -> str:
    """Правило словами: «по будням в 07:30»"""
    clock = f"в {at:%H:%M}"
    if rule.kind == "minutes":
        hours, rest = divmod(rule.step, 60)
        every = (
            ("каждый час" if hours == 1 else f"каждые {hours} {plural(hours, 'час', 'часа', 'часов')}") if not rest
            else f"каждые {rule.step} {plural(rule.step, 'минуту', 'минуты', 'минут')}"
        )
        window = f" с {rule.window[0]} до {rule.window[1]}" if rule.window else ""
        return every + window + (f", {_days(rule.days)}" if rule.days else "")
    if rule.kind == "week":
        return f"{_days(rule.days)} {clock}"
    if rule.kind == "days":
        if rule.step == 1:
            return f"каждый день {clock}"
        weeks, rest = divmod(rule.step, 7)
        if not rest:
            return f"{'каждую неделю' if weeks == 1 else f'раз в {weeks} ' + plural(weeks, 'неделю', 'недели', 'недель')} {clock}"
        return f"раз в {rule.step} {plural(rule.step, 'день', 'дня', 'дней')} {clock}"
    if rule.kind == "month":
        day = "в последний день" if rule.day == 31 else f"{rule.day or at.day}-го числа"
        every = "каждый месяц" if rule.step == 1 else f"раз в {rule.step} {plural(rule.step, 'месяц', 'месяца', 'месяцев')}"
        return f"{every} {day} {clock}"
    every = "каждый год" if rule.step == 1 else f"раз в {rule.step} {plural(rule.step, 'год', 'года', 'лет')}"
    return f"{every} {at.day} {MONTHS[at.month - 1]} {clock}"


def _days(days: tuple[int, ...]) -> str:
    if days == (0, 1, 2, 3, 4):
        return "по будням"
    if days == (5, 6):
        return "по выходным"
    names = [BY_DAYS[d] for d in days]
    return "по " + (", ".join(names[:-1]) + " и " + names[-1] if len(names) > 1 else names[0])
