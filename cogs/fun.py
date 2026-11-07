"""Giải trí: /roll /coinflip /8ball /poll"""
import random

import discord
from discord import app_commands
from discord.ext import commands

EIGHT_BALL_ANSWERS = [
    "Chắc chắn rồi!", "Hoàn toàn đúng.", "Có vẻ là có.", "Rất có thể.",
    "Hỏi lại sau nhé.", "Tôi không chắc lắm.", "Đừng trông chờ vào điều đó.",
    "Câu trả lời là không.", "Rất đáng ngờ.",
]
NUMBER_EMOJIS = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣"]


class Fun(commands.Cog):
    help_title = "Giải trí"
    help_order = 10

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="roll", description="Tung xúc xắc")
    @app_commands.describe(sides="Số mặt của xúc xắc (mặc định 6)")
    async def roll(self, interaction: discord.Interaction, sides: app_commands.Range[int, 2, 1000] = 6):
        await interaction.response.send_message(f"🎲 Bạn tung được **{random.randint(1, sides)}** (d{sides})")

    @app_commands.command(name="coinflip", description="Tung đồng xu")
    async def coinflip(self, interaction: discord.Interaction):
        await interaction.response.send_message(f"🪙 Kết quả: **{random.choice(['Sấp', 'Ngửa'])}**")

    @app_commands.command(name="8ball", description="Hỏi quả cầu thần kỳ")
    @app_commands.describe(question="Câu hỏi của bạn")
    async def eight_ball(self, interaction: discord.Interaction, question: str):
        await interaction.response.send_message(f"🎱 **{question}**\n{random.choice(EIGHT_BALL_ANSWERS)}")

    @app_commands.command(name="poll", description="Tạo bình chọn nhanh (tối đa 5 lựa chọn)")
    @app_commands.describe(question="Nội dung bình chọn", options="Các lựa chọn, ngăn cách bằng dấu |  (vd: A | B | C)")
    @app_commands.guild_only()
    async def poll(self, interaction: discord.Interaction, question: str, options: str):
        choices = [o.strip() for o in options.split("|") if o.strip()]
        if not 2 <= len(choices) <= 5:
            await interaction.response.send_message("Cần từ 2 đến 5 lựa chọn, ngăn cách bằng `|`.", ephemeral=True)
            return
        desc = "\n".join(f"{NUMBER_EMOJIS[i]} {c}" for i, c in enumerate(choices))
        embed = discord.Embed(title=f"📊 {question}", description=desc, color=discord.Color.gold())
        embed.set_footer(text=f"Tạo bởi {interaction.user.display_name}")
        await interaction.response.send_message(embed=embed)
        msg = await interaction.original_response()
        for i in range(len(choices)):
            await msg.add_reaction(NUMBER_EMOJIS[i])


async def setup(bot: commands.Bot):
    await bot.add_cog(Fun(bot))
