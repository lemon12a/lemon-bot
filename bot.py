"""Điểm khởi động của bot. Chạy bằng: python bot.py"""
import logging
import os

import discord
from discord.ext import commands
from dotenv import load_dotenv

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("bot")


# Các phần của hệ thống tiền tệ. Có cog riêng của bạn (vd cogs.stats) thì thêm vào danh sách này.
EXTENSIONS = [
    "cogs.account",
    "cogs.company",
    "cogs.shop",
    "cogs.areas",
    "cogs.treasury",
    "cogs.money",
    "cogs.admin",
    "cogs.help",
    "cogs.apartment",
    "cogs.leaderboard",
]


class CityBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.members = True  # cần cho /serverstats; bật "Server Members Intent" trong Developer Portal
        super().__init__(command_prefix=commands.when_mentioned, intents=intents)

    async def setup_hook(self):
        for ext in EXTENSIONS:
            try:
                await self.load_extension(ext)
            except Exception:
                log.exception("Không nạp được %s (các phần khác vẫn chạy bình thường)", ext)

        # Nếu có GUILD_ID thì lệnh cập nhật ngay lập tức (tiện khi thử nghiệm).
        guild_id = os.getenv("GUILD_ID")
        if guild_id:
            guild = discord.Object(id=int(guild_id))
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
            log.info("Đã đồng bộ lệnh cho server %s", guild_id)
        else:
            await self.tree.sync()
            log.info("Đã đồng bộ lệnh toàn cục (có thể mất tới 1 giờ mới hiện)")

        @self.tree.error
        async def on_app_command_error(interaction: discord.Interaction, error):
            log.exception("Lỗi lệnh: %s", error)
            msg = "❌ Có lỗi xảy ra, hãy báo cho admin."
            if interaction.response.is_done():
                await interaction.followup.send(msg, ephemeral=True)
            else:
                await interaction.response.send_message(msg, ephemeral=True)

    async def on_ready(self):
        log.info("Đã đăng nhập với tên %s", self.user)


def main():
    token = os.getenv("DISCORD_TOKEN")
    if not token:
        raise SystemExit("Thiếu DISCORD_TOKEN. Hãy tạo file .env theo mẫu .env.example")
    CityBot().run(token)


if __name__ == "__main__":
    main()