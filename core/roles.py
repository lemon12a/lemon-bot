"""Tìm và gán role công dân khi cấp vốn."""
import discord

from core.services import cfg


async def give_citizen_role(member: discord.Member):
    """Gán role công dân (roles.cu_dan). Trả về (role, vừa_gán_xong, cảnh_báo)."""
    role_id = cfg.role_id("cu_dan")
    if not role_id:
        return None, False, None  # không dùng tính năng role
    role = member.guild.get_role(role_id)
    if role is None:
        return None, False, "Không tìm thấy role cư dân. Hãy kiểm tra `roles.cu_dan` trong ids.json."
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
