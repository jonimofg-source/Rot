"""
Роутер налётов (PvP-механика).
Позволяет атаковать других игроков: при успехе жертва теряет накопленный
доход и лишается возможности собирать прибыль на 1 час.
"""
from aiogram import Router, F
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery

from database.db import get_or_create_user, get_other_users, perform_raid, RAID_COST
from keyboards.inline_kb import MainCB, RaidCB, raid_kb

router = Router()


def _raid_text(balance: int) -> str:
    return (
        "⚔️ <b>Совершить Налёт</b>\n\n"
        f"💰 Ваш баланс: <b>{balance:,}</b> монет\n\n"
        f"Стоимость одного налёта: <b>{RAID_COST:,} 💰</b>\n"
        "🎯 Шанс успеха: <b>60%</b>  |  Провал: <b>40%</b>\n\n"
        "✅ <b>Успех:</b> доход жертвы сгорает, свет выключен на 1 час.\n"
        "❌ <b>Провал:</b> вы теряете ставку.\n\n"
        "Выберите цель:"
    )


@router.callback_query(MainCB.filter(F.action == "raid"))
async def cb_raid_menu(call: CallbackQuery) -> None:
    """Открывает список доступных целей для налёта."""
    users = await get_other_users(call.from_user.id)
    if not users:
        await call.answer(
            "😔 Других игроков пока нет. Поделитесь ботом, чтобы найти соперников!",
            show_alert=True,
        )
        return

    user = await get_or_create_user(call.from_user.id, call.from_user.username or "")
    try:
        await call.message.edit_text(
            _raid_text(user["balance"]), reply_markup=raid_kb(users), parse_mode="HTML"
        )
    except TelegramBadRequest:
        pass
    await call.answer()


@router.callback_query(RaidCB.filter(F.action == "attack"))
async def cb_raid_attack(call: CallbackQuery, callback_data: RaidCB) -> None:
    """
    Выполняет налёт на выбранного игрока.
    callback_data.target_id — Telegram ID жертвы, передаётся через RaidCB.
    """
    success, msg = await perform_raid(call.from_user.id, callback_data.target_id)
    await call.answer(msg, show_alert=True)

    # Обновляем экран: баланс и список целей могли измениться
    users = await get_other_users(call.from_user.id)
    user = await get_or_create_user(call.from_user.id, call.from_user.username or "")

    if not users:
        # Если другие игроки пропали — возвращаемся в главное меню
        from handlers.main_menu import build_main_text
        from keyboards.inline_kb import main_menu_kb

        username = call.from_user.username or f"id{call.from_user.id}"
        text = await build_main_text(call.from_user.id, username)
        try:
            await call.message.edit_text(text, reply_markup=main_menu_kb(), parse_mode="HTML")
        except TelegramBadRequest:
            pass
        return

    try:
        await call.message.edit_text(
            _raid_text(user["balance"]), reply_markup=raid_kb(users), parse_mode="HTML"
        )
    except TelegramBadRequest:
        pass
