# Kế hoạch: thêm "Apartment / nhà trọ" và "Leaderboard" (xếp hạng)

Mục tiêu: thêm 2 tính năng mới vào bot, không sửa logic tiền hiện có.

## Quyết định thiết kế

**1. Apartment (mới file `cogs/apartment.py`, thêm vào `EXTENSIONS` trong `bot.py`)**
- Mô hình đơn giản: mod tạo căn hộ (`/taicanho`), người dùng thuê (`/thuenha`), mod chạy thu thuê định kỳ (`/thanhtoanthue`), ai cũng xem danh sách (`/danhsachthue`).
- Bảng mới (chỉ `CREATE TABLE IF NOT EXISTS`, không sửa bảng cũ nên không cần migration dữ liệu):
  - `apartments(guild_id, apartment_id TEXT, owner_id, rent_amount, interval_days, next_due, active, created_at)`, PK `(guild_id, apartment_id)`.
  - `tenants(guild_id, apartment_id, user_id, joined_at)`, PK `(guild_id, apartment_id)`, một căn chỉ có một người thuê tại một thời điểm.
- Hàm DB mới trong `core/db.py` (tuân thủ quy tắc: SQL chỉ ở `db.py`, thay đổi tiền trong `tx()` qua `_change` + `_log`):
  - `create_apartment`, `get_apartment`, `list_apartments`, `rent_due(guild_id)` (trả về các căn đến hạn), `assign_tenant`, `remove_tenant`, `collect_rent(guild_id, apartment_id, actor_id)`.
- Cấu hình: thêm khối tùy chọn `"apartment"` trong `config/economy.json` (`rent_amount`, `interval_days`, `max_per_user`), kiểm tra trong `_validate` nếu có; nếu thiếu thì dùng mặc định (`rent_amount=50000`, `interval_days=7`, `max_per_user=1`). Không hardcode số khác trong cog.
- Lệnh: `/taicanho` (mod), `/thuenha`, `/thanhtoanthue` (mod), `/danhsachthue`. Tuân thủ AGENTS.md: `guild_only`, `deny(...)` báo lỗi, `money(...)` hiển thị tiền, `send_log` ghi nhật ký, `logging` không `print`.

**2. Leaderboard (mới file `cogs/leaderboard.py`, thêm vào `EXTENSIONS`)**
- Lệnh `/xephang` (mọi người): xếp hạng số dú cao nhất của server.
- Hàm DB `top_balances(guild_id, limit)`: `SELECT user_id, balance FROM users WHERE guild_id=? ORDER BY balance DESC LIMIT ?`.
- Giới hạn nhập 1–20, hiển thị embed, ephemeral tuỳ chọn. Không thay đổi tiền.

## Công việc (theo thứ tự)

1. Đọc lại `core/helpers.py`, `core/logs.py`, `core/services.py` để dùng đúng helper (`deny`, `money`, `fmt`, `require_mod`, `no_account`, `remember`, `send_log`).
2. Thêm bảng `apartments`, `tenants` vào `SCHEMA` trong `core/db.py` (chỉ CREATE TABLE IF NOT EXISTS).
3. Thêm hàm DB apartment + `top_balances` vào `core/db.py`.
4. Cập nhật `_validate` trong `core/config.py` cho khối `apartment` tùy chọn; thêm đọc giá trị mặc định (có thể thêm vào `EconomyConfig`).
5. Thêm mẫu khối `apartment` vào `config/economy.json` (ghi chú là tùy chọn).
6. Tạo `cogs/apartment.py` với 4 lệnh trên.
7. Tạo `cogs/leaderboard.py` với lệnh `/xephang`.
8. Thêm `"cogs.apartment"`, `"cogs.leaderboard"` vào `EXTENSIONS` trong `bot.py`.
9. Đồng bộ `AGENTS.md`: bảng cấu trúc (thêm apartment/leaderboard), xóa known issue #1 (`cogs.apartment` thiếu), giữ known issue #2 (stats) ra ngoài phạm vi này.
10. Xác minh: `python -m compileall -q bot.py config.py core cogs`; khởi động bot với `ECONOMY_DATA_DIR` trỏ thư mục tạm, kiểm tra schema tạo bảng mới; thử lệnh trong Discord (cần `GUILD_ID` để sync nhanh).

## Rủi ro / lưu ý

- Thêm bảng mới qua `CREATE TABLE IF NOT EXISTS` an toàn với DB cũ, nhưng vẫn nên sao lưu `data/economy.db` trước khi chạy lần đầu (theo AGENTS.md mục 5).
- `collect_rent` phải chạy trong một `tx()`: trừ tiền người thuê, cộng cho chủ nhà, ghi log, cập nhật `next_due`; nếu không đủ tiền → rollback, thu hồi người thuê (`remove_tenant`), log cảnh báo.
- `top_balances` chỉ đọc, không cần `tx()`.
- Không gọi Discord API trong vòng lặp thu thuê nhiều căn quá lớn (giữ danh sách ngắn, defer nếu cần).
- Chưa kiểm tra được trên Discord thật vì cần token; chỉ kiểm tra được compile + tạo DB cục bộ.

## Định nghĩa xong

- `compileall` không lỗi.
- Schema tạo được bảng `apartments`, `tenants` trên DB tạm.
- Có thể liệt kê file đã sửa/thêm, cách thử trong Discord, quyền và intent cần bật (không intent mới; `members` đã bật).
- Rõ phần chưa kiểm tra được: chạy thực tế trên Discord.
