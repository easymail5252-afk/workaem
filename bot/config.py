import os
from dataclasses import dataclass, field

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Config:
    token: str
    owner_id: int
    database_url: str
    admin_ids: frozenset = field(default_factory=frozenset)
    button_styles: bool = True


def _ids(raw: str) -> frozenset:
    out = set()
    for part in raw.replace(";", ",").split(","):
        part = part.strip()
        if part:
            out.add(int(part))
    return frozenset(out)


def load_config() -> Config:
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise SystemExit("BOT_TOKEN не задан")
    try:
        owner = int(os.getenv("OWNER_ID", "").strip())
    except ValueError:
        raise SystemExit("OWNER_ID должен быть числом (ваш Telegram ID)")
    dsn = os.getenv("DATABASE_URL", "").strip()
    if not dsn:
        raise SystemExit("DATABASE_URL не задан (на Railway: ${{Postgres.DATABASE_URL}})")
    return Config(
        token=token,
        owner_id=owner,
        database_url=dsn,
        admin_ids=_ids(os.getenv("ADMIN_IDS", "")),
        button_styles=os.getenv("BUTTON_STYLES", "1") == "1",
    )
