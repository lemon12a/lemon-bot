# Kế hoạch: kho bạc tập trung cho /mua

## Mục tiêu
- Thêm một tài khoản kho bạc duy nhất cho server (guild), gom toàn bộ dòng tiền từ `/mua`.
- Mọi giao dịch mua (kể cả owner tự mua) đều trỏ vào kho bạc; owner không còn nhận `owner_cut` trực tiếp.
- Quản lý (contractor) vẫn nhận phần `total - cut`; phần `cut` của owner nằm lại trong kho bạc.
- Owner có lệnh xem số dư kho bạc và rút từ kho bạc sang ví cá nhân (chỉ owner, chỉ tự mình).

## Quyết định đã chốt
- Một kho bạc mỗi guild (server), không tách theo kênh. Bot chỉ dùng một server.
- Mọi `/mua` đi qua kho bạc; contractor nhận ngay phần của mình; `owner_cut` nằm lại kho bạc.
- Không backfill dữ liệu cũ; kho bạc bắt đầu từ 0. `/doanhthu` vẫn là số liệu tích lũy (accrual) và có thể lớn hơn kho bạc + số đã rút.
- Chỉ owner được xem/rút kho bạc; chỉ rút cho chính owner (không chuyển cho người khác).
- Ngoài phạm vi: nạp tiền cá nhân -> kho bạc, rút cho người khác, kho bạc theo kênh, hoàn tiền/void, thay đổi schema `users`/`sales`/`areas`.

## Hiện trạng
- `core/db.py:239-268` `buy()`: buyer `-total`; owner `+cut`; contractor `+(total-cut)`. Kênh không có quản lý thì `cut = total`; owner tự mua nên `-total + total = 0`.
- Chỉ `cogs/shop.py` gọi `db.buy` (đã kiểm tra).
- Schema hiện có: `users`, `areas`, `sales`, `transactions`, `checkins`. Không sửa các bảng này; thêm bảng mới.

## Mô hình dữ liệu
Thêm vào `SCHEMA`:
```sql
CREATE TABLE IF NOT EXISTS treasuries (
    guild_id INTEGER PRIMARY KEY,
    balance INTEGER NOT NULL DEFAULT 0 CHECK (balance >= 0),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS treasury_transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    sale_id INTEGER,
    delta INTEGER NOT NULL, -- + vào, - ra
    reason TEXT NOT NULL,   -- doanhthu | chi_thau | tru_kho_bac
    actor_id INTEGER,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_treasury_tx ON treasury_transactions (guild_id, id DESC);
```
- Invariant: `treasuries.balance = SUM(treasury_transactions.delta)` theo guild.
- Với sale sau deployment: `treasury.balance ≈ SUM(sales.owner_cut) - SUM(rut_kho_bac)`, vì mọi contractor_share đều được trả (kể cả khi contractor là người mua). Dữ liệu cũ không tính.
- `sale_id` trỏ `sales.id` cho các dòng do sale tạo; dòng rút kho bạc để `NULL`.

## Luồng `/mua` mới
Trong `with self.tx()`:
1. Tìm area theo channel; `contractor_id = area.contractor_id` hoặc `None`; `cut = total * owner_percent // 100` nếu area, else `total`; `contractor_share = total - cut`.
2. buyer `-total` (ghi `transactions` type `mua`).
3. Đảm bảo owner account tồn tại (nếu thiếu, tạo 0đ, không cộng tiền) — giữ hành vi hiện tại để owner rút được.
4. Đảm bảo treasury tồn tại (0 nếu chưa).
5. `INSERT INTO sales` để có `sale_id`.
6. Treasury `+total` (ledger `+total`, reason `doanhthu`, `sale_id`).
7. Nếu `contractor_id` không NULL và `contractor_share > 0`: treasury `-contractor_share` (ledger `-contractor_share`, reason `chi_thau`, `sale_id`); contractor `+contractor_share` (transactions `banhang`). Nếu contractor == buyer, vẫn trả cho họ; net cá nhân `-cut`, như hiện tại.
8. `cut` của owner nằm lại treasury (không `_change` owner).
9. Trả về `balance` của buyer, `contractor_id`, `owner_cut`, `contractor_share` (giữ key cũ, thêm `contractor_share`).

Kịch bản kiểm tra:
- Người thứ 3, không quản lý: buyer `-total`; treasury `+total`; owner personal không đổi.
- Người thứ 3, có quản lý C: buyer `-total`; C `+total-cut`; treasury `+cut`; owner personal không đổi.
- Owner mua, không quản lý: owner `-total`; treasury `+total`; hết net-zero.
- Owner mua, có quản lý C != owner: owner `-total`; C `+total-cut`; treasury `+cut`; owner personal giảm đúng `total`.
- Contractor C mua, C != owner: C `-total + (total-cut) = -cut`; treasury `+cut`; owner personal `+cut`; net C giữ như hiện tại.
- Owner mua và cũng là contractor (C == owner): owner `-total + (total-cut) = -cut`; treasury `+cut`; tổng tài sản owner không đổi, personal giảm `cut` (tách owner_share và manager_share).
- Nếu account contractor thiếu: `_change` ném `AccountMissing`, rollback toàn bộ (buyer không bị trừ, sale/kho bạc không thay đổi).
- Treasury không áp `cfg.max_money` (số dư nội bộ); lệnh rút vẫn Range `1..MAX_MONEY` và kiểm tra balance.

