"""Tài khoản: /capvon (mod) và /sodu."""
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from core.db import AccountExists
from core.helpers import MAX_MONEY, deny, fmt, is_mod, money, no_account, remember, require_mod, today
from core.logs import send_log
from core.roles import give_citizen_role
from core.services import cfg, db


class Account(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="capvon", description="(Mod/Admin) Cấp vốn khởi đầu cho người mới")
    @app_commands.describe(
        nguoi_dung="Người chơi nhận vốn",
        so_tien="Bỏ trống để dùng số tiền mặc định trong file cấu hình",
    )
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def capvon(
        self,
        interaction: discord.Interaction,
        nguoi_dung: discord.Member,
        so_tien: Optional[app_commands.Range[int, 0, MAX_MONEY]] = None,
    ):
        if not await require_mod(interaction):
            return
        if nguoi_dung.bot:
            return await deny(interaction, "Không thể cấp vốn cho bot.")
        amount = cfg.starting_balance if so_tien is None else so_tien
        try:
            db.open_account(interaction.guild_id, nguoi_dung.id, amount, interaction.user.id)
            created = True
        except AccountExists:
            created = False
        remember(interaction.guild_id, nguoi_dung)

        # Gán role gọi mạng nên có thể chậm, báo cho Discord biết bot đang xử lý.
        await interaction.response.defer(ephemeral=not created)
        role, added, warn = await give_citizen_role(nguoi_dung)

        if created:
            text = f"✅ Đã cấp {money(amount)} vốn khởi đầu cho {nguoi_dung.mention}."
            if added:
                text += f"\nĐã cấp role {role.mention}."
            if warn:
                text += f"\n⚠️ {warn}"
            await interaction.followup.send(text)
            return await send_log(
                self.bot, "Cấp vốn",
                f"{interaction.user.mention} cấp {money(amount)} cho {nguoi_dung.mention}.",
            )

        # Đã có tài khoản: không cấp vốn lần nữa, nhưng bổ sung role nếu còn thiếu.
        text = f"❌ {nguoi_dung.mention} đã được cấp vốn rồi, mỗi người chỉ một lần."
        if added:
            text += f"\nĐã bổ sung role {role.mention} cho người này."
        if warn:
            text += f"\n⚠️ {warn}"
        await interaction.followup.send(text, ephemeral=True)

    @app_commands.command(name="sodu", description="Xem số dư, cấp bậc và số ca đã làm")
    @app_commands.describe(nguoi_dung="Chỉ mod/admin mới xem được số dư người khác")
    @app_commands.guild_only()
    async def sodu(self, interaction: discord.Interaction, nguoi_dung: Optional[discord.Member] = None):
        target = nguoi_dung or interaction.user
        if target.id != interaction.user.id and not is_mod(interaction.user):
            return await deny(interaction, "Bạn chỉ xem được số dư của chính mình.")
        row = db.get_user(interaction.guild_id, target.id)
        if row is None:
            return await no_account(interaction, target)

        remember(interaction.guild_id, target)
        total = row["total_shifts"]
        rank = cfg.rank_for(total)
        nxt = cfg.next_rank(total)
        done_today = db.checkins_on(interaction.guild_id, target.id, today())

        embed = discord.Embed(title=f"Số dư của {target.display_name}", color=discord.Color.gold())
        embed.add_field(name="Số dư", value=money(row["balance"]), inline=False)
        embed.add_field(name="Cấp bậc", value=rank["name"])
        embed.add_field(name="Lương mỗi ca", value=money(rank["salary_per_shift"]))
        embed.add_field(name="Tổng số ca", value=fmt(total))
        embed.add_field(name="Hôm nay", value=f"{done_today}/{cfg.max_checkins_per_day} ca")
        if nxt:
            embed.add_field(
                name="Thăng chức",
                value=f"Còn {fmt(nxt['min_shifts'] - total)} ca nữa lên **{nxt['name']}**",
                inline=False,
            )
        else:
            embed.set_footer(text="Đã đạt cấp bậc cao nhất")
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(Account(bot))
