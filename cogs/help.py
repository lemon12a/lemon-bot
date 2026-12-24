"""Lệnh /lenh: danh sách lệnh, tự lấy từ tất cả các cog."""
import discord
from discord import app_commands
from discord.ext import commands

from core.helpers import is_mod


class Help(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    def help_lines(self, show_mod: bool):
        """Thêm lệnh mới ở bất kỳ cog nào thì /lenh tự cập nhật.
        Lệnh có mô tả bắt đầu bằng "(Mod/Admin)" chỉ hiện cho mod."""
        everyone, mods = [], []
        for cmd in sorted(self.bot.tree.get_commands(), key=lambda c: c.name):
            desc = cmd.description
            if desc.startswith("(Mod/Admin)"):
                mods.append(f"`/{cmd.name}`: {desc.replace('(Mod/Admin)', '').strip()}")
            else:
                everyone.append(f"`/{cmd.name}`: {desc}")
        return everyone, (mods if show_mod else [])

    @app_commands.command(name="lenh", description="Xem danh sách các lệnh của bot")
    @app_commands.guild_only()
    async def lenh(self, interaction: discord.Interaction):
        everyone, mods = self.help_lines(is_mod(interaction.user))
        embed = discord.Embed(title="Danh sách lệnh", color=discord.Color.blurple())
        embed.add_field(name="Dành cho mọi người", value="\n".join(everyone), inline=False)
        if mods:
            embed.add_field(name="Dành cho mod/admin", value="\n".join(mods), inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(Help(bot))
