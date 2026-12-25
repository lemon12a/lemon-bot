"""Khu thầu: /thau (chủ dòng tiền) và /doanhthu."""
from datetime import datetime, timedelta, timezone
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from core.db import AccountMissing
from core.helpers import deny, fmt, is_mod, is_owner, money, no_account, remember
from core.logs import send_log
from core.services import cfg, db


class Areas(commands.Cog):
    thau = app_commands.Group(
        name="thau",
        description="(Mod/Admin) Khu thầu: giao, thuhoi, danhsach",
        guild_only=True,
        default_permissions=discord.Permissions(manage_guild=True),
    )

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @staticmethod
    def area_name(guild: discord.Guild, category_id) -> str:
        if category_id is None:
            return "Ngoài khu"
        category = guild.get_channel(category_id)
        return category.name if category else f"Khu đã xoá ({category_id})"

    @thau.command(name="giao", description="Giao một khu cho người thầu")
    @app_commands.describe(khu="Category của khu", nguoi="Người thầu", ti_le="% doanh thu bạn thu")
    async def giao(
        self,
        interaction: discord.Interaction,
        khu: discord.CategoryChannel,
        nguoi: discord.Member,
        ti_le: Optional[app_commands.Range[int, 0, 100]] = None,
    ):
        if not is_owner(interaction.user):
            return await deny(interaction, "Chỉ chủ dòng tiền (`owner_id`) mới dùng được lệnh này.")
        if nguoi.bot:
            return await deny(interaction, "Không thể giao khu cho bot.")
        if khu.id == cfg.area_id("cong_ty"):
            return await deny(interaction, "Công ty là tài sản công, không thầu được.")
        percent = cfg.owner_percent if ti_le is None else ti_le
        try:
            db.set_area(interaction.guild_id, khu.id, nguoi.id, percent)
        except AccountMissing:
            return await no_account(interaction, nguoi)
        remember(interaction.guild_id, nguoi)
        text = f"Khu **{khu.name}** giao cho {nguoi.mention}, bạn thu {percent}% doanh thu."
        await interaction.response.send_message(f"✅ {text}")
        await send_log(self.bot, "Giao thầu", text)

    @thau.command(name="thuhoi", description="Thu hồi khu đang thầu")
    async def thuhoi(self, interaction: discord.Interaction, khu: discord.CategoryChannel):
        if not is_owner(interaction.user):
            return await deny(interaction, "Chỉ chủ dòng tiền (`owner_id`) mới dùng được lệnh này.")
        if not db.remove_area(interaction.guild_id, khu.id):
            return await deny(interaction, "Khu này chưa có người thầu.")
        text = f"Đã thu hồi khu **{khu.name}**."
        await interaction.response.send_message(f"✅ {text}")
        await send_log(self.bot, "Thu hồi khu", text)

    @thau.command(name="danhsach", description="Xem các khu đang được thầu")
    async def danhsach(self, interaction: discord.Interaction):
        if not is_owner(interaction.user) and not is_mod(interaction.user):
            return await deny(interaction, "Lệnh này chỉ dành cho mod hoặc admin.")
        rows = db.list_areas(interaction.guild_id)
        if not rows:
            return await deny(interaction, "Chưa có khu nào được thầu.")
        lines = [
            f"**{self.area_name(interaction.guild, r['category_id'])}**: "
            f"<@{r['contractor_id']}> (thu {r['owner_percent']}%)"
            for r in rows
        ]
        await interaction.response.send_message("\n".join(lines)[:2000], ephemeral=True)

    @app_commands.command(name="doanhthu", description="Xem doanh thu khu thầu")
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
            who = f"<@{r['contractor_id']}>" if r["contractor_id"] else "chưa thầu"
            lines.append(
                f"**{self.area_name(interaction.guild, r['category_id'])}** ({who}): "
                f"{fmt(r['orders'])} đơn, {money(r['total'])}, chủ thu {money(r['owner_cut'])}"
            )
        title = f"Doanh thu {so_ngay} ngày qua" if so_ngay else "Doanh thu từ trước đến nay"
        embed = discord.Embed(title=title, description="\n".join(lines)[:4000], color=discord.Color.gold())
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(Areas(bot))
