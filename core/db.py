"""Database SQLite. Mọi thao tác tiền nằm trong một transaction."""
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone


class EconomyError(Exception):
    pass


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
"""


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class EconomyDB:
    def __init__(self, path):
        self.conn = sqlite3.connect(str(path))
        self.conn.row_factory = sqlite3.Row
        self.conn.isolation_level = None  # tự quản lý transaction
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.executescript(SCHEMA)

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
        row = self._get(c, guild_id, user_id)
        new_balance = row["balance"] + delta
        if new_balance < 0:
            raise InsufficientFunds(row["balance"])
        c.execute(
            "UPDATE users SET balance=? WHERE guild_id=? AND user_id=?",
            (new_balance, guild_id, user_id),
        )
        self._log(c, guild_id, user_id, delta, type_, note, actor_id)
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
        return {
            "salary": salary,
            "balance": balance,
            "old_total": old_total,
            "new_total": old_total + 1,
            "today_count": today,
        }

    def spend(self, guild_id, user_id, amount, type_, note):
        with self.tx() as c:
            return self._change(c, guild_id, user_id, -amount, type_, note, user_id)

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
