from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup


def _btn(text, *, data=None, url=None, style=None) -> InlineKeyboardButton:
    kw = {"text": text}
    if data:
        kw["callback_data"] = data
    if url:
        kw["url"] = url
    if style:
        kw["style"] = style  # "danger" / "success" (Bot API 9.4+)
    return InlineKeyboardButton(**kw)


def offer_kb(oid: str, t_decline: str, t_accept: str, styles: bool, preview=False):
    d = "noop" if preview else f"o:d:{oid}"
    a = "noop" if preview else f"o:a:{oid}"
    return InlineKeyboardMarkup(inline_keyboard=[[
        _btn(t_decline, data=d, style="danger" if styles else None),
        _btn(t_accept, data=a, style="success" if styles else None),
    ]])


def transfer_kb(text: str, url: str):
    return InlineKeyboardMarkup(inline_keyboard=[[_btn(text, url=url)]])


def admin_main_kb():
    rows = [
        ("✏️ Основное сообщение", "adm:edit:tpl_main"),
        ("✏️ После отклонения", "adm:edit:tpl_declined"),
        ("✏️ После принятия", "adm:edit:tpl_accepted"),
        ("🔘 Кнопка «Отклонить»", "adm:edit:btn_decline"),
        ("🔘 Кнопка «Принять»", "adm:edit:btn_accept"),
        ("🔘 Кнопка «Передать NFT»", "adm:edit:btn_transfer"),
        ("👁 Предпросмотр шаблонов", "adm:preview"),
        ("♻️ Сброс шаблонов", "adm:reset"),
        ("👥 Администраторы", "adm:admins"),
    ]
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=t, callback_data=d)] for t, d in rows]
    )


def simple_kb(*pairs):
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=t, callback_data=d)] for t, d in pairs]
    )
