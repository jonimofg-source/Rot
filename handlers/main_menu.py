"""
Роутер главного меню.
Обрабатывает команды /start и /my, а также кнопки:
  «Собрать прибыль», «Топ чата», «Назад».
"""
from aiogram import Router, F
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from database.db import (
    collect_income,
    get_hourly_income,
    get_or_create_user,
    get_slots,
    get_stations,
    get_top_users,
)
from keyboards.inline_kb import MainCB, back_to_main_kb, main_menu_kb

router = Router()


# ─── Вспомогательная функция сборки текста ──────────────────────────────────

def _slot_label(card_model: str | None) -> str:
    """Краткое отображение видеокарты в строке станции (убираем префикс GTX/RTX)."""
    if not card_model:
        return "░░░░"
    return card_model.replace("GTX ", "").replace("RTX ", "")


async def build_main_text(user_id: int, username: str) -> str:
    """Формирует текст главного меню с балансом, доходом и списком станций."""
    user = await get_or_create_user(user_id, username)
    stations = await get_stations(user_id)
    hourly = await get_hourly_income(user_id)

    lines = [
        f"⛏️ <b>Ангар</b>  |  @{username}",
        f"💰 Баланс: <b>{user['balance']:,}</b> монет",
        f"📈 Доход: <b>+{hourly:,} / час</b>",
        "",
    ]

    if stations:
        for st in stations:
            slots = await get_slots(st["id"])
            by_num = {s["slot_number"]: s for s in slots}
            parts = [_slot_label(by_num.get(i, {}).get("card_model")) for i in range(1, 6)]
            lines.append(f"Станция #{st['station_number']}: [ {' | '.join(parts)} ]")
    else:
        lines.append("🔴 Станций нет. Купите первую в 🔧 Управлении!")

    return "\n".join(lines)


# ─── Команды ────────────────────────────────────────────────────────────────

@router.message(Command("start", "my"))
async def cmd_start(message: Message) -> None:
    """Точка входа: создаёт пользователя при первом запуске, показывает меню."""
    username = message.from_user.username or f"id{message.from_user.id}"
    await get_or_create_user(message.from_user.id, username)
    text = await build_main_text(message.from_user.id, username)
    await message.answer(text, reply_markup=main_menu_kb(), parse_mode="HTML")


# ─── Колбэки главного меню ──────────────────────────────────────────────────

@router.callback_query(MainCB.filter(F.action == "back"))
async def cb_back(call: CallbackQuery) -> None:
    """Возврат из любого под-меню на главный экран."""
    username = call.from_user.username or f"id{call.from_user.id}"
    text = await build_main_text(call.from_user.id, username)
    try:
        await call.message.edit_text(text, reply_markup=main_menu_kb(), parse_mode="HTML")
    except TelegramBadRequest:
        pass  # Сообщение не изменилось — просто игнорируем
    await call.answer()


@router.callback_query(MainCB.filter(F.action == "collect"))
async def cb_collect(call: CallbackQuery) -> None:
    """
    Собирает накопленный пассивный доход.
    Использует F.data.as_() для демонстрации magic-фильтра:
    здесь фильтрация производится через CallbackData.filter(F.action == ...).
    """
    income, error = await collect_income(call.from_user.id)

    if error:
        await call.answer(error, show_alert=True)
    else:
        await call.answer(f"💰 Собрано {income:,} монет!", show_alert=True)

    # Обновляем экран после сбора (баланс мог измениться)
    username = call.from_user.username or f"id{call.from_user.id}"
    text = await build_main_text(call.from_user.id, username)
    try:
        await call.message.edit_text(text, reply_markup=main_menu_kb(), parse_mode="HTML")
    except TelegramBadRequest:
        pass


@router.callback_query(MainCB.filter(F.action == "top"))
async def cb_top(call: CallbackQuery) -> None:
    """Показывает топ-10 игроков по балансу."""
    users = await get_top_users(10)
    medals = ["🥇", "🥈", "🥉"]
    lines = ["🏆 <b>Топ майнеров чата</b>\n"]
    for i, u in enumerate(users):
        name = u.get("username") or f"id{u['id']}"
        medal = medals[i] if i < 3 else f"{i + 1}."
        lines.append(f"{medal} @{name} — {u['balance']:,} 💰")

    try:
        await call.message.edit_text(
            "\n".join(lines), reply_markup=back_to_main_kb(), parse_mode="HTML"
        )
    except TelegramBadRequest:
        pass
    await call.answer()
