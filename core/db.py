"""Database SQLite. Mọi thao tác tiền nằm trong một transaction."""
import logging
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone


class EconomyError(Exception):
    pass


log = logging.getLogger("bot.db")


class AccountMissing(EconomyError):
    def __init__(self, user_id):
        super().__init__(f"Người dùng {user_id} chưa có tài khoản")
        self.user_id = user_id


class AccountExists(EconomyError):
    pass


class InsufficientFunds(EconomyError):
    def __init__(self, balance):
        super().__init__("Không đủ tiền")
        self.balance = balance


class MoneyLimitExceeded(EconomyError):
    def __init__(self, limit):
        super().__init__("Vượt giới hạn tiền tối đa")
        self.limit = limit


class AlreadyCheckedIn(EconomyError):
    pass


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    guild_id     INTEGER NOT NULL,
    user_id      INTEGER NOT NULL,
    balance      INTEGER NOT NULL DEFAULT 0 CHECK (balance >= 0),
    total_shifts INTEGER NOT NULL DEFAULT 0,
    created_at   TEXT NOT NULL,
    PRIMARY KEY (guild_id, user_id)
);

CREATE TABLE IF NOT EXISTS checkins (
    guild_id   INTEGER NOT NULL,
    user_id    INTEGER NOT NULL,
    day        TEXT NOT NULL,
    shift_id   TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (guild_id, user_id, day, shift_id)
);

CREATE TABLE IF NOT EXISTS transactions (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id   INTEGER NOT NULL,
    user_id    INTEGER NOT NULL,
    amount     INTEGER NOT NULL,
    type       TEXT NOT NULL,
    note       TEXT NOT NULL DEFAULT '',
    actor_id   INTEGER,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_tx_user ON transactions (guild_id, user_id, id DESC);

CREATE TABLE IF NOT EXISTS areas (
    guild_id      INTEGER NOT NULL,
    channel_id   INTEGER NOT NULL,
    contractor_id INTEGER NOT NULL,
    owner_percent INTEGER NOT NULL CHECK (owner_percent BETWEEN 0 AND 100),
    assigned_at   TEXT NOT NULL,
    PRIMARY KEY (guild_id, channel_id)
);

CREATE TABLE IF NOT EXISTS sales (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id      INTEGER NOT NULL,
    channel_id   INTEGER,
    buyer_id      INTEGER NOT NULL,
    contractor_id INTEGER,
    item          TEXT NOT NULL,
    quantity      INTEGER NOT NULL,
    total         INTEGER NOT NULL,
    owner_cut     INTEGER NOT NULL,
    created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS apartments (
    guild_id     INTEGER NOT NULL,
    apartment_id TEXT NOT NULL,
    owner_id     INTEGER NOT NULL,
    rent_amount  INTEGER NOT NULL CHECK (rent_amount >= 0),
    interval_days INTEGER NOT NULL CHECK (interval_days > 0),
    next_due     TEXT NOT NULL,
    active       INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0,1)),
    created_at   TEXT NOT NULL,
    PRIMARY KEY (guild_id, apartment_id)
);

CREATE TABLE IF NOT EXISTS tenants (
    guild_id    INTEGER NOT NULL,
    apartment_id TEXT NOT NULL,
    user_id     INTEGER NOT NULL,
    joined_at   TEXT NOT NULL,
    PRIMARY KEY (guild_id, apartment_id)
);

