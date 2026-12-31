# AGENTS.md: lemon-bot

## 1. Tổng quan
Bot Discord "thành phố" với hệ thống tiền ảo và thống kê server. Python 3.12, `discord.py>=2.4.0`, SQLite (`sqlite3`), `python-dotenv`. Chỉ dùng slash command.

## 2. Cấu trúc
| Đường dẫn | Vai trò |
|---|---|
| `bot.py` | Khởi động, danh sách `EXTENSIONS`, sync lệnh, xử lý lỗi chung |
| `config.py` | Biến môi trường (hiện `cogs/stats.py` dùng) |
| `config/economy.json` | Mọi con số kinh tế: vốn, ca, cấp bậc, lương, dịch vụ, role, kênh |
| `core/config.py` | Đọc và kiểm tra `economy.json` |
| `core/db.py` | Toàn bộ SQL và giao dịch tiền |
| `core/services.py` | Đối tượng dùng chung `cfg`, `db` |
| `core/helpers.py` | `money`, `fmt`, `today`, `deny`, `require_mod`, `check_channel`, `no_account` |
| `core/roles.py` | Gán role công dân |
| `cogs/account.py` | `/capvon`, `/vi` |
| `cogs/company.py` | `/chamcong` |
| `cogs/money.py` | `/chi`, `/chuyentien`, `/lichsu` |
| `cogs/admin.py` | `/admin_dieuchinh`, `/taicauhinh` |
| `cogs/help.py` | `/lenh` |
| `cogs/stats.py` | `/serverstats`, vòng lặp cập nhật bảng thống kê |
| `cogs/apartment.py` | `/taicanho`, `/thuenha`, `/thanhtoanthue`, `/danhsachthue` |
| `cogs/leaderboard.py` | `/xephang` |
| `data/` | `economy.db`, `stats_message.json` (dữ liệu thật, không sửa tay, không xóa) |

## 3. Lệnh chạy
```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt                     # Windows cần thêm: pip install tzdata
python -m compileall -q bot.py config.py core cogs
python bot.py
```
Khi thử code đụng tới database, đặt `ECONOMY_DATA_DIR` sang thư mục tạm.

## 4. Bí mật
- Không đọc, in, commit `.env` hay token. Không chạy lệnh git hiển thị nội dung `.env` cũ.
- Biến môi trường: `DISCORD_TOKEN`, `GUILD_ID`, `STATS_CHANNEL_ID`, `STATS_ROLE_IDS` (cách nhau bằng dấu phẩy), `STATS_UPDATE_MINUTES` (tối thiểu 5), `ECONOMY_DATA_DIR`.
- `WELCOME_CHANNEL_ID`, `AUTO_ROLE_ID`, `ENABLE_MESSAGE_CONTENT` có trong `config.py` nhưng chưa tính năng nào dùng.

## 5. Quy tắc tiền (quan trọng nhất)
- SQL chỉ nằm trong `core/db.py`. Cog gọi hàm của `db`, không tự viết SQL.
- Thay đổi số dư phải nằm trong `with self.tx()`, đi qua `_change` hoặc ghi `_log`.
- Tiền là số nguyên, không âm, giới hạn nhập bằng `MAX_MONEY`.
- Mọi truy vấn phải lọc theo `guild_id`.
- `CREATE TABLE IF NOT EXISTS` không sửa bảng cũ. Đổi schema cần migration, sao lưu DB và **hỏi trước**.
- Số liệu kinh tế đặt trong `economy.json`, không hardcode. Khóa mới phải được kiểm tra trong `_validate`.

## 6. Quy ước lệnh và cog
- Tên lệnh, tham số: tiếng Việt không dấu, chữ thường. Mô tả và tin nhắn: tiếng Việt có dấu.
- Cog mới phải **thêm vào `EXTENSIONS`** trong `bot.py`.
- Lệnh chỉ dùng trong server: `@app_commands.guild_only()`.
- Lệnh mod: mô tả bắt đầu bằng `(Mod/Admin)` (để `/lenh` phân loại) và gọi `require_mod`.
- Báo lỗi bằng `deny(...)`. Hiển thị tiền bằng `money(...)`.
- Giờ giấc dùng `cfg.tz`.
- Phản hồi interaction trong 3 giây. Có gọi mạng thì `defer()` trước.
- Log bằng `logging`, không dùng `print`.

## 7. Vấn đề đã biết (chỉ sửa khi được yêu cầu)
1. `cogs.stats` chưa nằm trong `EXTENSIONS`.
2. `bot.py` chưa bật `intents.members`, trong khi stats cần để đếm thành viên.
4. `Dockerfile` chỉ copy `bot.py`, chưa có volume cho `data/`.
5. Lệnh mod có `default_permissions(manage_guild=True)` nên người chỉ có role trong `mod_role_names` mặc định không thấy lệnh.
6. CI chỉ kiểm tra `bot.py`.
7. README mô tả lệnh cũ và nhắc `.env.example` không còn.

## 8. Cách làm việc
- Đọc file liên quan trước khi sửa. Đụng từ 2 file trở lên thì lập kế hoạch và chờ duyệt.
- Mỗi lần một việc, không refactor ngoài phạm vi.
- Hỏi trước khi thêm thư viện, đổi schema, xóa file. Không tự `git push`.

## 9. Định nghĩa "xong"
- `compileall` không lỗi.
- Nêu file đã sửa, cách thử trong Discord, quyền và intent cần bật.
- Nói rõ phần chưa kiểm tra được.
