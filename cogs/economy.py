"""Các lệnh tiền tệ: vốn khởi đầu, chấm công, chung cư, chuyển tiền."""
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from core.config import ConfigError, EconomyConfig
from core.db import (
    AccountExists,
    AccountMissing,
    AlreadyCheckedIn,
    EconomyDB,
    InsufficientFunds,
)

log = logging.getLogger("economy")

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DB_PATH = DATA_DIR / "economy.db"

MAX_MONEY = 1_000_000_000


class Economy(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.cfg = EconomyConfig()
        DATA_DIR.mkdir(exist_ok=True)
        self.db = EconomyDB(DB_PATH)

    def cog_unload(self):
        self.db.close()

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def fmt(n: int) -> str:
        return f"{n:,}".replace(",", ".")

    def money(self, n: int) -> str:
        return f"**{self.fmt(n)}** {self.cfg.currency}"

    def is_mod(self, member) -> bool:
        perms = member.guild_permissions
        if perms.administrator or perms.manage_guild:
            return True
        return any(self.cfg.is_mod_role(r.name) for r in member.roles)

    async def deny(self, interaction: discord.Interaction, text: str):
        await interaction.response.send_message(f"❌ {text}", ephemeral=True)

    async def require_mod(self, interaction: discord.Interaction) -> bool:
        if self.is_mod(interaction.user):
            return True
        await self.deny(interaction, "Lệnh này chỉ dành cho mod hoặc admin.")
        return False

    async def check_channel(self, interaction: discord.Interaction, key: str, label: str) -> bool:
        ids = self.cfg.channel_ids(key)
        if ids and interaction.channel_id not in ids:
            where = ", ".join(f"<#{i}>" for i in ids)
            await self.deny(interaction, f"Lệnh này chỉ dùng được ở {label}: {where}.")
            return False
        return True

    async def no_account(self, interaction: discord.Interaction, who: Optional[discord.abc.User] = None):
        if who is None or who.id == interaction.user.id:
            text = "Bạn chưa có tài khoản. Hãy nhờ mod hoặc admin dùng `/capvon` cho bạn."
        else:
            text = f"{who.mention} chưa có tài khoản."
        await self.deny(interaction, text)

    def today(self) -> str:
        return datetime.now(self.cfg.tz).strftime("%Y-%m-%d")

    # --------------------------------------------------------------- mod: vốn
        # ------------------------------------------------------------------ role
    def find_citizen_role(self, guild: discord.Guild) -> Optional[discord.Role]:
        cfg = self.cfg.citizen_role
        if not cfg:
            return None
        role = None
        if cfg.get("id"):
            role = guild.get_role(cfg["id"])
        if role is None and cfg.get("name"):
            role = discord.utils.get(guild.roles, name=cfg["name"])
        return role

    async def give_citizen_role(self, member: discord.Member):
        """Gán role công dân. Trả về (role, vừa_gán_xong, cảnh_báo)."""
        cfg = self.cfg.citizen_role
        if not cfg:
            return None, False, None  # không dùng tính năng role
        role = self.find_citizen_role(member.guild)
        if role is None:
            label = cfg.get("name") or cfg.get("id")
            return None, False, (
                f"Không tìm thấy role **{label}** trong server. "
                "Hãy kiểm tra lại tên hoặc ID role trong file cấu hình."
            )
        if role in member.roles:
            return role, False, None
        try:
            await member.add_roles(role, reason="Được cấp vốn khởi đầu")
        except discord.Forbidden:
            return role, False, (
                f"Bot không gán được role {role.mention}. Hãy bật quyền **Manage Roles** cho bot "
                "và kéo role của bot lên trên role này."
            )
        except discord.HTTPException:
            return role, False, f"Discord báo lỗi khi gán role {role.mention}, hãy cấp tay hoặc thử lại."
        return role, True, None

    @app_commands.command(name="capvon", description="(Mod/Admin) Cấp vốn khởi đầu cho người mới")
    @app_commands.describe(
        nguoi_dung="Người chơi nhận vốn",
        so_tien="Bỏ trống để dùng số tiền mặc định trong file cấu hình",
    )
    @app_commands.guild_only()
    async def capvon(
        self,
        interaction: discord.Interaction,
        nguoi_dung: discord.Member,
        so_tien: Optional[app_commands.Range[int, 0, MAX_MONEY]] = None,
    ):
        if not await self.require_mod(interaction):
            return
        if nguoi_dung.bot:
            return await self.deny(interaction, "Không thể cấp vốn cho bot.")
        amount = self.cfg.starting_balance if so_tien is None else so_tien
        try:
            self.db.open_account(interaction.guild_id, nguoi_dung.id, amount, interaction.user.id)
            created = True
        except AccountExists:
            created = False

        # Gán role gọi mạng nên có thể chậm, báo cho Discord biết bot đang xử lý.
        await interaction.response.defer(ephemeral=not created)
        role, added, warn = await self.give_citizen_role(nguoi_dung)

        if created:
            text = f"✅ Đã cấp {self.money(amount)} vốn khởi đầu cho {nguoi_dung.mention}."
            if added:
                text += f"\nĐã cấp role {role.mention}."
            if warn:
                text += f"\n⚠️ {warn}"
            return await interaction.followup.send(text)

        # Đã có tài khoản: không cấp vốn lần nữa, nhưng bổ sung role nếu còn thiếu.
        text = f"❌ {nguoi_dung.mention} đã được cấp vốn rồi, mỗi người chỉ một lần."
        if added:
            text += f"\nĐã bổ sung role {role.mention} cho người này."
        if warn:
            text += f"\n⚠️ {warn}"
        await interaction.followup.send(text, ephemeral=True)

    # ------------------------------------------------------------------- ví
    @app_commands.command(name="vi", description="Xem số dư, cấp bậc và số ca đã làm")
    @app_commands.describe(nguoi_dung="Chỉ mod/admin mới xem được ví người khác")
    @app_commands.guild_only()
    async def vi(self, interaction: discord.Interaction, nguoi_dung: Optional[discord.Member] = None):
        target = nguoi_dung or interaction.user
        if target.id != interaction.user.id and not self.is_mod(interaction.user):
            return await self.deny(interaction, "Bạn chỉ xem được ví của chính mình.")
        row = self.db.get_user(interaction.guild_id, target.id)
        if row is None:
            return await self.no_account(interaction, target)

        total = row["total_shifts"]
        rank = self.cfg.rank_for(total)
        nxt = self.cfg.next_rank(total)
        done_today = self.db.checkins_on(interaction.guild_id, target.id, self.today())

        embed = discord.Embed(title=f"Ví của {target.display_name}", color=discord.Color.gold())
        embed.add_field(name="Số dư", value=self.money(row["balance"]), inline=False)
        embed.add_field(name="Cấp bậc", value=rank["name"])
        embed.add_field(name="Lương mỗi ca", value=self.money(rank["salary_per_shift"]))
        embed.add_field(name="Tổng số ca", value=self.fmt(total))
        embed.add_field(
            name="Hôm nay", value=f"{done_today}/{self.cfg.max_checkins_per_day} ca"
        )
        if nxt:
            embed.add_field(
                name="Thăng chức",
                value=f"Còn {self.fmt(nxt['min_shifts'] - total)} ca nữa lên **{nxt['name']}**",
                inline=False,
            )
        else:
            embed.set_footer(text="Đã đạt cấp bậc cao nhất")
        await interaction.response.send_message(embed=embed, ephemeral=True)

    # -------------------------------------------------------------- công ty
    @app_commands.command(name="chamcong", description="Chấm công ở công ty để nhận lương ca hiện tại")
    @app_commands.guild_only()
    async def chamcong(self, interaction: discord.Interaction):
        if not await self.check_channel(interaction, "company", "kênh công ty"):
            return
        gid, uid = interaction.guild_id, interaction.user.id
        if self.db.get_user(gid, uid) is None:
            return await self.no_account(interaction)

        now = datetime.now(self.cfg.tz)
        shift = self.cfg.current_shift(now.strftime("%H:%M"))
        if shift is None:
            lines = "\n".join(f"• {s['name']}: {s['start']} – {s['end']}" for s in self.cfg.shifts)
            return await self.deny(interaction, f"Công ty đang đóng cửa. Các ca làm việc:\n{lines}")

        try:
            res = self.db.checkin(
                gid,
                uid,
                now.strftime("%Y-%m-%d"),
                shift["id"],
                lambda total: self.cfg.rank_for(total)["salary_per_shift"],
            )
        except AlreadyCheckedIn:
            return await self.deny(interaction, f"Bạn đã chấm công **{shift['name']}** rồi, hãy quay lại ca sau.")

        old_rank = self.cfg.rank_for(res["old_total"])
        new_rank = self.cfg.rank_for(res["new_total"])
        text = (
            f"💼 {interaction.user.mention} chấm công **{shift['name']}**, "
            f"nhận {self.money(res['salary'])}.\n"
            f"Số dư: {self.money(res['balance'])} · Hôm nay: "
            f"{res['today_count']}/{self.cfg.max_checkins_per_day} ca"
        )
        if new_rank["name"] != old_rank["name"]:
            text += (
                f"\n🎉 Chúc mừng, bạn được thăng chức lên **{new_rank['name']}**! "
                f"Lương mỗi ca giờ là {self.money(new_rank['salary_per_shift'])}."
            )
        await interaction.response.send_message(text)

    # ------------------------------------------------------------- chung cư
    @app_commands.command(name="dichvu", description="Xem bảng giá dịch vụ ở chung cư")
    @app_commands.guild_only()
    async def dichvu(self, interaction: discord.Interaction):
        if not await self.check_channel(interaction, "apartment", "kênh chung cư"):
            return
        services = self.cfg.enabled_services()
        if not services:
            return await self.deny(interaction, "Hiện chưa có dịch vụ nào.")
        lines = [f"• **{s['name']}**: {self.money(s['price'])}" for s in services]
        embed = discord.Embed(
            title="Dịch vụ chung cư",
            description="\n".join(lines),
            color=discord.Color.blue(),
        )
        embed.set_footer(text="Dùng /mua để trả tiền cho dịch vụ")
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="mua", description="Trả tiền để dùng một dịch vụ ở chung cư")
    @app_commands.describe(dich_vu="Chọn dịch vụ")
    @app_commands.guild_only()
    async def mua(self, interaction: discord.Interaction, dich_vu: str):
        if not await self.check_channel(interaction, "apartment", "kênh chung cư"):
            return
        service = self.cfg.service(dich_vu)
        if service is None:
            return await self.deny(interaction, "Không tìm thấy dịch vụ này, hãy chọn từ danh sách gợi ý.")
        try:
            balance = self.db.spend(
                interaction.guild_id, interaction.user.id, service["price"], "dichvu", service["name"]
            )
        except AccountMissing:
            return await self.no_account(interaction)
        except InsufficientFunds as e:
            return await self.deny(
                interaction,
                f"Không đủ tiền. {service['name']} giá {self.fmt(service['price'])}, "
                f"bạn có {self.fmt(e.balance)} {self.cfg.currency}.",
            )
        await interaction.response.send_message(
            f"🏢 {interaction.user.mention} đã dùng **{service['name']}** "
            f"({self.money(service['price'])}). Còn lại: {self.money(balance)}"
        )

    @mua.autocomplete("dich_vu")
    async def mua_autocomplete(self, interaction: discord.Interaction, current: str):
        current = current.lower()
        return [
            app_commands.Choice(name=f"{s['name']} - {self.fmt(s['price'])}", value=s["id"])
            for s in self.cfg.enabled_services()
            if current in s["name"].lower()
        ][:25]

    # ------------------------------------------------------- chi tiêu / chuyển
    @app_commands.command(name="chi", description="Chi tiền cho vật phẩm hoặc việc chưa có trong hệ thống")
    @app_commands.describe(so_tien="Số tiền chi", ly_do="Chi cho việc gì")
    @app_commands.guild_only()
    async def chi(
        self,
        interaction: discord.Interaction,
        so_tien: app_commands.Range[int, 1, MAX_MONEY],
        ly_do: app_commands.Range[str, 1, 100],
    ):
        try:
            balance = self.db.spend(interaction.guild_id, interaction.user.id, so_tien, "chi", ly_do)
        except AccountMissing:
            return await self.no_account(interaction)
        except InsufficientFunds as e:
            return await self.deny(
                interaction, f"Không đủ tiền. Bạn có {self.fmt(e.balance)} {self.cfg.currency}."
            )
        await interaction.response.send_message(
            f"🛒 {interaction.user.mention} chi {self.money(so_tien)} cho: {ly_do}\n"
            f"Còn lại: {self.money(balance)}"
        )

    @app_commands.command(name="chuyentien", description="Chuyển tiền cho người chơi khác")
    @app_commands.describe(nguoi_nhan="Người nhận tiền", so_tien="Số tiền chuyển")
    @app_commands.guild_only()
    async def chuyentien(
        self,
        interaction: discord.Interaction,
        nguoi_nhan: discord.Member,
        so_tien: app_commands.Range[int, 1, MAX_MONEY],
    ):
        if nguoi_nhan.id == interaction.user.id:
            return await self.deny(interaction, "Bạn không thể tự chuyển tiền cho mình.")
        if nguoi_nhan.bot:
            return await self.deny(interaction, "Không thể chuyển tiền cho bot.")
        try:
            balance = self.db.transfer(interaction.guild_id, interaction.user.id, nguoi_nhan.id, so_tien)
        except AccountMissing as e:
            if e.user_id == interaction.user.id:
                return await self.no_account(interaction)
            return await self.no_account(interaction, nguoi_nhan)
        except InsufficientFunds as e:
            return await self.deny(
                interaction, f"Không đủ tiền. Bạn có {self.fmt(e.balance)} {self.cfg.currency}."
            )
        await interaction.response.send_message(
            f"💸 {interaction.user.mention} đã chuyển {self.money(so_tien)} cho {nguoi_nhan.mention}.\n"
            f"Số dư của bạn: {self.money(balance)}"
        )

    @app_commands.command(name="lichsu", description="Xem 10 giao dịch gần nhất")
    @app_commands.guild_only()
    async def lichsu(self, interaction: discord.Interaction):
        if self.db.get_user(interaction.guild_id, interaction.user.id) is None:
            return await self.no_account(interaction)
        rows = self.db.history(interaction.guild_id, interaction.user.id, 10)
        if not rows:
            return await self.deny(interaction, "Chưa có giao dịch nào.")
        lines = []
        for r in rows:
            when = datetime.fromisoformat(r["created_at"]).astimezone(self.cfg.tz).strftime("%d/%m %H:%M")
            sign = "+" if r["amount"] > 0 else "-"
            lines.append(f"`{when}` {sign}{self.fmt(abs(r['amount']))} · {r['note'] or r['type']}")
        embed = discord.Embed(title="Lịch sử giao dịch", description="\n".join(lines), color=discord.Color.green())
        await interaction.response.send_message(embed=embed, ephemeral=True)

    # ------------------------------------------------------------- mod: khác
    @app_commands.command(name="admin_dieuchinh", description="(Mod/Admin) Cộng hoặc trừ tiền của một người")
    @app_commands.describe(
        nguoi_dung="Người bị điều chỉnh",
        so_tien="Số dương để cộng, số âm để trừ",
        ly_do="Bắt buộc ghi lý do",
    )
    @app_commands.guild_only()
    async def admin_dieuchinh(
        self,
        interaction: discord.Interaction,
        nguoi_dung: discord.Member,
        so_tien: app_commands.Range[int, -MAX_MONEY, MAX_MONEY],
        ly_do: app_commands.Range[str, 1, 100],
    ):
        if not await self.require_mod(interaction):
            return
        if so_tien == 0:
            return await self.deny(interaction, "Số tiền phải khác 0.")
        try:
            balance = self.db.adjust(
                interaction.guild_id, nguoi_dung.id, so_tien, f"Mod điều chỉnh: {ly_do}", interaction.user.id
            )
        except AccountMissing:
            return await self.no_account(interaction, nguoi_dung)
        except InsufficientFunds as e:
            return await self.deny(
                interaction, f"{nguoi_dung.mention} chỉ có {self.fmt(e.balance)} {self.cfg.currency}, không trừ được."
            )
        verb = "cộng" if so_tien > 0 else "trừ"
        await interaction.response.send_message(
            f"🛠️ Đã {verb} {self.money(abs(so_tien))} của {nguoi_dung.mention} ({ly_do}). "
            f"Số dư mới: {self.money(balance)}"
        )

    @app_commands.command(name="taicauhinh", description="(Mod/Admin) Nạp lại file config/economy.json")
    @app_commands.guild_only()
    async def taicauhinh(self, interaction: discord.Interaction):
        if not await self.require_mod(interaction):
            return
        try:
            self.cfg.load()
        except ConfigError as e:
            return await self.deny(interaction, f"Không nạp được, giữ nguyên cấu hình cũ.\n{e}")
        await interaction.response.send_message(
            f"✅ Đã nạp lại cấu hình: {len(self.cfg.shifts)} ca, {len(self.cfg.ranks)} cấp bậc, "
            f"{len(self.cfg.enabled_services())} dịch vụ đang bật.",
            ephemeral=True,
        )


async def setup(bot: commands.Bot):
    await bot.add_cog(Economy(bot))
