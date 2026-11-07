"""Điểm khởi động của bot. File này chỉ lo: tạo bot, nạp các cog trong thư mục cogs/, chạy.

Muốn thêm tính năng mới: tạo file mới trong cogs/ (có hàm `setup`), bot tự nạp khi khởi động.
"""
import logging
from pathlib import Path

import discord
from discord.ext import commands

import config

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("bot")

COGS_DIR = Path(__file__).resolve().parent / "cogs"

intents = discord.Intents.default()
intents.members = True  # Cần bật "Server Members Intent" trong Developer Portal
intents.message_content = config.ENABLE_MESSAGE_CONTENT  # Cần bật "Message Content Intent" nếu dùng


class MyBot(commands.Bot):
    def __init__(self):
        super().__init__(command_prefix="!", intents=intents)

    async def setup_hook(self):
        # Tự nạp mọi file trong cogs/ (bỏ qua file bắt đầu bằng "_")
        for path in sorted(COGS_DIR.glob("[!_]*.py")):
            extension = f"cogs.{path.stem}"
            try:
                await self.load_extension(extension)
                log.info("Đã nạp %s", extension)
            except Exception:
                log.exception("Không nạp được %s (các cog khác vẫn chạy bình thường)", extension)

        # Đồng bộ slash commands
        if config.GUILD_ID:
            guild = discord.Object(id=config.GUILD_ID)
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
            log.info("Đã sync lệnh cho server %s", config.GUILD_ID)
        else:
            await self.tree.sync()
            log.info("Đã sync lệnh toàn cầu (có thể mất tới 1 giờ để hiện)")

    async def on_ready(self):
        log.info("Đăng nhập thành công: %s (ID: %s)", self.user, self.user.id)
        await self.change_presence(activity=discord.Game(name="/help để xem lệnh"))


if __name__ == "__main__":
    if not config.TOKEN:
        raise SystemExit("Thiếu DISCORD_TOKEN. Hãy tạo file .env (xem .env.example).")
    MyBot().run(config.TOKEN)
