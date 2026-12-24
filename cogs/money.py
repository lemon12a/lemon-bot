"""Tiền bạc của người chơi: /chi, /chuyentien, /lichsu."""
from datetime import datetime

import discord
from discord import app_commands
from discord.ext import commands

from core.db import AccountMissing, InsufficientFunds
from core.helpers import MAX_MONEY, deny, fmt, money, no_account
from core.services import cfg, db


class Money(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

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
            balance = db.spend(interaction.guild_id, interaction.user.id, so_tien, "chi", ly_do)
        except AccountMissing:
            return await no_account(interaction)
        except InsufficientFunds as e:
            return await deny(interaction, f"Không đủ tiền. Bạn có {fmt(e.balance)} {cfg.currency}.")
        await interaction.response.send_message(
            f"🛒 {interaction.user.mention} chi {money(so_tien)} cho: {ly_do}\n"
            f"Còn lại: {money(balance)}"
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
            return await deny(interaction, "Bạn không thể tự chuyển tiền cho mình.")
        if nguoi_nhan.bot:
            return await deny(interaction, "Không thể chuyển tiền cho bot.")
        try:
            balance = db.transfer(interaction.guild_id, interaction.user.id, nguoi_nhan.id, so_tien)
        except AccountMissing as e:
            if e.user_id == interaction.user.id:
                return await no_account(interaction)
            return await no_account(interaction, nguoi_nhan)
        except InsufficientFunds as e:
            return await deny(interaction, f"Không đủ tiền. Bạn có {fmt(e.balance)} {cfg.currency}.")
        await interaction.response.send_message(
            f"💸 {interaction.user.mention} đã chuyển {money(so_tien)} cho {nguoi_nhan.mention}.\n"
            f"Số dư của bạn: {money(balance)}"
        )

    @app_commands.command(name="lichsu", description="Xem 10 giao dịch gần nhất")
    @app_commands.guild_only()
    async def lichsu(self, interaction: discord.Interaction):
        if db.get_user(interaction.guild_id, interaction.user.id) is None:
            return await no_account(interaction)
        rows = db.history(interaction.guild_id, interaction.user.id, 10)
        if not rows:
            return await deny(interaction, "Chưa có giao dịch nào.")
        lines = []
        for r in rows:
            when = datetime.fromisoformat(r["created_at"]).astimezone(cfg.tz).strftime("%d/%m %H:%M")
            sign = "+" if r["amount"] > 0 else "-"
            lines.append(f"`{when}` {sign}{fmt(abs(r['amount']))} · {r['note'] or r['type']}")
        embed = discord.Embed(title="Lịch sử giao dịch", description="\n".join(lines), color=discord.Color.green())
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(Money(bot))
