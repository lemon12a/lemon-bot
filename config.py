"""Đọc cấu hình từ biến môi trường (file .env)."""
import os

from dotenv import load_dotenv

load_dotenv()


def _int(name: str) -> int | None:
    value = os.getenv(name, "").strip()
    if value == "":
        return None
    try:
        return int(value)
    except ValueError:
        raise ValueError(f"{name}: phải là số nguyên, nhận được {value!r}")


def _int_list(name: str) -> list[int]:
    """Đọc danh sách ID cách nhau bằng dấu phẩy. Giữ nguyên thứ tự bạn nhập, bỏ ID trùng."""
    raw = os.getenv(name, "")
    ids = [int(part) for part in (p.strip() for p in raw.split(",")) if part.isdigit()]
    return list(dict.fromkeys(ids))


def _flag(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}


TOKEN = os.getenv("DISCORD_TOKEN")
GUILD_ID = _int("GUILD_ID")  # Điền ID server để lệnh slash cập nhật ngay
WELCOME_CHANNEL_ID = _int("WELCOME_CHANNEL_ID")  # Kênh chào mừng thành viên mới
AUTO_ROLE_ID = _int("AUTO_ROLE_ID")  # Role tự cấp cho thành viên mới
ENABLE_MESSAGE_CONTENT = _flag("ENABLE_MESSAGE_CONTENT")  # Cần cho transcript ticket

# --- Server stats ---
