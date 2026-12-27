# Kế hoạch: bỏ stats, đổi "sở hữu" → "quản lý", phần trăm lợi nhuận theo cơ sở

## Mục tiêu
1. Xóa hoàn toàn cog stats (file, EXTENSIONS, biến env STATS_*).
2. Đổi khái niệm "quyền sở hữu" → "quyền quản lý" (tên lệnh + mô tả + log + text).
3. Cho phép đặt phần trăm lợi nhuận riêng cho từng cơ sở kinh doanh (kênh), mặc định lấy `owner_percent` từ `economy.json`, có thể đổi bằng lệnh và trong file.

## Phạm vi file
- Xóa: `cogs/stats.py`
- `bot.py`: bỏ `"cogs.stats"` khỏi EXTENSIONS
- `config.py`: bỏ STATS_* (STATS_CHANNEL_ID, STATS_ROLE_IDS, STATS_UPDATE_MINUTES)
- `cogs/areas.py`: đổi tên lệnh, mô tả, thêm param `phan_tram` và lệnh `/caidatphantram`
- `core/db.py`: `set_area` nhận `percent` (đã có), thêm `update_area_percent(guild_id, channel_id, percent)`
- `core/config.py`: giữ `owner_percent` làm mặc định
- `cogs/help.py`: cập nhật danh sách lệnh (nếu có tham chiếu stats/quyền sở hữu)
- `README.md`: cập nhật (tùy chọn, ngoài scope code)

## Thay đổi chi tiết

### A. Xóa stats
- Xóa file `cogs/stats.py`.
- `bot.py` EXTENSIONS bỏ `"cogs.stats"`.
- `config.py` xóa 3 biến STATS_*.
- (Tùy chọn) xóa tham chiếu trong help.py.

### B. Đổi tên khái niệm
- Lệnh:
  - `traoquyenquanly` giữ nguyên tên (đã là "quản lý")
  - `thuhoiquyensohuu` → `thuhoiquyenquanly`
  - `dsquyensohuu` → `dsquyenquanly`
- Mô tả, thông báo, log: "sở hữu" → "quản lý"; "người sở hữu" → "người quản lý".
- Biến/param: `nguoi_so_huu` → `nguoi_quan_ly` (app_commands.rename không dấu).
- DB không đổi schema (bảng `areas` giữ tên).

### C. Phần trăm lợi nhuận theo cơ sở
- `set_area(guild_id, channel_id, contractor_id, percent)` đã nhận percent.
- `/traoquyenquanly` thêm param `phan_tram: Range[int,0,100]` mặc định `cfg.owner_percent`.
- Thêm lệnh `/caidatphantram` (Mod/Admin): đặt phần trăm cho kênh đã có người quản lý.
- DB: thêm `update_area_percent(guild_id, channel_id, percent)` (hoặc reuse set_area với contractor hiện có). Cần lấy contractor hiện tại → update percent. Thêm hàm `get_area(guild_id, channel_id)`.
- Hiển thị phần trăm trong `/dsquyenquanly` và `/doanhthu` (đã có).

## Rủi ro
- Đổi tên lệnh → người dùng phải sync lại (GUILD_ID).
- Xóa stats → mất file state `data/stats_message.json` (không xóa file data, chỉ không dùng).

## Validation
- compileall.
- Chạy bot, kiểm tra lệnh mới hiển thị.
- Test trao quyền với percent tùy chỉnh, mua hàng chia tiền đúng percent.
- Test /caidatphantram cập nhật percent, mua hàng dùng percent mới.
