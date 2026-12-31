"""Đọc và kiểm tra config/economy.json (con số) và config/ids.json (ID)."""
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"
DEFAULT_PATH = CONFIG_DIR / "economy.json"
IDS_PATH = CONFIG_DIR / "ids.json"


class ConfigError(Exception):
    """File cấu hình sai. Nội dung lỗi viết cho người dùng đọc."""


def _hm(value, where):
    ok = isinstance(value, str) and len(value) == 5
    if ok:
        try:
            datetime.strptime(value, "%H:%M")
        except ValueError:
            ok = False
    if not ok:
        raise ConfigError(f"{where}: giờ phải có dạng HH:MM (ví dụ 06:00), nhận được {value!r}")
    return value


def _int(value, where, minimum=0):
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ConfigError(f"{where}: phải là số nguyên từ {minimum} trở lên, nhận được {value!r}")
    return value


def _validate(data):
    for key in ("currency_name", "starting_balance", "timezone", "owner_percent", "max_money", "company", "items"):

        if key not in data:
            raise ConfigError(f"Thiếu mục '{key}' trong file cấu hình")

    _int(data["starting_balance"], "starting_balance")
    if _int(data["owner_percent"], "owner_percent") > 100:
        raise ConfigError("owner_percent: chỉ từ 0 đến 100")
    _int(data["max_money"], "max_money", minimum=1)

    try:
        ZoneInfo(data["timezone"])
    except (ZoneInfoNotFoundError, ValueError):
        raise ConfigError(
            f"timezone {data['timezone']!r} không hợp lệ "
            "(nếu dùng Windows, chạy: pip install tzdata)"
        )
    
    company = data["company"]
    shifts = company.get("shifts") or []
    if not shifts:
        raise ConfigError("company.shifts: cần ít nhất 1 ca làm")
    seen = set()
    for i, s in enumerate(shifts):
        where = f"company.shifts[{i}]"
        for k in ("id", "name", "start", "end"):
            if k not in s:
                raise ConfigError(f"{where}: thiếu '{k}'")
        if s["id"] in seen:
            raise ConfigError(f"{where}: id '{s['id']}' bị trùng")
        seen.add(s["id"])
        _hm(s["start"], where + ".start")
        _hm(s["end"], where + ".end")
        if s["start"] > s["end"]:
            raise ConfigError(f"{where}: giờ bắt đầu phải nhỏ hơn hoặc bằng giờ kết thúc")

    ranks = company.get("ranks") or []
    if not ranks:
        raise ConfigError("company.ranks: cần ít nhất 1 cấp bậc")
    for i, r in enumerate(ranks):
        where = f"company.ranks[{i}]"
        for k in ("name", "min_shifts", "salary_per_shift"):
            if k not in r:
                raise ConfigError(f"{where}: thiếu '{k}'")
        _int(r["min_shifts"], where + ".min_shifts")
        _int(r["salary_per_shift"], where + ".salary_per_shift")
    if min(r["min_shifts"] for r in ranks) != 0:
        raise ConfigError("company.ranks: phải có một cấp bậc với min_shifts = 0")

    seen = set()
    for i, item in enumerate(data["items"]):
        where = f"items[{i}]"
        for k in ("id", "name", "price"):
            if k not in item:
                raise ConfigError(f"{where}: thiếu '{k}'")
        if item["id"] in seen or item["id"] == "khac":
            raise ConfigError(f"{where}: id '{item['id']}' bị trùng hoặc là từ dành riêng")
        seen.add(item["id"])
        _int(item["price"], where + ".price", minimum=1)

    apartment = data.get("apartment")
    if apartment is not None:
        _int(apartment.get("rent_amount", 0), "apartment.rent_amount", minimum=0)
        _int(apartment.get("interval_days", 7), "apartment.interval_days", minimum=1)
        _int(apartment.get("max_per_user", 1), "apartment.max_per_user", minimum=0)


def _id(value, where):
    """ID Discord: số nguyên hoặc null."""
    if value is None:
        return
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"{where}: phải là số (không để trong ngoặc kép) hoặc null, nhận được {value!r}")


