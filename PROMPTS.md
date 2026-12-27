# Prompt cho lemon-bot (làm lần lượt, mỗi prompt một task, xong thì commit)

## 1. Nạp đúng các cog (Code)
> Trong bot.py: bỏ "cogs.apartment" khỏi EXTENSIONS, thêm "cogs.stats", bật intents.members. Không sửa gì khác. Sau đó nhắc tôi bật Server Members Intent trong Developer Portal và hướng dẫn thử /serverstats.

## 2. Quyền của mod (Plan)
> Người có role trong mod_role_names nhưng không có Manage Server mặc định không thấy /capvon, /admin_dieuchinh, /taicauhinh. Đề xuất các phương án, nêu ưu nhược. Chưa sửa code.

## 3. Docker (Code)
> Sửa Dockerfile để image có đủ core/, cogs/, config/, config.py. Hướng dẫn chạy với volume cho /app/data để không mất economy.db. Không đưa .env vào image.

## 4. CI và README (Code)
> Cho CI kiểm tra cú pháp và lint toàn bộ bot.py, config.py, core/, cogs/. Viết lại README theo đúng các lệnh hiện có. Tạo .env.example chỉ có tên biến, không có giá trị thật.

## 5. Kiểm thử phần tiền (Code)
> Viết test bằng unittest cho core/db.py, dùng database tạm: cấp vốn hai lần, chuyển quá số dư, người nhận chưa có tài khoản, chấm công trùng ca. Không sửa core/db.py; test nào fail thì báo cho tôi.

## 6. Tính năng căn hộ (Plan)
> Tôi muốn làm cogs/apartment.py dùng mục services và channels.apartment trong economy.json. Hỏi tôi về cách người chơi sử dụng trước, rồi lập kế hoạch. Chưa viết code.

## 7. Review trước khi commit (Ask)
> Xem diff hiện tại. Tìm lỗi giao dịch tiền, thiếu guild_id, thiếu kiểm tra quyền, chỗ quá 3 giây chưa defer, bí mật bị lộ. Chỉ báo cáo.