CREATE TABLE IF NOT EXISTS treasuries (
    guild_id INTEGER PRIMARY KEY,
    balance INTEGER NOT NULL DEFAULT 0 CHECK (balance >= 0),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS treasury_transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    sale_id INTEGER,
    delta INTEGER NOT NULL,
    reason TEXT NOT NULL,
    actor_id INTEGER,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_treasury_tx ON treasury_transactions (guild_id, id DESC);
"""


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class EconomyDB:
    def __init__(self, path):
        self.conn = sqlite3.connect(str(path))
        self.conn.row_factory = sqlite3.Row
        self.conn.isolation_level = None  # tự quản lý transaction
        self.conn.execute("PRAGMA journal_mode=WAL")
        self._rename_old_columns()
        self.conn.executescript(SCHEMA)
        self._migrate()

    def _rename_old_columns(self):
        """Bản trước giao quyền theo category, bản này theo kênh."""
        for table in ("areas", "sales"):
            columns = {r["name"] for r in self.conn.execute(f"PRAGMA table_info({table})")}
            if "category_id" in columns:
                self.conn.execute(f"ALTER TABLE {table} RENAME COLUMN category_id TO channel_id")
                if table == "areas":
                    self.conn.execute("DELETE FROM areas")  # ID category cũ không còn dùng được

    def _migrate(self):
        """Nâng cấp database cũ mà không mất dữ liệu."""
        columns = {r["name"] for r in self.conn.execute("PRAGMA table_info(users)")}
        if "name" not in columns:
            self.conn.execute("ALTER TABLE users ADD COLUMN name TEXT NOT NULL DEFAULT ''")

    def close(self):
        self.conn.close()

    @contextmanager
    def tx(self):
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            yield self.conn
        except BaseException:
            self.conn.execute("ROLLBACK")
            raise
        else:
            self.conn.execute("COMMIT")

    # ---- hàm nội bộ (chạy trong transaction) ----
    @staticmethod
    def _get(c, guild_id, user_id):
        row = c.execute(
            "SELECT * FROM users WHERE guild_id=? AND user_id=?", (guild_id, user_id)
        ).fetchone()
        if row is None:
            raise AccountMissing(user_id)
        return row

    @staticmethod
    def _log(c, guild_id, user_id, amount, type_, note, actor_id):
        c.execute(
            "INSERT INTO transactions (guild_id, user_id, amount, type, note, actor_id, created_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (guild_id, user_id, amount, type_, note, actor_id, _now()),
        )

    def _change(self, c, guild_id, user_id, delta, type_, note, actor_id):
        from core.services import cfg

        row = self._get(c, guild_id, user_id)
        new_balance = row["balance"] + delta
        if new_balance < 0:
            raise InsufficientFunds(row["balance"])
        if new_balance > cfg.max_money:
            raise MoneyLimitExceeded(cfg.max_money)
        c.execute(
            "UPDATE users SET balance=? WHERE guild_id=? AND user_id=?",
            (new_balance, guild_id, user_id),
        )
        self._log(c, guild_id, user_id, delta, type_, note, actor_id)
        log.debug(
            "Số dư thay đổi: guild=%s user=%s type=%s delta=%s balance=%s -> %s note=%s",
            guild_id, user_id, type_, delta, row["balance"], new_balance, note,
        )
        return new_balance

    @staticmethod
    def _ensure_treasury(c, guild_id):
        c.execute(
            "INSERT OR IGNORE INTO treasuries (guild_id, balance, created_at) VALUES (?,?,?)",
            (guild_id, 0, _now()),
        )

    def _change_treasury(self, c, guild_id, delta, reason, sale_id, actor_id):
        self._ensure_treasury(c, guild_id)
        row = c.execute(
            "SELECT balance FROM treasuries WHERE guild_id=?", (guild_id,)
        ).fetchone()
        new_balance = row["balance"] + delta
        if new_balance < 0:
            raise InsufficientFunds(row["balance"])
        c.execute(
            "UPDATE treasuries SET balance=? WHERE guild_id=?", (new_balance, guild_id)
        )
        c.execute(
            "INSERT INTO treasury_transactions (guild_id, sale_id, delta, reason, actor_id, created_at) "
            "VALUES (?,?,?,?,?,?)",
            (guild_id, sale_id, delta, reason, actor_id, _now()),
        )
        return new_balance

    # ---- hàm dùng bên ngoài ----
    def get_user(self, guild_id, user_id):
        return self.conn.execute(
            "SELECT * FROM users WHERE guild_id=? AND user_id=?", (guild_id, user_id)
        ).fetchone()

    def checkins_on(self, guild_id, user_id, day):
        return self.conn.execute(
            "SELECT COUNT(*) FROM checkins WHERE guild_id=? AND user_id=? AND day=?",
            (guild_id, user_id, day),
        ).fetchone()[0]

    def open_account(self, guild_id, user_id, amount, actor_id):
        """Tạo tài khoản và cấp vốn. Mỗi người chỉ một lần."""
        with self.tx() as c:
            exists = c.execute(
                "SELECT 1 FROM users WHERE guild_id=? AND user_id=?", (guild_id, user_id)
            ).fetchone()
            if exists:
                raise AccountExists()
            c.execute(
                "INSERT INTO users (guild_id, user_id, balance, total_shifts, created_at) "
                "VALUES (?,?,?,0,?)",
                (guild_id, user_id, amount, _now()),
            )
            self._log(c, guild_id, user_id, amount, "capvon", "Vốn khởi đầu", actor_id)
        return amount

    def checkin(self, guild_id, user_id, day, shift_id, salary_fn):
        """Chấm công. salary_fn(total_shifts_hiện_tại) trả về lương ca này."""
        with self.tx() as c:
            row = self._get(c, guild_id, user_id)
            try:
                c.execute(
                    "INSERT INTO checkins (guild_id, user_id, day, shift_id, created_at) "
                    "VALUES (?,?,?,?,?)",
                    (guild_id, user_id, day, shift_id, _now()),
                )
            except sqlite3.IntegrityError:
                raise AlreadyCheckedIn()
            old_total = row["total_shifts"]
            salary = salary_fn(old_total)
            balance = self._change(
                c, guild_id, user_id, salary, "luong", f"Lương ca {shift_id} ngày {day}", None
            )
            c.execute(
                "UPDATE users SET total_shifts = total_shifts + 1 WHERE guild_id=? AND user_id=?",
                (guild_id, user_id),
            )
            today = c.execute(
                "SELECT COUNT(*) FROM checkins WHERE guild_id=? AND user_id=? AND day=?",
                (guild_id, user_id, day),
            ).fetchone()[0]
        log.info(
            "Chấm công: guild=%s user=%s day=%s shift=%s salary=%s balance=%s total_shifts=%s today_count=%s",
            guild_id, user_id, day, shift_id, salary, balance, old_total + 1, today,
        )
        return {
            "salary": salary,
            "balance": balance,
            "old_total": old_total,
            "new_total": old_total + 1,
            "today_count": today,
        }

    def remember(self, guild_id, user_id, name):
        """Lưu tên hiển thị để dễ tra cứu trong database."""
        cur = self.conn.execute(
            "UPDATE users SET name=? WHERE guild_id=? AND user_id=?", (name, guild_id, user_id)
        )
        if cur.rowcount == 0:
            raise AccountMissing(user_id)

    def buy(self, guild_id, buyer_id, owner_id, channel_id, item, quantity, total):
        """Mua hàng: trừ người mua, chia tiền cho người thầu và kho bạc, lưu doanh thu."""
        with self.tx() as c:
            area = None
            if channel_id is not None:
                area = c.execute(
                    "SELECT * FROM areas WHERE guild_id=? AND channel_id=?", (guild_id, channel_id)
                ).fetchone()
            contractor_id = area["contractor_id"] if area else None
            cut = total * area["owner_percent"] // 100 if area else total
            contractor_share = total - cut
            note = f"Mua {quantity} × {item}"
            self._change(c, guild_id, buyer_id, -total, "mua", note, buyer_id)
            c.execute(
                "INSERT OR IGNORE INTO users (guild_id, user_id, balance, total_shifts, created_at) "
                "VALUES (?,?,0,0,?)",
                (guild_id, owner_id, _now()),
            )
            c.execute(
                "INSERT INTO sales (guild_id, channel_id, buyer_id, contractor_id, item, quantity, "
                "total, owner_cut, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (guild_id, channel_id, buyer_id, contractor_id, item, quantity, total, cut, _now()),
            )
            sale_id = c.execute("SELECT last_insert_rowid()").fetchone()[0]
            self._change_treasury(c, guild_id, total, "doanhthu", sale_id, buyer_id)
            if contractor_id is not None and contractor_share > 0:
                self._change_treasury(
                    c, guild_id, -contractor_share, "chi_thau", sale_id, buyer_id
                )
                self._change(
                    c, guild_id, contractor_id, contractor_share, "banhang",
                    f"Bán {quantity} × {item}", buyer_id
                )
            balance = self._get(c, guild_id, buyer_id)["balance"]
        return {
            "balance": balance,
            "contractor_id": contractor_id,
            "owner_cut": cut,
            "contractor_share": contractor_share,
        }

    # ---- khu thầu ----
    def set_area(self, guild_id, channel_id, contractor_id, percent):
        with self.tx() as c:
            self._get(c, guild_id, contractor_id)  # người thầu phải có tài khoản
            c.execute(
                "INSERT OR REPLACE INTO areas (guild_id, channel_id, contractor_id, owner_percent, assigned_at) "
                "VALUES (?,?,?,?,?)",
                (guild_id, channel_id, contractor_id, percent, _now()),
            )

    def remove_area(self, guild_id, channel_id):
        with self.tx() as c:
            cur = c.execute(
                "DELETE FROM areas WHERE guild_id=? AND channel_id=?", (guild_id, channel_id)
            )
            return cur.rowcount > 0

    def get_area(self, guild_id, channel_id):
        return self.conn.execute(
            "SELECT * FROM areas WHERE guild_id=? AND channel_id=?", (guild_id, channel_id)
        ).fetchone()

    def update_area_percent(self, guild_id, channel_id, percent):
        with self.tx() as c:
            cur = c.execute(
                "UPDATE areas SET owner_percent=? WHERE guild_id=? AND channel_id=?",
                (percent, guild_id, channel_id),
            )
            return cur.rowcount > 0

    def revenue(self, guild_id, contractor_id=None, since=None):
        """Tổng doanh thu theo (khu, người thầu). contractor_id=None nghĩa là xem tất cả."""
        with self.tx() as c:
            sql = (
                "SELECT channel_id, contractor_id, COUNT(*) AS orders, SUM(total) AS total, "
                "SUM(owner_cut) AS owner_cut FROM sales WHERE guild_id=?"
            )
            args = [guild_id]
            if contractor_id is not None:
                sql += " AND contractor_id=?"
                args.append(contractor_id)
            if since is not None:
                sql += " AND created_at>=?"
                args.append(since)
            sql += " GROUP BY channel_id, contractor_id ORDER BY total DESC"
            return c.execute(sql, args).fetchall()

    def transfer(self, guild_id, from_id, to_id, amount):
        with self.tx() as c:
            self._get(c, guild_id, to_id)  # người nhận phải có tài khoản
            new_from = self._change(
                c, guild_id, from_id, -amount, "chuyen_di", f"Chuyển cho <@{to_id}>", from_id
            )
            self._change(
                c, guild_id, to_id, amount, "chuyen_den", f"Nhận từ <@{from_id}>", from_id
            )
        return new_from

    def adjust(self, guild_id, user_id, delta, note, actor_id):
        with self.tx() as c:
            return self._change(c, guild_id, user_id, delta, "dieuchinh", note, actor_id)

    def history(self, guild_id, user_id, limit=10):
        return self.conn.execute(
            "SELECT * FROM transactions WHERE guild_id=? AND user_id=? ORDER BY id DESC LIMIT ?",
            (guild_id, user_id, limit),
        ).fetchall()
    # ---- nhà trọ / apartman ----
    def create_apartment(self, guild_id, apartment_id, owner_id, rent_amount, interval_days, actor_id):
        """Tạo căn nhà trọ. Chủ nhà nhận tiền thuê định kỳ."""
        with self.tx() as c:
            self._get(c, guild_id, owner_id)  # chủ nhà phải có tài khoản
            c.execute(
                "INSERT OR REPLACE INTO apartments "
                "(guild_id, apartment_id, owner_id, rent_amount, interval_days, next_due, active, created_at) "
                "VALUES (?,?,?,?,?,?,1,?)",
                (guild_id, apartment_id, owner_id, rent_amount, interval_days, _now(), _now()),
            )
            self._log(c, guild_id, owner_id, 0, "taicanho", f"Tạo nhà trọ {apartment_id}", actor_id)
        return self.get_apartment(guild_id, apartment_id)

    def get_apartment(self, guild_id, apartment_id):
        return self.conn.execute(
            "SELECT * FROM apartments WHERE guild_id=? AND apartment_id=?",
            (guild_id, apartment_id),
        ).fetchone()

    def list_apartments(self, guild_id, active_only=True):
        sql = "SELECT * FROM apartments WHERE guild_id=?"
        args = [guild_id]
        if active_only:
            sql += " AND active=1"
        sql += " ORDER BY created_at ASC"
        return self.conn.execute(sql, args).fetchall()

    def rent_due(self, guild_id):
        """Trả về các căn nhà đang hoạt động và đã đến hạn thu thuê."""
        return self.conn.execute(
            "SELECT * FROM apartments WHERE guild_id=? AND active=1 AND next_due<=?",
            (guild_id, _now()),
        ).fetchall()

    def assign_tenant(self, guild_id, apartment_id, user_id):
        """Đặt người thuê cho một căn nhà (mỗi căn 1 người tại một thời điểm)."""
        with self.tx() as c:
            self._get(c, guild_id, user_id)  # người thuê phải có tài khoản
            ap = c.execute(
                "SELECT * FROM apartments WHERE guild_id=? AND apartment_id=? AND active=1",
                (guild_id, apartment_id),
            ).fetchone()
            if ap is None:
                raise ValueError("Không tìm thấy căn nhà trọ đang hoạt động.")
            c.execute(
                "INSERT OR REPLACE INTO tenants (guild_id, apartment_id, user_id, joined_at) "
                "VALUES (?,?,?,?)",
                (guild_id, apartment_id, user_id, _now()),
            )
        return ap

    def remove_tenant(self, guild_id, apartment_id):
        with self.tx() as c:
            cur = c.execute(
                "DELETE FROM tenants WHERE guild_id=? AND apartment_id=?", (guild_id, apartment_id)
            )
            return cur.rowcount > 0

    def get_tenant(self, guild_id, apartment_id):
        return self.conn.execute(
            "SELECT * FROM tenants WHERE guild_id=? AND apartment_id=?",
            (guild_id, apartment_id),
        ).fetchone()

    def collect_rent(self, guild_id, apartment_id, actor_id):
        """Thu tiền thuê từ người thuê, cộng cho chủ nhà, cập nhật next_due. Không đủ tiền -> rollback."""
        with self.tx() as c:
            ap = c.execute(
                "SELECT * FROM apartments WHERE guild_id=? AND apartment_id=? AND active=1",
                (guild_id, apartment_id),
            ).fetchone()
            if ap is None:
                return None
            tenant = c.execute(
                "SELECT * FROM tenants WHERE guild_id=? AND apartment_id=?",
                (guild_id, apartment_id),
            ).fetchone()
            rent_amount = ap["rent_amount"]
            if tenant is None:
                # Không có người thuê: chỉ kéo ngày đến hạn tiếp theo, không thu tiền
                from datetime import datetime, timedelta

                due = datetime.fromisoformat(ap["next_due"]) + timedelta(days=ap["interval_days"])
                c.execute(
                    "UPDATE apartments SET next_due=? WHERE guild_id=? AND apartment_id=?",
                    (due.isoformat(timespec="seconds"), guild_id, apartment_id),
                )
                self._log(c, guild_id, actor_id, 0, "thanhtoanthue", f"Căn {apartment_id} trống, kéo hạn đến {due.date()}", actor_id)
                return {"rent_amount": 0, "tenant_id": None, "owner_id": ap["owner_id"], "balance": None}
            new_balance = self._change(
                c, guild_id, tenant["user_id"], -rent_amount, "thanhtien", f"Thu thuê căn {apartment_id}", actor_id
            )
            owner_balance = self._change(
                c, guild_id, ap["owner_id"], rent_amount, "nhanthue", f"Nhận thuê căn {apartment_id}", actor_id
            )
            from datetime import datetime, timedelta

            due = datetime.fromisoformat(ap["next_due"]) + timedelta(days=ap["interval_days"])
            c.execute(
                "UPDATE apartments SET next_due=? WHERE guild_id=? AND apartment_id=?",
                (due.isoformat(timespec="seconds"), guild_id, apartment_id),
            )
        return {
            "rent_amount": rent_amount,
            "tenant_id": tenant["user_id"],
            "owner_id": ap["owner_id"],
            "balance": new_balance,
        }

    # ---- xếp hạng số dư ----
    def top_balances(self, guild_id, limit=10):
        return self.conn.execute(
            "SELECT user_id, balance FROM users WHERE guild_id=? ORDER BY balance DESC LIMIT ?",
            (guild_id, limit),
        ).fetchall()

    def count_user_tenants(self, guild_id, user_id):
        """Số căn nhà người dùng đang thuê."""
        return self.conn.execute(
            "SELECT COUNT(*) FROM tenants WHERE guild_id=? AND user_id=?", (guild_id, user_id)
        ).fetchone()[0]

    # ---- kho bạc ----
    def treasury_balance(self, guild_id):
        row = self.conn.execute(
            "SELECT balance FROM treasuries WHERE guild_id=?", (guild_id,)
        ).fetchone()
        if row is None:
            return 0
        return row["balance"]

    def treasury_transactions(self, guild_id, limit=10):
        return self.conn.execute(
            "SELECT * FROM treasury_transactions WHERE guild_id=? ORDER BY id DESC LIMIT ?",
            (guild_id, limit),
        ).fetchall()

    def withdraw_treasury(self, guild_id, owner_id, amount):
        with self.tx() as c:
            new_treasury = self._change_treasury(c, guild_id, -amount, "tru_kho_bac", None, owner_id)
            new_owner = self._change(c, guild_id, owner_id, amount, "rut_kho_bac", "Rút từ kho bạc", owner_id)
        return {"treasury_balance": new_treasury, "owner_balance": new_owner}
