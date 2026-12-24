"""Các đối tượng dùng chung cho mọi cog: cấu hình và database."""
import os
from pathlib import Path

from core.config import EconomyConfig
from core.db import EconomyDB

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("ECONOMY_DATA_DIR") or ROOT / "data")
DATA_DIR.mkdir(parents=True, exist_ok=True)

cfg = EconomyConfig()
db = EconomyDB(DATA_DIR / "economy.db")
