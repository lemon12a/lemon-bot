"""Quản trị: /kick /ban /unban /timeout /clear"""
from datetime import timedelta

import discord
from discord import app_commands
from discord.ext import commands


def can_act_on(interaction: discord.Interaction, target: discord.Member) -> str | None:
    """Trả về thông báo lỗi nếu không thể thao tác lên target, ngược lại trả None."""
    if target.id == interaction.user.id:
        return "Bạn không thể tự thao tác lên chính mình."
    if target.id == interaction.guild.owner_id:
        return "Không thể thao tác lên chủ server."
    if target.top_role >= interaction.guild.me.top_role:
        return "Role của bot phải cao hơn role của người này."
    if interaction.user.id != interaction.guild.owner_id and target.top_role >= interaction.user.top_role:
        return "Role của bạn phải cao hơn role của người này."
    return None


class Moderation(commands.Cog):
    help_title = "Quản trị"
    help_order = 20

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="kick", description="Đuổi một thành viên khỏi server")
    @app_commands.describe(member="Thành viên cần kick", reason="Lý do")
    @app_commands.guild_only()
    @app_commands.checks.has_permissions(kick_members=True)
    @app_commands.checks.bot_has_permissions(kick_members=True)
    async def kick(self, interaction: discord.Interaction, member: discord.Member, reason: str = "Không có lý do"):
        if err := can_act_on(interaction, member):
            await interaction.response.send_message(err, ephemeral=True)
            return
        await member.kick(reason=f"{interaction.user}: {reason}")
        await interaction.response.send_message(f"👢 Đã kick **{member}** — {reason}")

    @app_commands.command(name="ban", description="Cấm một thành viên")
    @app_commands.describe(member="Thành viên cần ban", reason="Lý do")
    @app_commands.guild_only()
    @app_commands.checks.has_permissions(ban_members=True)
    @app_commands.checks.bot_has_permissions(ban_members=True)
    async def ban(self, interaction: discord.Interaction, member: discord.Member, reason: str = "Không có lý do"):
        if err := can_act_on(interaction, member):
            await interaction.response.send_message(err, ephemeral=True)
            return
        await member.ban(reason=f"{interaction.user}: {reason}", delete_message_days=0)
        await interaction.response.send_message(f"🔨 Đã ban **{member}** — {reason}")

    @app_commands.command(name="unban", description="Gỡ ban bằng ID người dùng")
    @app_commands.describe(user_id="ID của người dùng cần gỡ ban")
    @app_commands.guild_only()
    @app_commands.checks.has_permissions(ban_members=True)
    @app_commands.checks.bot_has_permissions(ban_members=True)
    async def unban(self, interaction: discord.Interaction, user_id: str):
        try:
            user = await self.bot.fetch_user(int(user_id))
            await interaction.guild.unban(user)
        except (ValueError, discord.NotFound):
            await interaction.response.send_message("Không tìm thấy người dùng hoặc họ chưa bị ban.", ephemeral=True)
            return
        await interaction.response.send_message(f"✅ Đã gỡ ban **{user}**")

    @app_commands.command(name="timeout", description="Cấm chat tạm thời một thành viên")
    @app_commands.describe(member="Thành viên", minutes="Số phút (1 - 40320)", reason="Lý do")
    @app_commands.guild_only()
    @app_commands.checks.has_permissions(moderate_members=True)
    @app_commands.checks.bot_has_permissions(moderate_members=True)
    async def timeout(
        self,
        interaction: discord.Interaction,
        member: discord.Member,
        minutes: app_commands.Range[int, 1, 40320],
        reason: str = "Không có lý do",
    ):
        if err := can_act_on(interaction, member):
            await interaction.response.send_message(err, ephemeral=True)
            return
        await member.timeout(timedelta(minutes=minutes), reason=f"{interaction.user}: {reason}")
        await interaction.response.send_message(f"🔇 Đã timeout **{member}** trong {minutes} phút — {reason}")

    @app_commands.command(name="clear", description="Xoá nhiều tin nhắn cùng lúc")
    @app_commands.describe(amount="Số tin nhắn cần xoá (1 - 100)")
    @app_commands.guild_only()
    @app_commands.checks.has_permissions(manage_messages=True)
    @app_commands.checks.bot_has_permissions(manage_messages=True, read_message_history=True)
    async def clear(self, interaction: discord.Interaction, amount: app_commands.Range[int, 1, 100]):
        await interaction.response.defer(ephemeral=True)
        deleted = await interaction.channel.purge(limit=amount)
        await interaction.followup.send(f"🧹 Đã xoá {len(deleted)} tin nhắn.", ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(Moderation(bot))
