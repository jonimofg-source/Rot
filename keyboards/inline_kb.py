"""
Все CallbackData-схемы и фабрики инлайн-клавиатур.

Разделение ответственности:
  CallbackData  — описывают структуру данных, передаваемых при нажатии кнопки.
  *_kb()        — строят готовые InlineKeyboardMarkup для каждого экрана.
"""
from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from database.db import GPUS


# ═══════════════════════════════════════════════════════════════════════════════
# CallbackData-схемы
# Префиксы должны быть уникальными и короткими (влияют на длину callback_data).
# ═══════════════════════════════════════════════════════════════════════════════

class MainCB(CallbackData, prefix="m"):
    """Кнопки главного меню."""
    # action: back | collect | shop | manage | raid | top
    action: str


class ShopCB(CallbackData, prefix="sh"):
    """Магазин видеокарт."""
    # action: buy
    action: str
    card_model: str = ""   # название модели, e.g. "RTX 4080"


class ManageCB(CallbackData, prefix="mg"):
    """Управление ангаром — навигация по станциям и слотам."""
    # action: list | buy_station | station | slot | remove
    action: str
    station_id: int = 0
    slot_number: int = 0


class InstallCB(CallbackData, prefix="ins"):
    """Установка конкретной карты со склада в указанный слот."""
    station_id: int
    slot_number: int
    card_model: str        # e.g. "GTX 1060"


class RaidCB(CallbackData, prefix="rd"):
    """Меню налётов."""
    # action: attack
    action: str
    target_id: int = 0


# ═══════════════════════════════════════════════════════════════════════════════
# Вспомогательная кнопка «Главное меню»
# ═══════════════════════════════════════════════════════════════════════════════

def _add_back_to_main(builder: InlineKeyboardBuilder) -> None:
    builder.button(text="◀️ Главное меню", callback_data=MainCB(action="back"))


# ═══════════════════════════════════════════════════════════════════════════════
# Клавиатуры
# ═══════════════════════════════════════════════════════════════════════════════

def main_menu_kb() -> InlineKeyboardMarkup:
    """Клавиатура главного меню (/start, /my)."""
    b = InlineKeyboardBuilder()
    b.button(text="💰 Собрать прибыль",  callback_data=MainCB(action="collect"))
    b.button(text="🛒 Магазин",           callback_data=MainCB(action="shop"))
    b.button(text="🔧 Управление",        callback_data=MainCB(action="manage"))
    b.button(text="⚔️ Совершить Налёт", callback_data=MainCB(action="raid"))
    b.button(text="🏆 Топ чата",         callback_data=MainCB(action="top"))
    # Расстановка: 1 — 2 — 2
    b.adjust(1, 2, 2)
    return b.as_markup()


def back_to_main_kb() -> InlineKeyboardMarkup:
    b = InlineKeyboardBuilder()
    _add_back_to_main(b)
    return b.as_markup()


def shop_kb() -> InlineKeyboardMarkup:
    """Список видеокарт для покупки."""
    b = InlineKeyboardBuilder()
    for name, data in GPUS.items():
        b.button(
            text=f"{name}  —  {data['price']:,} 💰  |  +{data['income']}/ч",
            callback_data=ShopCB(action="buy", card_model=name),
        )
    _add_back_to_main(b)
    b.adjust(1)
    return b.as_markup()


def manage_kb(stations: list) -> InlineKeyboardMarkup:
    """Список станций + кнопка покупки новой."""
    b = InlineKeyboardBuilder()
    for st in stations:
        b.button(
            text=f"🖥️ Станция #{st['station_number']}",
            callback_data=ManageCB(action="station", station_id=st["id"]),
        )
    b.button(
        text="➕ Купить Станцию (50 000 💰)",
        callback_data=ManageCB(action="buy_station"),
    )
    _add_back_to_main(b)
    b.adjust(1)
    return b.as_markup()


def station_detail_kb(station_id: int, slots: list) -> InlineKeyboardMarkup:
    """
    Детальный вид станции: по кнопке на каждый слот.
    Занятый слот — кнопка «Снять»; пустой — «Поставить карту».
    """
    b = InlineKeyboardBuilder()
    for slot in sorted(slots, key=lambda s: s["slot_number"]):
        n = slot["slot_number"]
        if slot["card_model"]:
            b.button(
                text=f"🟢 Слот {n}: {slot['card_model']}  [Снять]",
                callback_data=ManageCB(action="remove", station_id=station_id, slot_number=n),
            )
        else:
            b.button(
                text=f"⬜ Слот {n}: пустой  [Поставить карту]",
                callback_data=ManageCB(action="slot", station_id=station_id, slot_number=n),
            )
    b.button(text="◀️ К станциям", callback_data=ManageCB(action="list"))
    b.adjust(1)
    return b.as_markup()


def inventory_select_kb(
    station_id: int, slot_number: int, inventory: list
) -> InlineKeyboardMarkup:
    """Выбор карты со склада для установки в конкретный слот."""
    b = InlineKeyboardBuilder()
    for item in inventory:
        b.button(
            text=f"{item['card_model']}  (x{item['quantity']})",
            callback_data=InstallCB(
                station_id=station_id,
                slot_number=slot_number,
                card_model=item["card_model"],
            ),
        )
    b.button(
        text="◀️ Назад к станции",
        callback_data=ManageCB(action="station", station_id=station_id),
    )
    b.adjust(1)
    return b.as_markup()


def raid_kb(users: list) -> InlineKeyboardMarkup:
    """Список доступных целей для налёта."""
    b = InlineKeyboardBuilder()
    for user in users:
        name = user.get("username") or f"id{user['id']}"
        b.button(
            text=f"⚡ Вырубить свет @{name}  (2 000 💰)",
            callback_data=RaidCB(action="attack", target_id=user["id"]),
        )
    _add_back_to_main(b)
    b.adjust(1)
    return b.as_markup()