## Lệnh kho bạc (mới)
Tạo `cogs/treasury.py`, thêm `cogs.treasury` vào `EXTENSIONS` trong `bot.py`.
- `/khobac`: owner-only, guild_only, ephemeral; hiển thị số dư kho bạc và gần đây 10 giao dịch `treasury_transactions` (delta, reason, actor/sale). Nếu chưa có row thì 0.
- `/rutkhobac so_tien`: owner-only, guild_only; `so_tien` Range `1..MAX_MONEY`. Trong tx:
  - ensure treasury; nếu `amount > balance` thì deny kèm balance, không sửa gì.
  - treasury `-= amount` (ledger `-amount`, reason `tru_kho_bac`, `sale_id NULL`, actor owner).
  - owner `+amount` qua `_change` (type `rut_kho_bac`, note "Rút từ kho bạc", actor owner); nếu vượt `max_money` thì `MoneyLimitExceeded`, rollback, treasury không đổi.
  - Trả balance cá nhân mới và treasury còn lại; log vào kênh log.
- Quyền: dùng `is_owner` runtime, không dùng `default_permissions(manage_guild=True)` (tránh owner không thấy lệnh; AGENTS vấn đề 5).
- Tên lệnh đề xuất: `/khobac`, `/rutkhobac` (tiếng Việt không dấu, chữ thường, nối chữ). Nếu muốn tên khác, đổi trước khi code.
- `/sodu`, `/doanhthu` không đổi thuật toán; `/doanhthu` vẫn accrual. Có thể ghi chú trong `/khobac` rằng số dư là tiền mặt, `/doanhthu` là quyền lợi tích lũy chưa trừ đã rút.

## Cập nhật tin nhắn/log ở `/mua`
- Không có quản lý: "Kênh chưa có quản lý, tiền vào kho bạc." (thay "tiền vào ví chủ").
- Có quản lý: "Quản lý <@C> nhận X; phần chủ Y đã vào kho bạc." (thay "chủ thu Y").
- Nếu buyer là owner: thêm "Phần chủ của bạn đã vào kho bạc."; response vẫn hiển thị số dư cá nhân của buyer.
- Log: ghi total, contractor nhận, `owner_cut` vào kho bạc, treasury balance sau giao dịch (nếu lấy được); lỗi log không rollback.

## Migration / rollout
1. Backup trước: dừng bot (hoặc dùng SQLite backup), copy `data/economy.db` và `economy.db-wal`/`-shm` (nếu có) vào `data/backups/...`.
2. Deploy code; `SCHEMA` additive tạo 2 bảng mới; dữ liệu cũ không đổi; treasury row được tạo khi có giao dịch đầu tiên (hoặc ensure 0).
3. Không migrate/sao tiền dư owner cũ vào kho bạc. Lý do: owner balance gồm lương/chuyển khoản/điều chỉnh và có thể đã chi; chỉ chuyển `owner_cut` historical là suy luận không an toàn. `/doanhthu` cũ vẫn là accrual; nếu sau này muốn backfill, làm migration riêng có backup và review.
4. Kiểm tra sau deploy: bảng tồn tại; `/mua` người khác ở kênh chưa có quản lý -> treasury tăng `total`, owner personal không đổi; `/mua` owner -> owner personal giảm `total`, treasury tăng; `/khobac`, `/rutkhobac`.

## Failure modes / lưu ý
- Mọi thay đổi balance trong `with self.tx()`; dùng `_change` cho user, `_change_treasury` cho treasury, ghi ledger cùng tx; rollback nếu lỗi.
- Rút vượt treasury hoặc owner vượt `max_money`: deny/rollback, không có thay đổi bán toàn.
- Contractor account missing: sale rollback; message nên nói "Người quản lý kênh này chưa có tài khoản" (hiện tại nói "Người sở hữu..." — cập nhật giúp).
- Concurrency: `BEGIN IMMEDIATE` đã có; treasury update và sale nằm cùng tx.
- Treasury balance không bị `max_money` cắt; nếu business muốn hạn chế, thêm config/rules sau.
- Đừng dùng `INSERT OR IGNORE` cho treasury rồi tưởng đã cập nhật; dùng upsert/update rõ ràng trong tx.
- `/doanhthu` không phải số dư kho bạc; tránh nhầm với "chủ thu".
- Tên lệnh/quyền owner-only cần test trên Discord thật; không thể kiểm tra bằng unit test.

## Validation
- `python -m compileall -q bot.py config.py core cogs`.
- Test với DB tạm (`ECONOMY_DATA_DIR` temp), không dùng data thật:
  - 6 kịch bản buy ở trên; kiểm tra balance buyer/owner/contractor, `treasury.balance`, `SUM(treasury_transactions.delta)`, `sales.owner_cut`.
  - Rút: thành công; vượt treasury; owner vượt `max_money`; non-owner; account missing.
  - Rollback: force lỗi (contractor missing / max money) và xác nhận không thay đổi bán toàn.
  - Kiểm tra invariant sau mỗi bước.
- Manual Discord: `/mua` ở kênh chưa có quản lý (người khác và owner), `/mua` ở kênh có quản lý, `/khobac`, `/rutkhobac` thành công/quá số/chỉ owner, `/lichsu`, `/doanhthu`, log channel. Ghi rõ phần chưa kiểm tra được nếu không có guild/token thật.

## Out of scope
- Backfill historical sales/owner balances.
- Nạp tiền cá nhân -> kho bạc; rút cho người khác; kho bạc theo kênh; hoàn tiền/void; thay đổi schema `users`/`sales`/`areas`; stats; items.
