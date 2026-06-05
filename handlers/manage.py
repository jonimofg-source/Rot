"""
Роутер управления ангаром.
Экраны:
  1. Список станций (+ кнопка покупки новой).
  2. Детальный вид станции — 5 слотов.
  3. Выбор карты со склада для установки в пустой слот.
"""
from aiogram import Router, F
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery

from database.db import (
    buy_station,
    get_inventory,
    get_slots,
    get_stations,
    get_user,
    install_card,
    remove_card,
)
from keyboards.inline_kb import (
    InstallCB,
    MainCB,
    ManageCB,
    inventory_select_kb,
    manage_kb,
    station_detail_kb,
)

router = Router()


# ─── Вспомогательные функции ────────────────────────────────────────────────

async def _manage_text(user_id: int) -> str:
    user = await get_user(user_id)
    stations = await get_stations(user_id)
    balance = user["balance"] if user else 0
    return (
        f"🔧 <b>Управление ангаром</b>\n"
        f"💰 Баланс: <b>{balance:,}</b> монет\n"
        f"🖥️ Станций: <b>{len(stations)}</b>"
    )


async def _station_text(user_id: int, station_id: int) -> tuple[str, list] | None:
    """Возвращает (текст, слоты) для детального вида станции, или None если не найдена."""
    stations = await get_stations(user_id)
    station = next((s for s in stations if s["id"] == station_id), None)
    if not station:
        return None
    slots = await get_slots(station_id)
    occupied = sum(1 for s in slots if s["card_model"])
    text = (
        f"🖥️ <b>Станция #{station['station_number']}</b>\n"
        f"Занято слотов: {occupied} / 5\n\n"
        "Нажмите на слот, чтобы установить или снять видеокарту:"
    )
    return text, slots


# ─── Список станций ─────────────────────────────────────────────────────────

# Два варианта входа: из главного меню и кнопка «К станциям» внутри управления.
# Оба обработчика объединены через декораторы.
@router.callback_query(MainCB.filter(F.action == "manage"))
@router.callback_query(ManageCB.filter(F.action == "list"))
async def cb_manage_list(call: CallbackQuery) -> None:
    """Показывает список станций игрока."""
    stations = await get_stations(call.from_user.id)
    text = await _manage_text(call.from_user.id)
    try:
        await call.message.edit_text(text, reply_markup=manage_kb(stations), parse_mode="HTML")
    except TelegramBadRequest:
        pass
    await call.answer()


# ─── Покупка станции ────────────────────────────────────────────────────────

@router.callback_query(ManageCB.filter(F.action == "buy_station"))
async def cb_buy_station(call: CallbackQuery) -> None:
    """Покупает новую станцию и возвращается к списку."""
    success, msg = await buy_station(call.from_user.id)
    await call.answer(msg, show_alert=True)

    stations = await get_stations(call.from_user.id)
    text = await _manage_text(call.from_user.id)
    try:
        await call.message.edit_text(text, reply_markup=manage_kb(stations), parse_mode="HTML")
    except TelegramBadRequest:
        pass


# ─── Детальный вид станции ──────────────────────────────────────────────────

@router.callback_query(ManageCB.filter(F.action == "station"))
async def cb_station_detail(call: CallbackQuery, callback_data: ManageCB) -> None:
    """
    Открывает экран конкретной станции.
    callback_data.station_id передаётся через ManageCB-фабрику.
    """
    result = await _station_text(call.from_user.id, callback_data.station_id)
    if not result:
        await call.answer("Станция не найдена.", show_alert=True)
        return
    text, slots = result
    try:
        await call.message.edit_text(
            text,
            reply_markup=station_detail_kb(callback_data.station_id, slots),
            parse_mode="HTML",
        )
    except TelegramBadRequest:
        pass
    await call.answer()


# ─── Выбор карты для установки ──────────────────────────────────────────────

@router.callback_query(ManageCB.filter(F.action == "slot"))
async def cb_slot_open(call: CallbackQuery, callback_data: ManageCB) -> None:
    """
    Открывает список карт со склада для установки в пустой слот.
    Если склад пуст — показывает алерт с подсказкой.
    """
    inventory = await get_inventory(call.from_user.id)
    if not inventory:
        await call.answer(
            "🛒 Склад пуст! Сначала купите видеокарту в Магазине.", show_alert=True
        )
        return

    text = (
        f"🔧 <b>Слот {callback_data.slot_number}</b>\n\n"
        "Выберите видеокарту со склада для установки:"
    )
    try:
        await call.message.edit_text(
            text,
            reply_markup=inventory_select_kb(
                callback_data.station_id, callback_data.slot_number, inventory
            ),
            parse_mode="HTML",
        )
    except TelegramBadRequest:
        pass
    await call.answer()


# ─── Установка карты ────────────────────────────────────────────────────────

@router.callback_query(InstallCB.filter())
async def cb_install_card(call: CallbackQuery, callback_data: InstallCB) -> None:
    """
    Устанавливает выбранную карту в слот.
    InstallCB несёт station_id, slot_number и card_model.
    После установки возвращаемся к детальному виду станции.
    """
    success, msg = await install_card(
        call.from_user.id,
        callback_data.station_id,
        callback_data.slot_number,
        callback_data.card_model,
    )
    await call.answer(msg, show_alert=True)

    # Обновляем вид станции независимо от результата
    result = await _station_text(call.from_user.id, callback_data.station_id)
    if not result:
        return
    text, slots = result
    try:
        await call.message.edit_text(
            text,
            reply_markup=station_detail_kb(callback_data.station_id, slots),
            parse_mode="HTML",
        )
    except TelegramBadRequest:
        pass


# ─── Снятие карты ───────────────────────────────────────────────────────────

@router.callback_query(ManageCB.filter(F.action == "remove"))
async def cb_remove_card(call: CallbackQuery, callback_data: ManageCB) -> None:
    """Снимает карту из слота и возвращает на склад."""
    success, msg = await remove_card(
        call.from_user.id, callback_data.station_id, callback_data.slot_number
    )
    await call.answer(msg, show_alert=True)

    result = await _station_text(call.from_user.id, callback_data.station_id)
    if not result:
        return
    text, slots = result
    try:
        await call.message.edit_text(
            text,
            reply_markup=station_detail_kb(callback_data.station_id, slots),
            parse_mode="HTML",
        )
    except TelegramBadRequest:
        pass
