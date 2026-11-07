"""Lưu dữ liệu dạng JSON dùng chung cho các cog.

Mặc định file nằm ở thư mục gốc của project. Khi deploy lên host, đặt biến môi trường
DATA_DIR trỏ tới volume (vd: /data) để không mất dữ liệu mỗi lần deploy.
"""
import copy
import json
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("DATA_DIR") or ROOT)
DATA_DIR.mkdir(parents=True, exist_ok=True)


class JsonStore:
    """Một file JSON với giá trị mặc định cho từng khoá."""

    def __init__(self, filename: str, defaults: dict):
        self.path = DATA_DIR / filename
        self.defaults = defaults

    def load(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            data = {}
        for key, value in self.defaults.items():
            data.setdefault(key, copy.deepcopy(value))
        return data

    def save(self, data: dict) -> None:
        # Ghi ra file tạm rồi đổi tên: tránh hỏng file nếu bot tắt giữa chừng
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)
