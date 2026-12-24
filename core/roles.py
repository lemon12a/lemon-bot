"""Tìm và gán role công dân khi cấp vốn."""
from typing import Optional

import discord

from core.services import cfg


def find_citizen_role(guild: discord.Guild) -> Optional[discord.Role]:
    conf = cfg.citizen_role
    if not conf:
        return None
    role = None
    if conf.get("id"):
        role = guild.get_role(conf["id"])
    if role is None and conf.get("name"):
        role = discord.utils.get(guild.roles, name=conf["name"])
    return role


async def give_citizen_role(member: discord.Member):
    """Gán role công dân. Trả về (role, vừa_gán_xong, cảnh_báo)."""
    conf = cfg.citizen_role
    if not conf:
        return None, False, None  # không dùng tính năng role
    role = find_citizen_role(member.guild)
    if role is None:
        label = conf.get("name") or conf.get("id")
        return None, False, (
            f"Không tìm thấy role **{label}** trong server. "
            "Hãy kiểm tra lại tên hoặc ID role trong file cấu hình."
        )
    if role in member.roles:
        return role, False, None
    try:
        await member.add_roles(role, reason="Được cấp vốn khởi đầu")
    except discord.Forbidden:
        return role, False, (
            f"Bot không gán được role {role.mention}. Hãy bật quyền **Manage Roles** cho bot "
            "và kéo role của bot lên trên role này."
        )
    except discord.HTTPException:
        return role, False, f"Discord báo lỗi khi gán role {role.mention}, hãy cấp tay hoặc thử lại."
    return role, True, None
