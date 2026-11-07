"""Hàm tiện ích về role, dùng chung cho nhiều cog."""
import discord

# Role có một trong các quyền này bị coi là nhạy cảm, không cho người dùng tự xin
DANGEROUS_PERMISSIONS = (
    "administrator", "manage_guild", "manage_roles", "manage_channels",
    "ban_members", "kick_members", "manage_webhooks", "mention_everyone",
)


def is_dangerous(role: discord.Role) -> bool:
    return any(getattr(role.permissions, p) for p in DANGEROUS_PERMISSIONS)


def assignable(guild: discord.Guild, role: discord.Role) -> bool:
    """Bot có thể cấp/gỡ role này không?"""
    return not role.is_default() and not role.managed and role < guild.me.top_role
