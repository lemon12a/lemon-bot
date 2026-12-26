# Kế hoạch: đổi tên lệnh + chặn kênh chamcong

## Mục tiêu
1. Đổi lệnh `/traoquyensohuu` thành `/traoquyenquanly`, sửa thông báo thành mention: `@<người> giờ là quản lý của <#kênh>`
2. Giới hạn `/chamcong` chỉ dùng được ở kênh `#công-ty` (dán ID kênh vào `ids.json`)

## File ảnh hưởng
- `cogs/areas.py:19-45` — định nghĩa lệnh `/traoquyensohuu` và thông báo thành công
- `cogs/company.py:20-22` — gọi `check_channel(interaction, "company", "kênh công ty")`
- `core/helpers.py:58-64` — hàm `check_channel` đọc `cfg.channel_ids(key)`
- `core/config.py:193-194` — `channel_ids(key)` trả về danh sách ID từ `ids.json["channels"][key]`
- `config/ids.json:18-20` — `channels.company` hiện là `[]` (cho phép mọi kênh)

## Quyết định (đã đồng ý với user)
1. Thông báo mới dùng **mention**: `{nguoi_so_huu.mention} giờ là quản lý của {kenh.mention}`
2. Chỉ đổi tên lệnh, không xử lý xóa lệnh cũ trên Discord (lệnh cũ sẽ bị thay thế khi sync lại toàn cục)
3. `check_channel` giữ nguyên logic: danh sách rỗng = mọi kênh được (không đổi fail-closed)

## Các công việc
1. Trong `cogs/areas.py`:
   - Đổi `name="traoquyensohuu"` → `name="traoquyenquanly"` (giữ `description`, `@app_commands.describe`, `@app_commands.rename` nguyên)
   - Đổi tên phương thức `traoquyensohuu` → `traoquyenquanly` (tùy chọn, để nhất quán)
   - Thay thông báo thành công tại dòng 40-43:
     ```python
     text = (
         f"{nguoi_so_huu.mention} giờ là quản lý của {kenh.mention}, "
         f"chủ dòng tiền thu {cfg.owner_percent}% doanh thu."
     )
     ```
   - Cập nhật docstring cogs (dòng 1) nếu muốn

2. Trong `config/ids.json`:
   - Điền ID kênh `#công-ty` vào `channels.company`, ví dụ: `"company": [123456789012345678]`
   - ID lấy từ user sau khi copy từ Discord (bật Developer Mode, Right-click kênh → Copy ID)

3. Không sửa `core/helpers.py` hay `core/config.py` (đã hỗ trợ danh sách kênh qua `channel_ids`)

## Validation
- Chạy `python bot.py`, dùng `/taicauhinh` để nạp lại config
- Kiểm tra slash command mới `/traoquyenquanly` xuất hiện (lệnh cũ `/traoquyensohuu` mất sau sync toàn cục)
- Thực thi `/traoquyenquanly` → thông báo đúng format mention
- Thực thi `/chamcong` tại kênh `#công-ty` → thành công
- Thực thi `/chamcong` tại kênh khác → bị từ chối với thông báo "Lệnh này chỉ dùng được ở kênh công ty: <#ID>"

## Rollback
- Đổi ngược `name` trong `cogs/areas.py` và thông báo cũ
- Xóa ID khỏi `channels.company` trong `ids.json` (trở lại `[]`)
