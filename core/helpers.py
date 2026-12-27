"""Hàm tiện ích dùng chung cho các cog: định dạng tiền, kiểm tra quyền, trả lời lỗi."""
from datetime import datetime
from typing import Optional

import discord

from core.services import cfg, db

MAX_MONEY = cfg.max_money


def fmt(n: int) -> str:
    """1000000 -> '1.000.000'"""
    return f"{n:,}".replace(",", ".")


def money(n: int) -> str:
    return f"**{fmt(n)}** {cfg.currency}"


def today() -> str:
    return datetime.now(cfg.tz).strftime("%Y-%m-%d")


def is_mod(member: discord.Member) -> bool:
    perms = member.guild_permissions
    if perms.administrator or perms.manage_guild:
        return True
    return any(r.id in cfg.mod_role_ids for r in member.roles)


def is_owner(user: discord.abc.User) -> bool:
    return user.id == cfg.owner_id


def channel_of(channel) -> int:
    """ID kênh đang dùng lệnh. Thread thì tính theo kênh cha."""
    if isinstance(channel, discord.Thread):
        return channel.parent_id
    return channel.id


def remember(guild_id: int, user: discord.abc.User):
    db.remember(guild_id, user.id, user.display_name)


async def deny(interaction: discord.Interaction, text: str):
    msg = f"❌ {text}"
    if interaction.response.is_done():
        await interaction.followup.send(msg, ephemeral=True)
    else:
        await interaction.response.send_message(msg, ephemeral=True)


async def require_mod(interaction: discord.Interaction) -> bool:
    if is_mod(interaction.user):
        return True
    await deny(interaction, "Lệnh này chỉ dành cho mod hoặc admin.")
    return False


async def check_channel(interaction: discord.Interaction, key: str, label: str) -> bool:
    ids = cfg.channel_ids(key)
    if ids and interaction.channel_id not in ids:
        where = ", ".join(f"<#{i}>" for i in ids)
        await deny(interaction, f"Lệnh này chỉ dùng được ở {label}: {where}.")
        return False
    return True


async def no_account(interaction: discord.Interaction, who: Optional[discord.abc.User] = None):
    if who is None or who.id == interaction.user.id:
        text = "Bạn chưa có tài khoản. Hãy nhờ mod hoặc admin dùng `/capvon` cho bạn."
    else:
        text = f"{who.mention} chưa có tài khoản."
    await deny(interaction, text)