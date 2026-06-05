"""
Модуль работы с базой данных (aiosqlite / SQLite).
Содержит все асинхронные функции чтения и записи.
"""
import random
from datetime import datetime, timedelta
from typing import Optional

import aiosqlite

from config import DB_PATH

# ─── Константы игровой экономики ────────────────────────────────────────────

# Полная линейка видеокарт: ключ — имя модели, price — стоимость, income — доход/час
GPUS: dict[str, dict] = {
    "GTX 1060": {"price": 1_000,   "income": 10},
    "RTX 2060": {"price": 4_000,   "income": 50},
    "RTX 3070": {"price": 15_000,  "income": 250},
    "RTX 4080": {"price": 50_000,  "income": 1_200},
    "RTX 5090": {"price": 150_000, "income": 6_000},
}

STATION_PRICE = 50_000   # стоимость покупки одной станции
RAID_COST = 2_000        # стоимость совершения налёта
RAID_SUCCESS_CHANCE = 0.6  # 60 % на успех
RAID_BLOCK_HOURS = 1     # на сколько часов блокируется жертва


# ─── Инициализация таблиц ───────────────────────────────────────────────────

async def init_db() -> None:
    """Создаёт все таблицы при первом запуске бота."""
    async with aiosqlite.connect(DB_PATH) as db:
        # Игроки
        await db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id           BIGINT  PRIMARY KEY,
                username     TEXT,
                balance      INTEGER DEFAULT 0,
                last_collect TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        # Станции (стойки) в ангаре игрока
        await db.execute("""
            CREATE TABLE IF NOT EXISTS stations (
                id             INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id        BIGINT  NOT NULL,
                station_number INTEGER NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        """)
        # Слоты (5 штук на каждую станцию); card_model NULL — слот пуст
        await db.execute("""
            CREATE TABLE IF NOT EXISTS slots (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                station_id  INTEGER NOT NULL,
                slot_number INTEGER NOT NULL,
                card_model  TEXT,
                FOREIGN KEY (station_id) REFERENCES stations(id)
            )
        """)
        # Склад — купленные, но не установленные видеокарты
        await db.execute("""
            CREATE TABLE IF NOT EXISTS inventory (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id    BIGINT  NOT NULL,
                card_model TEXT    NOT NULL,
                quantity   INTEGER DEFAULT 0,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        """)
        # Активные блокировки после налёта (один ряд на заблокированного пользователя)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS raid_blocks (
                user_id       BIGINT PRIMARY KEY,
                blocked_until TIMESTAMP NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        """)
        await db.commit()


# ─── Пользователи ───────────────────────────────────────────────────────────

async def get_or_create_user(user_id: int, username: str) -> dict:
    """Возвращает запись пользователя, создавая её при первом обращении."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute("SELECT * FROM users WHERE id = ?", (user_id,))
        user = await cursor.fetchone()
        if not user:
            now = datetime.now().isoformat()
            await db.execute(
                "INSERT INTO users (id, username, balance, last_collect) VALUES (?, ?, 0, ?)",
                (user_id, username, now),
            )
            await db.commit()
            cursor = await db.execute("SELECT * FROM users WHERE id = ?", (user_id,))
            user = await cursor.fetchone()
        elif username and user["username"] != username:
            # Обновляем ник, если пользователь его сменил
            await db.execute("UPDATE users SET username = ? WHERE id = ?", (username, user_id))
            await db.commit()
        return dict(user)


async def get_user(user_id: int) -> Optional[dict]:
    """Возвращает запись пользователя или None."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute("SELECT * FROM users WHERE id = ?", (user_id,))
        row = await cursor.fetchone()
        return dict(row) if row else None


async def get_top_users(limit: int = 10) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT id, username, balance FROM users ORDER BY balance DESC LIMIT ?", (limit,)
        )
        return [dict(r) for r in await cursor.fetchall()]


# ─── Станции и слоты ────────────────────────────────────────────────────────

async def get_stations(user_id: int) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT * FROM stations WHERE user_id = ? ORDER BY station_number", (user_id,)
        )
        return [dict(r) for r in await cursor.fetchall()]


async def get_slots(station_id: int) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT * FROM slots WHERE station_id = ? ORDER BY slot_number", (station_id,)
        )
        return [dict(r) for r in await cursor.fetchall()]


async def buy_station(user_id: int) -> tuple[bool, str]:
    """Покупает новую станцию, создаёт 5 пустых слотов, списывает баланс."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute("SELECT balance FROM users WHERE id = ?", (user_id,))
        row = await cursor.fetchone()
        if not row:
            return False, "Пользователь не найден."
        if row["balance"] < STATION_PRICE:
            return False, f"Недостаточно монет. Нужно {STATION_PRICE:,}, у вас {row['balance']:,}."

        cursor = await db.execute(
            "SELECT COUNT(*) as cnt FROM stations WHERE user_id = ?", (user_id,)
        )
        cnt = (await cursor.fetchone())["cnt"]
        next_num = cnt + 1

        cursor = await db.execute(
            "INSERT INTO stations (user_id, station_number) VALUES (?, ?)", (user_id, next_num)
        )
        station_id = cursor.lastrowid

        for i in range(1, 6):
            await db.execute(
                "INSERT INTO slots (station_id, slot_number, card_model) VALUES (?, ?, NULL)",
                (station_id, i),
            )

        await db.execute(
            "UPDATE users SET balance = balance - ? WHERE id = ?", (STATION_PRICE, user_id)
        )
        await db.commit()
        return True, f"✅ Станция #{next_num} куплена!"


