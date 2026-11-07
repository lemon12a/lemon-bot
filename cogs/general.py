"""Lệnh chung: /ping /help /userinfo /serverinfo /avatar"""
import discord
from discord import app_commands
from discord.ext import commands


class General(commands.Cog):
    help_title = "Chung"
    help_order = 0

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="ping", description="Kiểm tra độ trễ của bot")
    async def ping(self, interaction: discord.Interaction):
        await interaction.response.send_message(f"🏓 Pong! `{round(self.bot.latency * 1000)}ms`")

    @app_commands.command(name="help", description="Xem danh sách lệnh")
    async def help_cmd(self, interaction: discord.Interaction):
        """Danh sách lệnh được tạo tự động từ các cog, nên thêm lệnh mới là /help tự cập nhật."""
        embed = discord.Embed(title="📖 Danh sách lệnh", color=discord.Color.blurple())
        cogs = sorted(
            (c for c in self.bot.cogs.values() if getattr(c, "help_title", None)),
            key=lambda c: getattr(c, "help_order", 100),
        )
        for cog in cogs:
            names = []
            for cmd in cog.get_app_commands():
                if isinstance(cmd, app_commands.Group):
                    names += [f"`/{c.qualified_name}`" for c in cmd.walk_commands() if isinstance(c, app_commands.Command)]
                else:
                    names.append(f"`/{cmd.qualified_name}`")
            if names:
                embed.add_field(name=cog.help_title, value=" ".join(names)[:1024], inline=False)
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="userinfo", description="Xem thông tin một thành viên")
    @app_commands.describe(member="Thành viên cần xem (mặc định là bạn)")
    @app_commands.guild_only()
    async def userinfo(self, interaction: discord.Interaction, member: discord.Member | None = None):
        member = member or interaction.user
        embed = discord.Embed(title=str(member), color=member.color)
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.add_field(name="ID", value=member.id)
        embed.add_field(name="Biệt danh", value=member.nick or "Không có")
        embed.add_field(name="Tạo tài khoản", value=discord.utils.format_dt(member.created_at, "D"))
        embed.add_field(name="Vào server", value=discord.utils.format_dt(member.joined_at, "D"))
        roles = [r.mention for r in reversed(member.roles) if r.name != "@everyone"]
        embed.add_field(name=f"Role ({len(roles)})", value=" ".join(roles[:15]) or "Không có", inline=False)
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="serverinfo", description="Xem thông tin server")
    @app_commands.guild_only()
    async def serverinfo(self, interaction: discord.Interaction):
        g = interaction.guild
        embed = discord.Embed(title=g.name, color=discord.Color.blurple())
        if g.icon:
            embed.set_thumbnail(url=g.icon.url)
        embed.add_field(name="Chủ server", value=g.owner.mention if g.owner else "Không rõ")
        embed.add_field(name="Thành viên", value=g.member_count)
        embed.add_field(name="Kênh chat", value=len(g.text_channels))
        embed.add_field(name="Kênh voice", value=len(g.voice_channels))
        embed.add_field(name="Số role", value=len(g.roles))
        embed.add_field(name="Ngày tạo", value=discord.utils.format_dt(g.created_at, "D"))
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="avatar", description="Xem avatar của một thành viên")
    @app_commands.describe(member="Thành viên cần xem (mặc định là bạn)")
    async def avatar(self, interaction: discord.Interaction, member: discord.User | None = None):
        member = member or interaction.user
        embed = discord.Embed(title=f"Avatar của {member.display_name}", color=discord.Color.blurple())
        embed.set_image(url=member.display_avatar.url)
        await interaction.response.send_message(embed=embed)


async def setup(bot: commands.Bot):
    await bot.add_cog(General(bot))
