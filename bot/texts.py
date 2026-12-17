import html
import re
from html.parser import HTMLParser

DEFAULTS = {
    "tpl_main": (
        "🎁 <b>Новое предложение</b>\n\n"
        "Пользователь {user} ({username}) предлагает <b>{amount}</b> за подарок:\n"
        "{gift_link}\n\nПринять предложение?"
    ),
    "tpl_declined": "❌ <b>Предложение отклонено.</b>\n\nПодарок: {gift_link}\nЦена: {amount}",
    "tpl_accepted": (
        "✅ <b>Предложение принято!</b>\n\n"
        "Подарок: {gift_link}\nЦена: <b>{amount}</b>\n\n"
        "Нажмите «Передать NFT», чтобы открыть страницу подарка. "
        "Проверьте информацию о подарке и получателе и подтвердите действие сами."
    ),
    "btn_decline": "Отклонить",
    "btn_accept": "Принять",
    "btn_transfer": "Передать NFT",
}

TITLES = {
    "tpl_main": "основное сообщение",
    "tpl_declined": "сообщение после отклонения",
    "tpl_accepted": "сообщение после принятия",
    "btn_decline": "текст кнопки «Отклонить»",
    "btn_accept": "текст кнопки «Принять»",
    "btn_transfer": "текст кнопки «Передать NFT»",
}

VARIABLES = ("user", "username", "user_id", "gift_link", "amount")

GIFT_RE = re.compile(r"^https://t\.me/nft/[A-Za-z0-9_\-]{1,100}$")

ALLOWED_TAGS = {
    "b", "strong", "i", "em", "u", "ins", "s", "strike", "del",
    "a", "code", "pre", "tg-spoiler", "span", "tg-emoji", "blockquote",
}


def render(template: str, ctx: dict) -> str:
    for k in VARIABLES:
        template = template.replace("{" + k + "}", html.escape(str(ctx.get(k, "")), quote=True))
    return template


def check_variables(text: str) -> str | None:
    bad = [v for v in re.findall(r"\{([^{}]*)\}", text) if v not in VARIABLES]
    if bad:
        return "Неизвестные переменные: " + ", ".join("{" + b + "}" for b in sorted(set(bad)))
    return None


class _Checker(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack: list[str] = []
        self.error: str | None = None

    def handle_starttag(self, tag, attrs):
        if tag not in ALLOWED_TAGS:
            self.error = f"Тег <{tag}> не поддерживается Telegram"
            return
        if tag == "tg-emoji" and not dict(attrs).get("emoji-id", "").isdigit():
            self.error = "У <tg-emoji> должен быть числовой emoji-id"
        if tag == "a" and not dict(attrs).get("href"):
            self.error = "У <a> должен быть href"
        self.stack.append(tag)

    def handle_endtag(self, tag):
        if not self.stack or self.stack[-1] != tag:
            self.error = f"Неправильная вложенность или лишний закрывающий тег </{tag}>"
            return
        self.stack.pop()


def check_html(text: str) -> str | None:
    p = _Checker()
    try:
        p.feed(text)
        p.close()
    except Exception as e:  # noqa
        return f"Ошибка разбора HTML: {e}"
    if p.error:
        return p.error
    if p.stack:
        return "Не закрыт тег <" + p.stack[-1] + ">"
    return None


def validate_template(text: str) -> str | None:
    if not text.strip():
        return "Пустой текст"
    if len(text) > 3500:
        return "Слишком длинный текст (максимум 3500 символов)"
    return check_variables(text) or check_html(text)


def validate_button(text: str) -> str | None:
    t = text.strip()
    if not t or len(t) > 64:
        return "Текст кнопки: от 1 до 64 символов"
    return None
