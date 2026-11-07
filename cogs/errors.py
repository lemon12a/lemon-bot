"""Xử lý lỗi chung cho mọi slash command."""
import logging

import discord
from discord import app_commands
from discord.ext import commands

log = logging.getLogger("errors")


class ErrorHandler(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._original = None

    async def cog_load(self):
        self._original = self.bot.tree.on_error
        self.bot.tree.on_error = self.on_app_command_error

    async def cog_unload(self):
        self.bot.tree.on_error = self._original

    async def on_app_command_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError):
        if isinstance(error, app_commands.MissingPermissions):
            msg = "❌ Bạn không có quyền dùng lệnh này."
        elif isinstance(error, app_commands.BotMissingPermissions):
            msg = "❌ Bot thiếu quyền: " + ", ".join(error.missing_permissions)
        elif isinstance(error, app_commands.NoPrivateMessage):
            msg = "❌ Lệnh này chỉ dùng được trong server."
        elif isinstance(error, app_commands.CommandOnCooldown):
            msg = f"⏳ Vui lòng thử lại sau {error.retry_after:.0f} giây."
        else:
            name = interaction.command.qualified_name if interaction.command else "?"
            log.exception("Lỗi lệnh /%s", name, exc_info=error)
            msg = "⚠️ Đã có lỗi xảy ra, vui lòng thử lại sau."

        if interaction.response.is_done():
            await interaction.followup.send(msg, ephemeral=True)
        else:
            await interaction.response.send_message(msg, ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(ErrorHandler(bot))
