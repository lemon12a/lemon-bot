"""Gửi log giao dịch vào kênh riêng cho mod (log_channel_id trong ids.json)."""
import logging

import discord

from core.services import cfg

log = logging.getLogger("bot.economy")


async def send_log(client: discord.Client, title: str, description: str):
    """Gọi SAU khi đã trả lời lệnh. Gửi log lỗi thì chỉ cảnh báo, không làm hỏng giao dịch."""
    if not cfg.log_channel_id:
        return
    channel = client.get_channel(cfg.log_channel_id)
    if channel is None:
        log.warning("Không thấy kênh log (sai ID hoặc bot không có quyền xem).")
        return
    embed = discord.Embed(
        title=title, description=description, color=discord.Color.dark_grey(), timestamp=discord.utils.utcnow()
    )
    try:
        await channel.send(embed=embed)
    except discord.HTTPException:
        log.warning("Không gửi được log vào kênh %s", cfg.log_channel_id, exc_info=True)
