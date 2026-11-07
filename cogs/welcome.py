"""Chào mừng thành viên mới và tự cấp role."""
import logging

import discord
from discord.ext import commands

import config

log = logging.getLogger("welcome")


class Welcome(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        # Tự cấp role
        if config.AUTO_ROLE_ID:
            role = member.guild.get_role(config.AUTO_ROLE_ID)
            if role:
                try:
                    await member.add_roles(role, reason="Auto role")
                except discord.Forbidden:
                    log.warning("Bot không đủ quyền để cấp role %s", role.name)

        # Tin nhắn chào mừng
        channel = member.guild.get_channel(config.WELCOME_CHANNEL_ID) if config.WELCOME_CHANNEL_ID else None
        channel = channel or member.guild.system_channel
        if channel:
            embed = discord.Embed(
                title="Chào mừng thành viên mới! 🎉",
                description=f"Xin chào {member.mention}, chào mừng bạn đến với **{member.guild.name}**!",
                color=discord.Color.green(),
            )
            embed.set_thumbnail(url=member.display_avatar.url)
            embed.set_footer(text=f"Bạn là thành viên thứ {member.guild.member_count}")
            await channel.send(embed=embed)


async def setup(bot: commands.Bot):
    await bot.add_cog(Welcome(bot))
