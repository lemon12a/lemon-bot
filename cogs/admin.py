"""Lệnh dành cho mod/admin: /admin_dieuchinh và /taicauhinh."""
import discord
from discord import app_commands
from discord.ext import commands

from core.config import ConfigError
from core.db import AccountMissing, InsufficientFunds
from core.helpers import MAX_MONEY, deny, fmt, money, no_account, require_mod
from core.services import cfg, db


class Admin(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="admin_dieuchinh", description="(Mod/Admin) Cộng hoặc trừ tiền của một người")
    @app_commands.describe(
        nguoi_dung="Người bị điều chỉnh",
        so_tien="Số dương để cộng, số âm để trừ",
        ly_do="Bắt buộc ghi lý do",
    )
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def admin_dieuchinh(
        self,
        interaction: discord.Interaction,
        nguoi_dung: discord.Member,
        so_tien: app_commands.Range[int, -MAX_MONEY, MAX_MONEY],
        ly_do: app_commands.Range[str, 1, 100],
    ):
        if not await require_mod(interaction):
            return
        if so_tien == 0:
            return await deny(interaction, "Số tiền phải khác 0.")
        try:
            balance = db.adjust(
                interaction.guild_id, nguoi_dung.id, so_tien, f"Mod điều chỉnh: {ly_do}", interaction.user.id
            )
        except AccountMissing:
            return await no_account(interaction, nguoi_dung)
        except InsufficientFunds as e:
            return await deny(
                interaction, f"{nguoi_dung.mention} chỉ có {fmt(e.balance)} {cfg.currency}, không trừ được."
            )
        verb = "cộng" if so_tien > 0 else "trừ"
        await interaction.response.send_message(
            f"🛠️ Đã {verb} {money(abs(so_tien))} của {nguoi_dung.mention} ({ly_do}). "
            f"Số dư mới: {money(balance)}"
        )

    @app_commands.command(name="taicauhinh", description="(Mod/Admin) Nạp lại file config/economy.json")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def taicauhinh(self, interaction: discord.Interaction):
        if not await require_mod(interaction):
            return
        try:
            cfg.load()
        except ConfigError as e:
            return await deny(interaction, f"Không nạp được, giữ nguyên cấu hình cũ.\n{e}")
        await interaction.response.send_message(
            f"✅ Đã nạp lại cấu hình: {len(cfg.shifts)} ca, {len(cfg.ranks)} cấp bậc, "
            f"{len(cfg.enabled_services())} dịch vụ đang bật.",
            ephemeral=True,
        )


async def setup(bot: commands.Bot):
    await bot.add_cog(Admin(bot))
