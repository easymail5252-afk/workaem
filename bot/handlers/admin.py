import logging

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import BaseFilter, Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, LinkPreviewOptions, Message

from ..config import Config
from ..db import Database
from ..keyboards import admin_main_kb, offer_kb, simple_kb, transfer_kb
from ..texts import DEFAULTS, TITLES, VARIABLES, render, validate_button, validate_template
from ..utils import get_text, is_admin
from .user import user_ctx

alog = logging.getLogger("admin")
router = Router()

FORMATTING = {"bold", "italic", "underline", "strikethrough", "spoiler", "code", "pre",
              "text_link", "custom_emoji", "blockquote", "expandable_blockquote"}
SAMPLE_LINK = "https://t.me/nft/Example"


class IsAdmin(BaseFilter):
    async def __call__(self, event, db: Database, cfg: Config) -> bool:
        return await is_admin(event.from_user.id, db, cfg)


router.message.filter(IsAdmin())
router.callback_query.filter(IsAdmin())


class St(StatesGroup):
    wait_tpl = State()
    wait_btn = State()
    wait_admin = State()


MENU_TEXT = "🔐 <b>Админ-панель</b>\nВыберите, что настроить."


@router.message(Command("adm"))
async def adm(m: Message, state: FSMContext):
    await state.clear()
    if m.chat.type != "private":
        return await m.answer("Откройте /adm в личных сообщениях с ботом.")
    alog.info("OPEN panel admin=%s", m.from_user.id)
    await m.answer(MENU_TEXT, reply_markup=admin_main_kb())