def _validate_ids(ids, data):
    for key in ("owner_id", "log_channel_id", "roles", "mod_roles", "khu", "channels"):
        if key not in ids:
            raise ConfigError(f"ids.json: thiếu mục '{key}'")
    _id(ids["owner_id"], "owner_id")
    _id(ids["log_channel_id"], "log_channel_id")
    for group in ("roles", "khu"):
        for name, value in ids[group].items():
            _id(value, f"{group}.{name}")
    for name in ids["mod_roles"]:
        if name not in ids["roles"]:
            raise ConfigError(f"mod_roles: '{name}' chưa được khai báo trong roles")
    for item in data["items"]:
        khu = item.get("khu")
        if khu is not None and khu not in ids["khu"]:
            raise ConfigError(f"Món '{item['id']}': khu '{khu}' chưa có trong ids.json")


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        raise ConfigError(f"Không tìm thấy file {path}")
    except json.JSONDecodeError as e:
        raise ConfigError(f"{path.name} sai cú pháp JSON ở dòng {e.lineno}, cột {e.colno}: {e.msg}")


class EconomyConfig:
    def __init__(self, path=DEFAULT_PATH, ids_path=IDS_PATH):
        self.path = Path(path)
        self.ids_path = Path(ids_path)
        self.data = {}
        self.ids = {}
        self.tz = None
        self.load()

    def load(self):
        """Nạp lại 2 file. Nếu có file sai thì báo lỗi và giữ nguyên cấu hình cũ."""
        data = _read(self.path)
        ids = _read(self.ids_path)
        _validate(data)
        _validate_ids(ids, data)
        self.data = data
        self.ids = ids
        self.tz = ZoneInfo(data["timezone"])

    # ---- đọc giá trị ----
    @property
    def currency(self):
        return self.data["currency_name"]

    @property
    def starting_balance(self):
        return self.data["starting_balance"]

    @property
    def shifts(self):
        return sorted(self.data["company"]["shifts"], key=lambda s: s["start"])

    @property
    def ranks(self):
        return sorted(self.data["company"]["ranks"], key=lambda r: r["min_shifts"])

    @property
    def max_checkins_per_day(self):
        return len(self.data["company"]["shifts"])

    @property
    def owner_percent(self):
        return self.data["owner_percent"]

    @property
    def max_money(self):
        return self.data["max_money"]

    @property
    def owner_id(self):
        return self.ids["owner_id"]

    @property
    def log_channel_id(self):
        return self.ids["log_channel_id"]

    def role_id(self, key):
        return self.ids["roles"].get(key)

    @property
    def mod_role_ids(self):
        return {self.role_id(k) for k in self.ids["mod_roles"] if self.role_id(k)}

    def area_id(self, key):
        """ID kênh của khu, hoặc None nếu chưa điền."""
        return self.ids["khu"].get(key) if key else None

    def channel_ids(self, key):
        return [i for i in self.ids["channels"].get(key, []) if isinstance(i, int)]

    def current_shift(self, hm):
        """hm có dạng 'HH:MM'. Trả về ca đang mở hoặc None."""
        for s in self.shifts:
            if s["start"] <= hm <= s["end"]:
                return s
        return None

    def rank_for(self, total_shifts):
        result = self.ranks[0]
        for r in self.ranks:
            if total_shifts >= r["min_shifts"]:
                result = r
        return result

    def next_rank(self, total_shifts):
        for r in self.ranks:
            if r["min_shifts"] > total_shifts:
                return r
        return None

    @property
    def items(self):
        return [i for i in self.data["items"] if i.get("enabled", True)]

    def item(self, item_id):
        for i in self.items:
            if i["id"] == item_id:
                return i
        return None

    @property
    def apartment(self):
        return self.data.get("apartment", {})

    def apartment_rent_amount(self):
        return self.apartment.get("rent_amount", 50000)

    def apartment_interval_days(self):
        return self.apartment.get("interval_days", 7)

    def apartment_max_per_user(self):
        return self.apartment.get("max_per_user", 1)