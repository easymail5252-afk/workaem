import logging
import os
from logging.handlers import RotatingFileHandler

from .config import Config
from .db import Database
from .texts import DEFAULTS


def setup_logging():
    os.makedirs("logs", exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    root.addHandler(sh)
    fh = RotatingFileHandler("logs/admin.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    fh.setFormatter(fmt)
    logging.getLogger("admin").addHandler(fh)


async def is_admin(uid: int, db: Database, cfg: Config) -> bool:
    return uid == cfg.owner_id or uid in cfg.admin_ids or await db.is_db_admin(uid)


async def get_text(db: Database, key: str) -> str:
    return (await db.get_setting(key)) or DEFAULTS[key]
