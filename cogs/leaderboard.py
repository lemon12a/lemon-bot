"""Xếp hạng số dư: /xephang."""
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from core.helpers import deny, money
from core.services import db


class Leaderboard(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="xephang", description="Xếp hạng số dư cao nhất của server")
    @app_commands.describe(top="Số người xếp hạng (mặc định 10, tối đa 20)")
    @app_commands.guild_only()
    async def xephang(
        self,
        interaction: discord.Interaction,
        top: Optional[app_commands.Range[int, 1, 20]] = 10,
    ):
        gid = interaction.guild_id
        rows = db.top_balances(gid, top)
        if not rows:
            return await deny(interaction, "Chưa có ai có tài khoản.")
        lines = []
        for i, r in enumerate(rows, start=1):
            member = interaction.guild.get_member(r["user_id"])
            name = member.display_name if member else f"<@{r['user_id']}>"
            medal = "🥇" if i == 1 else "🥈" if i == 2 else "🥉" if i == 3 else f"{i}."
            lines.append(f"{medal} **{name}** — {money(r['balance'])}")
        embed = discord.Embed(
            title=f"Xếp hạng số dư (Top {len(rows)})",
            description="\n".join(lines),
            color=discord.Color.gold(),
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(Leaderboard(bot))
