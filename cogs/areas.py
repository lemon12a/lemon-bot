"""Quyền sở hữu kênh: /traoquyenquanly, /thuhoiquyensohuu, /dsquyensohuu, /doanhthu."""
from datetime import datetime, timedelta, timezone
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from core.db import AccountMissing
from core.helpers import deny, fmt, is_mod, is_owner, money, no_account, remember, require_mod
from core.logs import send_log
from core.services import cfg, db


class Areas(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="traoquyenquanly", description="(Mod/Admin) Trao quyền quản lý một kênh")
    @app_commands.describe(kenh="Kênh được trao", nguoi_so_huu="Người sở hữu mới")
    @app_commands.rename(kenh="kênh", nguoi_so_huu="người_sở_hữu")
    @app_commands.guild_only()
    async def traoquyenquanly(
        self,
        interaction: discord.Interaction,
        kenh: discord.TextChannel,
        nguoi_so_huu: discord.Member,
    ):
        if not await require_mod(interaction):
            return
        if nguoi_so_huu.bot:
            return await deny(interaction, "Không thể trao quyền sở hữu cho bot.")
        if kenh.id in cfg.channel_ids("cong_ty"):
            return await deny(interaction, "Công ty là tài sản công, không trao quyền sở hữu được.")
        try:
            db.set_area(interaction.guild_id, kenh.id, nguoi_so_huu.id, cfg.owner_percent)
        except AccountMissing:
            return await no_account(interaction, nguoi_so_huu)
        remember(interaction.guild_id, nguoi_so_huu)
        text = (
            f"{nguoi_so_huu.mention} giờ là quản lý của {kenh.mention}, "
            f"chủ dòng tiền thu {cfg.owner_percent}% doanh thu."
        )
        await interaction.response.send_message(f"✅ {text}")
        await send_log(self.bot, "Trao quyền sở hữu", f"{interaction.user.mention}: {text}")

    @app_commands.command(name="thuhoiquyensohuu", description="(Mod/Admin) Thu hồi quyền sở hữu kênh")
    @app_commands.rename(kenh="kênh")
    @app_commands.guild_only()
    async def thuhoiquyensohuu(self, interaction: discord.Interaction, kenh: discord.TextChannel):
        if not await require_mod(interaction):
            return
        if not db.remove_area(interaction.guild_id, kenh.id):
            return await deny(interaction, "Kênh này chưa có người sở hữu.")
        text = f"Đã thu hồi quyền sở hữu {kenh.mention}."
        await interaction.response.send_message(f"✅ {text}")
        await send_log(self.bot, "Thu hồi quyền sở hữu", f"{interaction.user.mention}: {text}")

    @app_commands.command(name="dsquyensohuu", description="(Mod/Admin) Xem các kênh đã có người sở hữu")
    @app_commands.guild_only()
    async def dsquyensohuu(self, interaction: discord.Interaction):
        if not await require_mod(interaction):
            return
        rows = db.list_areas(interaction.guild_id)
        if not rows:
            return await deny(interaction, "Chưa có kênh nào có người sở hữu.")
        lines = [
            f"<#{r['channel_id']}>: <@{r['contractor_id']}> (thu {r['owner_percent']}%)" for r in rows
        ]
        await interaction.response.send_message("\n".join(lines)[:2000], ephemeral=True)

    @app_commands.command(name="doanhthu", description="Xem doanh thu theo kênh")
    @app_commands.describe(so_ngay="Chỉ tính N ngày gần nhất, bỏ trống là tất cả")
    @app_commands.guild_only()
    async def doanhthu(
        self, interaction: discord.Interaction, so_ngay: Optional[app_commands.Range[int, 1, 365]] = None
    ):
        see_all = is_owner(interaction.user) or is_mod(interaction.user)
        since = None
        if so_ngay:
            since = (datetime.now(timezone.utc) - timedelta(days=so_ngay)).isoformat(timespec="seconds")
        rows = db.revenue(interaction.guild_id, None if see_all else interaction.user.id, since)
        if not rows:
            return await deny(interaction, "Chưa có doanh thu nào.")

        lines = []
        for r in rows:
            where = f"<#{r['channel_id']}>" if r["channel_id"] else "Không rõ kênh"
            who = f"<@{r['contractor_id']}>" if r["contractor_id"] else "chưa có người sở hữu"
            lines.append(
                f"{where} ({who}): {fmt(r['orders'])} đơn, {money(r['total'])}, "
                f"chủ thu {money(r['owner_cut'])}"
            )
        title = f"Doanh thu {so_ngay} ngày qua" if so_ngay else "Doanh thu từ trước đến nay"
        embed = discord.Embed(title=title, description="\n".join(lines)[:4000], color=discord.Color.gold())
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(Areas(bot))