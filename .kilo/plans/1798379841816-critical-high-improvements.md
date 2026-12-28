# Kế hoạch: đơn giản hóa lệnh /mua

## Mục tiêu
Bỏ hoàn toàn danh sách món có sẵn trong `/mua`. Lệnh chỉ còn mua tự nhập: tổng số tiền + nội dung. Không còn tham số `mon`, autocomplete, kiểm tra khu vực.

## Phạm vi file
- `cogs/shop.py`: bỏ `mon`, bỏ nhánh item, bỏ autocomplete `mon_autocomplete`, giữ `so_luong`? (không còn cần vì so_tien là tổng). Đơn giản hóa: `/mua so_tien noi_dung`.
- `config/economy.json` và `core/config.py`: có thể giữ `items` (dùng chỗ khác?) — kiểm tra. Nếu chỉ dùng cho /mua, có thể bỏ; nhưng AGENTS.md nói số liệu kinh tế trong economy.json. Để an toàn giữ `items` trong config (không xóa schema) nhưng không dùng. Hoặc xóa khóa `items` khỏi validate? Plan: giữ config, chỉ không dùng trong /mua.
- `cogs/help.py`: cập nhật mô tả /mua.

## Thay đổi chi tiết
- Signature: `/mua so_tien (bắt buộc) noi_dung (bắt buộc)`.
- Logic: total = so_tien; name = noi_dung; so_luong = 1 (hoặc bỏ). Gọi db.buy(guild, buyer, owner, here, name, 1, total).
- Giữ AccountMissing/InsufficientFunds xử lý như hiện tại.
- Bỏ `cfg.item`, area check, autocomplete.
- Giữ `MAX_MONEY` Range cho so_tien.

## Edge cases
- so_tien > MAX_MONEY bị Range chặn.
- Kênh chưa có người quản lý → tiền vào ví chủ (đã xử lý trong buy).
- buyer chưa có tài khoản → no_account.

## Validation
- compileall.
- Test /mua với so_tien + noi_dung, kiểm tra chia tiền theo percent kênh.