# ─── Доход и сбор прибыли ───────────────────────────────────────────────────

async def get_hourly_income(user_id: int) -> int:
    """Суммарный доход в час со всех установленных карт."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            """
            SELECT sl.card_model
            FROM stations st
            JOIN slots sl ON sl.station_id = st.id
            WHERE st.user_id = ? AND sl.card_model IS NOT NULL
            """,
            (user_id,),
        )
        rows = await cursor.fetchall()
        return sum(GPUS[r["card_model"]]["income"] for r in rows)


async def collect_income(user_id: int) -> tuple[int, Optional[str]]:
    """
    Начисляет накопленный доход на баланс.
    Возвращает (сумма, None) при успехе или (0, сообщение_об_ошибке) при блокировке.
    """
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        now = datetime.now()

        # Проверяем активную блокировку от налёта
        cursor = await db.execute(
            "SELECT blocked_until FROM raid_blocks WHERE user_id = ?", (user_id,)
        )
        block_row = await cursor.fetchone()
        if block_row:
            blocked_until = datetime.fromisoformat(block_row["blocked_until"])
            if blocked_until > now:
                mins = int((blocked_until - now).total_seconds() / 60)
                return 0, f"⚡ Вырублен свет! Подождите ещё {mins} мин."
            else:
                # Блокировка истекла — сдвигаем last_collect к моменту её окончания,
                # чтобы «заблокированный» час не засчитывался.
                await db.execute(
                    "UPDATE users SET last_collect = ? WHERE id = ?",
                    (block_row["blocked_until"], user_id),
                )
                await db.execute("DELETE FROM raid_blocks WHERE user_id = ?", (user_id,))
                await db.commit()

        cursor = await db.execute(
            "SELECT last_collect FROM users WHERE id = ?", (user_id,)
        )
        user = await cursor.fetchone()
        if not user:
            return 0, None

        last_collect = datetime.fromisoformat(user["last_collect"])
        hours = max(0.0, (now - last_collect).total_seconds() / 3600)

        cursor = await db.execute(
            """
            SELECT sl.card_model
            FROM stations st
            JOIN slots sl ON sl.station_id = st.id
            WHERE st.user_id = ? AND sl.card_model IS NOT NULL
            """,
            (user_id,),
        )
        cards = await cursor.fetchall()
        hourly = sum(GPUS[r["card_model"]]["income"] for r in cards)
        income = int(hourly * hours)

        await db.execute(
            "UPDATE users SET balance = balance + ?, last_collect = ? WHERE id = ?",
            (income, now.isoformat(), user_id),
        )
        await db.commit()
        return income, None


# ─── Магазин и склад ────────────────────────────────────────────────────────

async def buy_card(user_id: int, card_model: str) -> tuple[bool, str]:
    """Покупает карту и кладёт её на склад игрока."""
    if card_model not in GPUS:
        return False, "Неизвестная модель карты."
    price = GPUS[card_model]["price"]

    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute("SELECT balance FROM users WHERE id = ?", (user_id,))
        row = await cursor.fetchone()
        if not row:
            return False, "Пользователь не найден."
        if row["balance"] < price:
            return False, f"Недостаточно монет. Нужно {price:,}, у вас {row['balance']:,}."

        await db.execute(
            "UPDATE users SET balance = balance - ? WHERE id = ?", (price, user_id)
        )

        cursor = await db.execute(
            "SELECT id FROM inventory WHERE user_id = ? AND card_model = ?",
            (user_id, card_model),
        )
        inv = await cursor.fetchone()
        if inv:
            await db.execute(
                "UPDATE inventory SET quantity = quantity + 1 WHERE id = ?", (inv["id"],)
            )
        else:
            await db.execute(
                "INSERT INTO inventory (user_id, card_model, quantity) VALUES (?, ?, 1)",
                (user_id, card_model),
            )
        await db.commit()
        return True, f"✅ {card_model} куплена и добавлена на склад!"


async def get_inventory(user_id: int) -> list[dict]:
    """Возвращает список карт на складе (только те, где quantity > 0)."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT card_model, quantity FROM inventory WHERE user_id = ? AND quantity > 0 ORDER BY rowid",
            (user_id,),
        )
        return [dict(r) for r in await cursor.fetchall()]