@router.callback_query(F.data == "adm:main")
async def to_main(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    await cb.message.edit_text(MENU_TEXT, reply_markup=admin_main_kb())
    await cb.answer()


# ---------- редактирование ----------
@router.callback_query(F.data.startswith("adm:edit:"))
async def edit_start(cb: CallbackQuery, state: FSMContext, db: Database):
    key = cb.data.split(":", 2)[2]
    if key not in DEFAULTS:
        return await cb.answer("Неизвестный параметр", show_alert=True)
    is_btn = key.startswith("btn_")
    await state.set_state(St.wait_btn if is_btn else St.wait_tpl)
    await state.update_data(key=key)
    cur = await get_text(db, key)
    if is_btn:
        hint = "Отправьте новый текст кнопки (до 64 символов)."
    else:
        hint = (
            "Отправьте новый текст. Можно использовать форматирование Telegram (жирный, курсив, ссылки, "
            "премиум-эмодзи) или HTML-теги вручную: &lt;b&gt;, &lt;i&gt;, &lt;a href=\"...\"&gt;, "
            "&lt;tg-emoji emoji-id=\"ID\"&gt;🔥&lt;/tg-emoji&gt;.\n"
            "Переменные: " + ", ".join("<code>{" + v + "}</code>" for v in VARIABLES)
        )
    await cb.message.edit_text(
        f"✏️ <b>{TITLES[key].capitalize()}</b>\n\n{hint}\n\n<b>Сейчас:</b>\n<pre>{_esc(cur)}</pre>",
        reply_markup=simple_kb(("⬅️ Отмена", "adm:main")),
    )
    await cb.answer()


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _extract(m: Message) -> str:
    """Если админ использовал форматирование Telegram — берём html_text, иначе сырой текст (можно писать HTML руками)."""
    ents = m.entities or []
    if any(e.type in FORMATTING for e in ents):
        return m.html_text
    return m.text or ""


@router.message(St.wait_tpl, F.text)
async def edit_tpl(m: Message, state: FSMContext, db: Database):
    key = (await state.get_data())["key"]
    text = _extract(m)
    err = validate_template(text)
    if err:
        return await m.answer(f"⚠️ {_esc(err)}\nИсправьте и отправьте снова или нажмите «Отмена».",
                              reply_markup=simple_kb(("⬅️ Отмена", "adm:main")))
    # пробная отправка через Telegram — ловит то, что не видно локальной проверкой
    preview = LinkPreviewOptions(url=SAMPLE_LINK, prefer_large_media=True, show_above_text=False)
    try:
        probe = await m.answer(render(text, user_ctx(m.from_user, SAMPLE_LINK, 250)),
                               link_preview_options=preview)
        await probe.delete()
    except TelegramAPIError as e:
        return await m.answer(f"⚠️ Telegram не принял разметку: {_esc(str(e))}")
    await db.set_setting(key, text)
    await state.clear()
    alog.info("EDIT template key=%s admin=%s len=%s", key, m.from_user.id, len(text))
    await m.answer("✅ Сохранено.",
                   reply_markup=simple_kb(("👁 Предпросмотр", f"adm:pv:{key}"), ("⬅️ В меню", "adm:main")))


@router.message(St.wait_btn, F.text)
async def edit_btn(m: Message, state: FSMContext, db: Database):
    key = (await state.get_data())["key"]
    err = validate_button(m.text)
    if err:
        return await m.answer("⚠️ " + err)
    await db.set_setting(key, m.text.strip())
    await state.clear()
    alog.info("EDIT button key=%s admin=%s value=%r", key, m.from_user.id, m.text.strip())
    await m.answer("✅ Сохранено.",
                   reply_markup=simple_kb(("👁 Предпросмотр", "adm:preview"), ("⬅️ В меню", "adm:main")))


@router.message(St.wait_tpl)
@router.message(St.wait_btn)
@router.message(St.wait_admin)
async def not_text(m: Message):
    await m.answer("Нужно отправить текстовое сообщение.")


# ---------- предпросмотр ----------
async def _send_preview(m: Message, db: Database, cfg: Config, which: set):
    ctx = user_ctx(m.chat if False else m.from_user, SAMPLE_LINK, 250)
    preview = LinkPreviewOptions(url=SAMPLE_LINK, prefer_large_media=True, show_above_text=False)
    if "tpl_main" in which:
        await m.answer("<i>Основное сообщение:</i>")
        await m.answer(
            render(await get_text(db, "tpl_main"), ctx),
            reply_markup=offer_kb("x", await get_text(db, "btn_decline"),
                                  await get_text(db, "btn_accept"), cfg.button_styles, preview=True),
            link_preview_options=preview)
    if "tpl_declined" in which:
        await m.answer("<i>После отклонения:</i>")
        await m.answer(render(await get_text(db, "tpl_declined"), ctx), link_preview_options=preview)
    if "tpl_accepted" in which:
        await m.answer("<i>После принятия:</i>")
        await m.answer(render(await get_text(db, "tpl_accepted"), ctx),
                       reply_markup=transfer_kb(await get_text(db, "btn_transfer"), SAMPLE_LINK),
                       link_preview_options=preview)


@router.callback_query(F.data == "adm:preview")
async def preview_all(cb: CallbackQuery, db: Database, cfg: Config):
    await cb.answer()
    try:
        await _send_preview(cb.message, db, cfg, {"tpl_main", "tpl_declined", "tpl_accepted"})
    except TelegramAPIError as e:
        await cb.message.answer(f"⚠️ Ошибка предпросмотра: {_esc(str(e))}")
    await cb.message.answer("Готово.", reply_markup=simple_kb(("⬅️ В меню", "adm:main")))


@router.callback_query(F.data.startswith("adm:pv:"))
async def preview_one(cb: CallbackQuery, db: Database, cfg: Config):
    key = cb.data.split(":", 2)[2]
    await cb.answer()
    try:
        await _send_preview(cb.message, db, cfg, {key})
    except TelegramAPIError as e:
        await cb.message.answer(f"⚠️ Ошибка предпросмотра: {_esc(str(e))}")


# ---------- сброс ----------
@router.callback_query(F.data == "adm:reset")
async def reset_ask(cb: CallbackQuery):
    await cb.message.edit_text(
        "♻️ Сбросить все шаблоны и тексты кнопок к значениям по умолчанию?",
        reply_markup=simple_kb(("Да, сбросить", "adm:reset_ok"), ("⬅️ Отмена", "adm:main")))
    await cb.answer()


@router.callback_query(F.data == "adm:reset_ok")
async def reset_ok(cb: CallbackQuery, db: Database):
    await db.reset_settings(list(DEFAULTS))
    alog.info("RESET templates admin=%s", cb.from_user.id)
    await cb.message.edit_text("✅ Всё сброшено.", reply_markup=simple_kb(("⬅️ В меню", "adm:main")))
    await cb.answer()


# ---------- администраторы (только владелец) ----------
@router.callback_query(F.data == "adm:admins")
async def admins(cb: CallbackQuery, db: Database, cfg: Config):
    extra = await db.list_admins()
    lines = [f"👑 Владелец: <code>{cfg.owner_id}</code>"]
    if cfg.admin_ids:
        lines.append("Из .env: " + ", ".join(f"<code>{i}</code>" for i in sorted(cfg.admin_ids)))
    lines.append("Добавлены через бота: " + (", ".join(f"<code>{i}</code>" for i in extra) or "нет"))
    pairs = []
    if cb.from_user.id == cfg.owner_id:
        pairs.append(("➕ Добавить админа", "adm:addadm"))
        pairs += [(f"🗑 Удалить {i}", f"adm:deladm:{i}") for i in extra]
    pairs.append(("⬅️ В меню", "adm:main"))
    await cb.message.edit_text("\n".join(lines), reply_markup=simple_kb(*pairs))
    await cb.answer()


@router.callback_query(F.data == "adm:addadm")
async def add_ask(cb: CallbackQuery, state: FSMContext, cfg: Config):
    if cb.from_user.id != cfg.owner_id:
        return await cb.answer("Только владелец", show_alert=True)
    await state.set_state(St.wait_admin)
    await cb.message.edit_text("Отправьте числовой Telegram ID нового администратора.",
                               reply_markup=simple_kb(("⬅️ Отмена", "adm:main")))
    await cb.answer()


@router.message(St.wait_admin, F.text)
async def add_do(m: Message, state: FSMContext, db: Database, cfg: Config):
    if m.from_user.id != cfg.owner_id:
        return
    if not m.text.strip().isdigit():
        return await m.answer("⚠️ Нужен числовой ID.")
    uid = int(m.text.strip())
    await db.add_admin(uid, m.from_user.id)
    await state.clear()
    alog.info("ADD admin target=%s by=%s", uid, m.from_user.id)
    await m.answer(f"✅ Админ {uid} добавлен.", reply_markup=simple_kb(("⬅️ В меню", "adm:main")))


@router.callback_query(F.data.startswith("adm:deladm:"))
async def del_admin(cb: CallbackQuery, db: Database, cfg: Config):
    if cb.from_user.id != cfg.owner_id:
        return await cb.answer("Только владелец", show_alert=True)
    uid = int(cb.data.split(":", 2)[2])
    await db.remove_admin(uid)
    alog.info("REMOVE admin target=%s by=%s", uid, cb.from_user.id)
    await cb.answer("Удалён")
    await admins(cb, db, cfg)
