"""
Роутер магазина.
Открывает магазин и обрабатывает покупку видеокарт.
Купленная карта добавляется на склад игрока.
"""
from aiogram import Router, F
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery

from database.db import buy_card, get_or_create_user
from keyboards.inline_kb import MainCB, ShopCB, shop_kb

router = Router()


def _shop_text(balance: int) -> str:
    return (
        "🛒 <b>Магазин видеокарт</b>\n"
        f"💰 Ваш баланс: <b>{balance:,}</b> монет\n\n"
        "Нажмите на карту, чтобы купить её и добавить на склад:"
    )


@router.callback_query(MainCB.filter(F.action == "shop"))
async def cb_open_shop(call: CallbackQuery) -> None:
    """Открывает экран магазина."""
    user = await get_or_create_user(call.from_user.id, call.from_user.username or "")
    try:
        await call.message.edit_text(
            _shop_text(user["balance"]), reply_markup=shop_kb(), parse_mode="HTML"
        )
    except TelegramBadRequest:
        pass
    await call.answer()


@router.callback_query(ShopCB.filter(F.action == "buy"))
async def cb_buy_card(call: CallbackQuery, callback_data: ShopCB) -> None:
    """
    Покупает одну видеокарту выбранной модели.
    callback_data.card_model — название модели (e.g. "RTX 4080"),
    передаётся через CallbackData-фабрику ShopCB.
    """
    success, msg = await buy_card(call.from_user.id, callback_data.card_model)
    await call.answer(msg, show_alert=True)

    # Всегда обновляем клавиатуру магазина (баланс мог измениться)
    user = await get_or_create_user(call.from_user.id, call.from_user.username or "")
    try:
        await call.message.edit_text(
            _shop_text(user["balance"]), reply_markup=shop_kb(), parse_mode="HTML"
        )
    except TelegramBadRequest:
        pass