async def install_card(
    user_id: int, station_id: int, slot_number: int, card_model: str
) -> tuple[bool, str]:
    """Устанавливает карту со склада в указанный слот."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row

        cursor = await db.execute(
            "SELECT id FROM stations WHERE id = ? AND user_id = ?", (station_id, user_id)
        )
        if not await cursor.fetchone():
            return False, "Станция не найдена или не принадлежит вам."

        cursor = await db.execute(
            "SELECT card_model FROM slots WHERE station_id = ? AND slot_number = ?",
            (station_id, slot_number),
        )
        slot = await cursor.fetchone()
        if not slot:
            return False, "Слот не найден."
        if slot["card_model"] is not None:
            return False, "Слот уже занят. Сначала снимите карту."

        cursor = await db.execute(
            "SELECT id, quantity FROM inventory WHERE user_id = ? AND card_model = ? AND quantity > 0",
            (user_id, card_model),
        )
        inv = await cursor.fetchone()
        if not inv:
            return False, "Карты нет на складе."

        await db.execute(
            "UPDATE slots SET card_model = ? WHERE station_id = ? AND slot_number = ?",
            (card_model, station_id, slot_number),
        )
        await db.execute(
            "UPDATE inventory SET quantity = quantity - 1 WHERE id = ?", (inv["id"],)
        )
        await db.commit()
        return True, f"✅ {card_model} установлена в слот {slot_number}!"


async def remove_card(
    user_id: int, station_id: int, slot_number: int
) -> tuple[bool, str]:
    """Снимает карту из слота и возвращает её на склад."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row

        cursor = await db.execute(
            "SELECT id FROM stations WHERE id = ? AND user_id = ?", (station_id, user_id)
        )
        if not await cursor.fetchone():
            return False, "Станция не найдена или не принадлежит вам."

        cursor = await db.execute(
            "SELECT card_model FROM slots WHERE station_id = ? AND slot_number = ?",
            (station_id, slot_number),
        )
        slot = await cursor.fetchone()
        if not slot or slot["card_model"] is None:
            return False, "Слот уже пустой."

        card_model = slot["card_model"]
        await db.execute(
            "UPDATE slots SET card_model = NULL WHERE station_id = ? AND slot_number = ?",
            (station_id, slot_number),
        )

        cursor = await db.execute(
            "SELECT id FROM inventory WHERE user_id = ? AND card_model = ?",
            (user_id, card_model),
        )
        inv = await cursor.fetchone()
        if inv:
            await db.execute(
                "UPDATE inventory SET quantity = quantity + 1 WHERE id = ?", (inv["id"],)
            )
        else:
            await db.execute(
                "INSERT INTO inventory (user_id, card_model, quantity) VALUES (?, ?, 1)",
                (user_id, card_model),
            )
        await db.commit()
        return True, f"✅ {card_model} снята и возвращена на склад."


# ─── Налёты (Raid) ──────────────────────────────────────────────────────────

async def get_other_users(user_id: int) -> list[dict]:
    """Список всех зарегистрированных игроков, кроме текущего."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT id, username FROM users WHERE id != ?", (user_id,)
        )
        return [dict(r) for r in await cursor.fetchall()]


async def perform_raid(attacker_id: int, target_id: int) -> tuple[bool, str]:
    """
    Выполняет налёт:
    - Всегда списывает RAID_COST с атакующего.
    - 60 %: сбрасывает накопленный доход жертвы + блокирует сбор на 1 час.
    - 40 %: атакующий просто теряет ставку.
    """
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row

        cursor = await db.execute("SELECT balance FROM users WHERE id = ?", (attacker_id,))
        attacker = await cursor.fetchone()
        if not attacker or attacker["balance"] < RAID_COST:
            bal = attacker["balance"] if attacker else 0
            return False, f"Недостаточно монет. Нужно {RAID_COST:,}, у вас {bal:,}."

        cursor = await db.execute("SELECT id FROM users WHERE id = ?", (target_id,))
        if not await cursor.fetchone():
            return False, "Цель не найдена."

        # Списываем стоимость налёта
        await db.execute(
            "UPDATE users SET balance = balance - ? WHERE id = ?", (RAID_COST, attacker_id)
        )

        now = datetime.now()

        if random.random() < RAID_SUCCESS_CHANCE:
            # Успех: обнуляем накопленный доход жертвы + ставим блок
            blocked_until = (now + timedelta(hours=RAID_BLOCK_HOURS)).isoformat()
            await db.execute(
                "UPDATE users SET last_collect = ? WHERE id = ?",
                (now.isoformat(), target_id),
            )
            await db.execute(
                "INSERT OR REPLACE INTO raid_blocks (user_id, blocked_until) VALUES (?, ?)",
                (target_id, blocked_until),
            )
            await db.commit()
            return True, "✅ Успех! Вы вырубили свет у жертвы на 1 час! Её доход сгорел."
        else:
            await db.commit()
            return False, f"❌ Провал! Вы потеряли {RAID_COST:,} монет."
