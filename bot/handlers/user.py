import logging
from html import escape

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import CallbackQuery, LinkPreviewOptions, Message

from ..config import Config
from ..db import Database
from ..keyboards import offer_kb, transfer_kb
from ..texts import GIFT_RE, render
from ..utils import get_text, is_admin

router = Router()
log = logging.getLogger(__name__)
alog = logging.getLogger("admin")

START_TEXT = (
    "👋 <b>Бот для предложений по NFT-подаркам</b>\n\n"
    "Бот отправляет предложение о покупке NFT-подарка с кнопками «Принять» и «Отклонить».\n\n"
    "<b>Команда:</b>\n<code>/fof &lt;ссылка на подарок&gt; &lt;цена&gt;</code>\n"
    "Пример: <code>/fof https://t.me/nft/Example 250</code>\n\n"
    "<b>Аргументы:</b>\n"
    "• ссылка — официальная ссылка вида https://t.me/nft/Название\n"
    "• цена — целое число от 1 до 10000\n\n"
    "<b>Кнопки:</b>\n"
    "• «Отклонить» — закрывает предложение\n"
    "• «Принять» — принимает предложение и показывает кнопку «Передать NFT»\n"
    "• «Передать NFT» — открывает официальную страницу подарка в Telegram. "
    "Все действия там вы подтверждаете сами."
)
ADMIN_TEXT = "\n\n🔐 <b>Администратору:</b> панель настроек сообщений и кнопок — /adm"


def user_ctx(u, gift_link="", amount=""):
    return {
        "user": u.full_name,
        "username": f"@{u.username}" if u.username else "нет username",
        "user_id": u.id,
        "gift_link": gift_link,
        "amount": amount,
    }


@router.message(CommandStart())
async def start(m: Message, db: Database, cfg: Config):
    text = START_TEXT
    if await is_admin(m.from_user.id, db, cfg):
        text += ADMIN_TEXT
    await m.answer(text, disable_web_page_preview=True)


@router.message(Command("fof"))
async def fof(m: Message, command: CommandObject, db: Database, cfg: Config):
    usage = "Формат: <code>/fof &lt;ссылка&gt; &lt;цена&gt;</code>\nПример: <code>/fof https://t.me/nft/Example 250</code>"
    parts = (command.args or "").split()
    if len(parts) != 2:
        return await m.answer("⚠️ Нужно ровно два аргумента.\n" + usage)
    link, raw_amount = parts
    if not GIFT_RE.match(link):
        return await m.answer("⚠️ Ссылка должна иметь вид https://t.me/nft/Название\n" + usage)
    if not raw_amount.isdigit() or not (1 <= int(raw_amount) <= 10000):
        return await m.answer("⚠️ Цена — целое число от 1 до 10000.\n" + usage)
    amount = int(raw_amount)

    oid = await db.create_offer(m.from_user.id, m.chat.id, link, amount)
    text = render(await get_text(db, "tpl_main"), user_ctx(m.from_user, link, amount))
    kb = offer_kb(oid, await get_text(db, "btn_decline"), await get_text(db, "btn_accept"), cfg.button_styles)
    preview = LinkPreviewOptions(url=link, prefer_large_media=True, show_above_text=False)
    try:
        sent = await m.answer(text, reply_markup=kb, link_preview_options=preview)
    except TelegramBadRequest as e:
        log.error("fof send failed: %s", e)
        if cfg.button_styles and "style" in str(e).lower():
            return await m.answer("⚠️ Сервер Telegram не принял цветные кнопки. Установите BUTTON_STYLES=0.")
        return await m.answer("⚠️ Не удалось отправить сообщение: шаблон содержит ошибку. Сообщите администратору.")
    except TelegramAPIError as e:
        log.error("fof api error: %s", e)
        return await m.answer("⚠️ Ошибка Telegram API, попробуйте позже.")
    await db.set_offer_message(oid, sent.message_id)


async def _load(cb: CallbackQuery, db: Database, oid: str):
    if not isinstance(cb.message, Message):
        await cb.answer("Сообщение недоступно", show_alert=True)
        return None
    offer = await db.get_offer(oid)
    if not offer:
        await cb.answer("Предложение не найдено", show_alert=True)
        return None
    if offer["owner_id"] != cb.from_user.id:
        await cb.answer("Это предложение вам не принадлежит", show_alert=True)
        return None
    return offer


async def _edit(msg: Message, text: str, kb, link: str | None = None):
    preview = LinkPreviewOptions(url=link, prefer_large_media=True, show_above_text=False) if link else None
    try:
        await msg.edit_text(text, reply_markup=kb, link_preview_options=preview)
    except TelegramBadRequest as e:
        if "not modified" not in str(e).lower():
            raise


@router.callback_query(F.data.startswith("o:d:"))
async def decline(cb: CallbackQuery, db: Database):
    oid = cb.data.split(":", 2)[2]
    offer = await _load(cb, db, oid)
    if not offer:
        return
    if not await db.transition(oid, "pending", "declined"):
        return await cb.answer("Предложение уже обработано", show_alert=True)
    text = render(await get_text(db, "tpl_declined"), user_ctx(cb.from_user, offer["gift_link"], offer["amount"]))
    try:
        await _edit(cb.message, text, None, offer["gift_link"])  # кнопки удалены
    except TelegramAPIError as e:
        log.error("decline edit failed: %s", e)
    await cb.answer()


@router.callback_query(F.data.startswith("o:a:"))
async def accept(cb: CallbackQuery, db: Database):
    oid = cb.data.split(":", 2)[2]
    offer = await _load(cb, db, oid)
    if not offer:
        return
    if not await db.transition(oid, "pending", "accepted"):
        return await cb.answer("Предложение уже обработано", show_alert=True)
    text = render(await get_text(db, "tpl_accepted"), user_ctx(cb.from_user, offer["gift_link"], offer["amount"]))
    kb = transfer_kb(await get_text(db, "btn_transfer"), offer["gift_link"])
    try:
        await _edit(cb.message, text, kb, offer["gift_link"])
    except TelegramAPIError as e:
        log.error("accept edit failed: %s", e)
    await cb.answer()


@router.callback_query(F.data == "noop")
async def noop(cb: CallbackQuery):
    await cb.answer("Это предпросмотр", show_alert=False)


# Не-админы, пытающиеся попасть в панель
@router.message(Command("adm"))
async def adm_denied(m: Message):
    alog.warning("DENIED /adm user=%s", m.from_user.id)
    await m.answer("⛔ Нет доступа.")


@router.callback_query(F.data.startswith("adm:"))
async def adm_cb_denied(cb: CallbackQuery):
    alog.warning("DENIED callback %s user=%s", cb.data, cb.from_user.id)
    await cb.answer("Нет доступа", show_alert=True)
