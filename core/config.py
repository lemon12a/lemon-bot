"""Đọc và kiểm tra file config/economy.json."""
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "config" / "economy.json"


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
    for key in ("currency_name", "starting_balance", "timezone", "company", "services"):
        if key not in data:
            raise ConfigError(f"Thiếu mục '{key}' trong file cấu hình")

    _int(data["starting_balance"], "starting_balance")

    try:
        ZoneInfo(data["timezone"])
    except (ZoneInfoNotFoundError, ValueError):
        raise ConfigError(
            f"timezone {data['timezone']!r} không hợp lệ "
            "(nếu dùng Windows, chạy: pip install tzdata)"
        )
    
    cr = data.get("citizen_role")
    if cr is not None:
        if not isinstance(cr, dict):
            raise ConfigError("citizen_role: phải là một mục có 'id' và/hoặc 'name'")
        rid = cr.get("id")
        if rid is not None and (isinstance(rid, bool) or not isinstance(rid, int)):
            raise ConfigError(f"citizen_role.id: phải là số (ID role) hoặc null, nhận được {rid!r}")
        if rid is None and not cr.get("name"):
            raise ConfigError("citizen_role: cần điền 'name' hoặc 'id'")
    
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
    for i, sv in enumerate(data["services"]):
        where = f"services[{i}]"
        for k in ("id", "name", "price"):
            if k not in sv:
                raise ConfigError(f"{where}: thiếu '{k}'")
        if sv["id"] in seen:
            raise ConfigError(f"{where}: id '{sv['id']}' bị trùng")
        seen.add(sv["id"])
        _int(sv["price"], where + ".price")


class EconomyConfig:
    def __init__(self, path=DEFAULT_PATH):
        self.path = Path(path)
        self.data = {}
        self.tz = None
        self.load()

    def load(self):
        """Nạp lại file. Nếu file sai thì báo lỗi và giữ nguyên cấu hình cũ."""
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            raise ConfigError(f"Không tìm thấy file {self.path}")
        except json.JSONDecodeError as e:
            raise ConfigError(f"File cấu hình sai cú pháp JSON ở dòng {e.lineno}, cột {e.colno}: {e.msg}")
        _validate(data)
        self.data = data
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
    def citizen_role(self):
        """Mục citizen_role trong cấu hình, hoặc None nếu không dùng."""
        return self.data.get("citizen_role") or None

    def channel_ids(self, key):
        return [i for i in self.data.get("channels", {}).get(key, []) if isinstance(i, int)]

    def is_mod_role(self, role_name):
        names = {n.lower() for n in self.data.get("mod_role_names", [])}
        return role_name.lower() in names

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

    def enabled_services(self):
        return [s for s in self.data["services"] if s.get("enabled", True)]

    def service(self, service_id):
        for s in self.enabled_services():
            if s["id"] == service_id:
                return s
        return None
