"""Hệ thống ticket giống Ticket Tool.

Luồng hoạt động:
  1. Admin cấu hình:  /ticket setup  (role staff, danh mục, kênh log, số ticket tối đa/người)
                      /ticket panel  (đăng bảng có nút: Xin role / Liên hệ mod)
  2. Thành viên bấm nút -> bot tạo kênh riêng chỉ thành viên đó + staff + bot nhìn thấy.
  3. Staff bấm "Nhận ticket" để nhận xử lý. Trong ticket staff có thể:
       /ticket giverole  - cấp role cho người mở ticket
       /ticket add / remove - thêm hoặc bớt người trong ticket
  4. Bấm "Đóng ticket" (hoặc /ticket close) -> bot lưu bản ghi hội thoại (transcript) vào
     kênh log + nhắn riêng cho người mở, rồi tự động xoá kênh sau vài giây.

Dữ liệu lưu trong tickets.json (cùng thư mục, hoặc thư mục DATA_DIR nếu có đặt).
Muốn bản ghi có nội dung tin nhắn, cần bật Message Content Intent (xem hướng dẫn kèm theo).
"""
import asyncio
import io
import logging
import time

import discord
from discord import app_commands
from discord.ext import commands

from utils.roles import assignable, is_dangerous
from utils.storage import JsonStore

log = logging.getLogger("tickets")

store = JsonStore("tickets.json", {"guilds": {}, "tickets": {}, "next_id": 1})

DELETE_DELAY = 10  # số giây chờ trước khi xoá kênh sau khi đóng ticket

# Các loại ticket (mỗi loại là một nút trên bảng). Muốn thêm loại mới chỉ cần thêm vào đây.
TICKET_TYPES = {
    "role": {
        "label": "Xin role",
        "emoji": "🎭",
        "prefix": "role",
        "style": discord.ButtonStyle.success,
        "intro": "Hãy cho staff biết **bạn muốn nhận role nào** và lý do. Staff sẽ xem xét và phản hồi sớm.",
    },
    "contact": {
        "label": "Liên hệ mod",
        "emoji": "📩",
        "prefix": "mod",
        "style": discord.ButtonStyle.primary,
        "intro": "Hãy mô tả vấn đề của bạn. Staff sẽ trả lời ngay khi có thể.",
    },
}

# ---------------------------------------------------------------- Lưu trữ
def load() -> dict:
    return store.load()


def save(data: dict) -> None:
    store.save(data)


def guild_cfg(data: dict, guild_id: int) -> dict:
    return data["guilds"].setdefault(
        str(guild_id), {"staff_role": None, "category": None, "log_channel": None, "max_open": 1}
    )


# ---------------------------------------------------------------- Tiện ích
def is_staff(member: discord.Member, cfg: dict) -> bool:
    if member.guild_permissions.manage_guild:
        return True
    rid = cfg.get("staff_role")
    return bool(rid and any(r.id == rid for r in member.roles))


def ticket_embed(t: dict) -> discord.Embed:
    tt = TICKET_TYPES[t["type"]]
    embed = discord.Embed(
        title=f"Ticket #{t['id']:04d} — {tt['emoji']} {tt['label']}",
        description=tt["intro"],
        color=discord.Color.green() if t.get("claimed_by") else discord.Color.blurple(),
    )
    embed.add_field(name="Người mở", value=f"<@{t['owner_id']}>")
    embed.add_field(name="Người xử lý", value=f"<@{t['claimed_by']}>" if t.get("claimed_by") else "*Chưa có*")
    embed.add_field(name="Mở lúc", value=f"<t:{t['created']}:R>")
    return embed


async def build_transcript(bot: commands.Bot, channel: discord.TextChannel, t: dict) -> bytes:
    lines = [
        f"Transcript — Ticket #{t['id']:04d} ({TICKET_TYPES[t['type']]['label']})",
        f"Server: {channel.guild.name}",
        "=" * 60,
    ]
    if not bot.intents.message_content:
        lines.append("(Chưa bật Message Content Intent nên nội dung tin nhắn của thành viên không được lưu.)")
        lines.append("")
    async for m in channel.history(limit=None, oldest_first=True):
        stamp = m.created_at.strftime("%d/%m/%Y %H:%M:%S UTC")
        text = m.content or ""
        for emb in m.embeds:
            text += f" [embed: {emb.title or emb.description or ''}]"
        for a in m.attachments:
            text += f" [tệp: {a.url}]"
        lines.append(f"[{stamp}] {m.author} ({m.author.id}): {text}".rstrip())
    return "\n".join(lines).encode("utf-8")


async def close_ticket(bot: commands.Bot, channel: discord.TextChannel, closer: discord.abc.User, reason: str | None):
    """Đóng ticket: lưu transcript, báo log, rồi xoá kênh sau DELETE_DELAY giây."""
    data = load()
    t = data["tickets"].get(str(channel.id))
    if not t or t["status"] != "open":
        return
    t["status"] = "closing"
    save(data)

    guild = channel.guild
    cfg = guild_cfg(data, guild.id)

    closing = discord.Embed(
        title="🔒 Ticket đã đóng",
        description=f"Đóng bởi {closer.mention}."
        + (f"\n**Lý do:** {reason}" if reason else "")
        + f"\n\nKênh này sẽ tự động xoá sau **{DELETE_DELAY} giây**.",
        color=discord.Color.red(),
    )
    try:
        await channel.send(embed=closing)
        owner = guild.get_member(t["owner_id"])
        if owner:
            await channel.set_permissions(owner, send_messages=False)
    except discord.HTTPException:
        pass

    # Lưu transcript
    try:
        transcript = await build_transcript(bot, channel, t)
    except discord.HTTPException:
        transcript = "Không đọc được lịch sử kênh.".encode("utf-8")
    filename = f"ticket-{t['id']:04d}.txt"

    log_ch = guild.get_channel(cfg["log_channel"]) if cfg.get("log_channel") else None
    if log_ch:
        embed = discord.Embed(title=f"📁 Ticket #{t['id']:04d} đã đóng", color=discord.Color.dark_grey())
        embed.add_field(name="Loại", value=TICKET_TYPES[t["type"]]["label"])
        embed.add_field(name="Người mở", value=f"<@{t['owner_id']}>")
        embed.add_field(name="Người xử lý", value=f"<@{t['claimed_by']}>" if t.get("claimed_by") else "*Không có*")
        embed.add_field(name="Đóng bởi", value=closer.mention)
        embed.add_field(name="Mở lúc", value=f"<t:{t['created']}:f>")
        embed.add_field(name="Lý do", value=reason or "*Không có*", inline=False)
        try:
            await log_ch.send(embed=embed, file=discord.File(io.BytesIO(transcript), filename=filename))
        except discord.HTTPException:
            log.warning("Không gửi được transcript vào kênh log")

    owner = guild.get_member(t["owner_id"])
    if owner:
        try:
            await owner.send(
                f"🔒 Ticket #{t['id']:04d} của bạn ở **{guild.name}** đã được đóng.",
                file=discord.File(io.BytesIO(transcript), filename=filename),
            )
        except discord.HTTPException:
            pass  # người dùng tắt DM

    await asyncio.sleep(DELETE_DELAY)
    try:
        await channel.delete(reason=f"Ticket #{t['id']:04d} đóng bởi {closer}")
    except discord.HTTPException:
        log.warning("Không xoá được kênh ticket %s", channel.id)
    data = load()
    data["tickets"].pop(str(channel.id), None)
    save(data)


# ---------------------------------------------------------------- Mở ticket
async def open_ticket(interaction: discord.Interaction, type_key: str):
    await interaction.response.defer(ephemeral=True)
    guild, member = interaction.guild, interaction.user
    data = load()
    cfg = guild_cfg(data, guild.id)

    staff_role = guild.get_role(cfg["staff_role"]) if cfg.get("staff_role") else None
    if not staff_role:
        await interaction.followup.send("❌ Hệ thống ticket chưa được cấu hình. Hãy báo admin dùng `/ticket setup`.", ephemeral=True)
        return

    # Giới hạn số ticket đang mở của mỗi người
    alive = []
    for cid, t in list(data["tickets"].items()):
        if t["guild_id"] == guild.id and t["owner_id"] == member.id and t["status"] == "open":
            ch = guild.get_channel(int(cid))
            if ch:
                alive.append(ch)
            else:
                del data["tickets"][cid]  # kênh đã bị xoá thủ công
    if len(alive) >= cfg.get("max_open", 1):
        save(data)
        await interaction.followup.send(f"Bạn đã có ticket đang mở: {alive[0].mention}", ephemeral=True)
        return

    tt = TICKET_TYPES[type_key]
    ticket_id = data["next_id"]
    overwrites = {
        guild.default_role: discord.PermissionOverwrite(view_channel=False),
        member: discord.PermissionOverwrite(
            view_channel=True, send_messages=True, read_message_history=True, attach_files=True, embed_links=True
        ),
        staff_role: discord.PermissionOverwrite(
            view_channel=True, send_messages=True, read_message_history=True, attach_files=True, manage_messages=True
        ),
        guild.me: discord.PermissionOverwrite(
            view_channel=True, send_messages=True, read_message_history=True, attach_files=True,
            embed_links=True, manage_channels=True, manage_messages=True,
        ),
    }
    category = guild.get_channel(cfg["category"]) if cfg.get("category") else None
    try:
        channel = await guild.create_text_channel(
            name=f"{tt['prefix']}-{ticket_id:04d}",
            category=category if isinstance(category, discord.CategoryChannel) else None,
            overwrites=overwrites,
            topic=f"Ticket #{ticket_id:04d} của {member} ({member.id})",
            reason=f"Ticket #{ticket_id:04d} mở bởi {member}",
        )
    except discord.HTTPException:
        await interaction.followup.send(
            "❌ Bot không tạo được kênh. Hãy báo admin kiểm tra quyền **Manage Channels** và **Manage Roles** của bot.",
            ephemeral=True,
        )
        return

    t = {
        "id": ticket_id, "guild_id": guild.id, "owner_id": member.id, "type": type_key,
        "status": "open", "claimed_by": None, "created": int(time.time()),
    }
    data["tickets"][str(channel.id)] = t
    data["next_id"] += 1
    save(data)

    await channel.send(
        content=f"{member.mention} {staff_role.mention}",
        embed=ticket_embed(t),
        view=TicketControlView(),
        allowed_mentions=discord.AllowedMentions(users=[member], roles=[staff_role]),
    )
    await interaction.followup.send(f"✅ Đã tạo ticket của bạn: {channel.mention}", ephemeral=True)


class TicketPanelView(discord.ui.View):
    """Bảng có nút mở ticket. Bền vững: vẫn hoạt động sau khi bot khởi động lại."""

    def __init__(self):
        super().__init__(timeout=None)
        for key, tt in TICKET_TYPES.items():
            btn = discord.ui.Button(
                label=tt["label"], emoji=tt["emoji"], style=tt["style"], custom_id=f"ticket:open:{key}"
            )
            btn.callback = self._make_callback(key)
            self.add_item(btn)

    @staticmethod
    def _make_callback(key: str):
        async def callback(interaction: discord.Interaction):
            await open_ticket(interaction, key)

        return callback


# ---------------------------------------------------------------- Điều khiển trong ticket
class ConfirmCloseView(discord.ui.View):
    def __init__(self, bot: commands.Bot):
        super().__init__(timeout=60)
        self.bot = bot

    @discord.ui.button(label="Xác nhận đóng", emoji="🔒", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.edit_message(content="🔒 Đang đóng ticket...", view=None)
        await close_ticket(self.bot, interaction.channel, interaction.user, None)

    @discord.ui.button(label="Huỷ", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.edit_message(content="Đã huỷ.", view=None)


class TicketControlView(discord.ui.View):
    def __init__(self, claimed: bool = False):
        super().__init__(timeout=None)
        self.claim.disabled = claimed

    @discord.ui.button(label="Nhận ticket", emoji="🙋", style=discord.ButtonStyle.success, custom_id="ticket:claim")
    async def claim(self, interaction: discord.Interaction, button: discord.ui.Button):
        data = load()
        t = data["tickets"].get(str(interaction.channel.id))
        if not t:
            await interaction.response.send_message("Không tìm thấy dữ liệu ticket này.", ephemeral=True)
            return
        cfg = guild_cfg(data, interaction.guild.id)
        if not is_staff(interaction.user, cfg):
            await interaction.response.send_message("❌ Chỉ staff mới nhận được ticket.", ephemeral=True)
            return
        if t.get("claimed_by"):
            await interaction.response.send_message(f"Ticket đã được <@{t['claimed_by']}> nhận.", ephemeral=True)
            return
        t["claimed_by"] = interaction.user.id
        save(data)
        await interaction.response.edit_message(embed=ticket_embed(t), view=TicketControlView(claimed=True))
        await interaction.channel.send(f"🙋 {interaction.user.mention} đã nhận ticket này.")

    @discord.ui.button(label="Đóng ticket", emoji="🔒", style=discord.ButtonStyle.danger, custom_id="ticket:close")
    async def close(self, interaction: discord.Interaction, button: discord.ui.Button):
        data = load()
        t = data["tickets"].get(str(interaction.channel.id))
        if not t or t["status"] != "open":
            await interaction.response.send_message("Ticket này đã/đang được đóng.", ephemeral=True)
            return
        cfg = guild_cfg(data, interaction.guild.id)
        if not (interaction.user.id == t["owner_id"] or is_staff(interaction.user, cfg)):
            await interaction.response.send_message("❌ Chỉ người mở ticket hoặc staff mới đóng được.", ephemeral=True)
            return
        await interaction.response.send_message(
            "Bạn chắc chắn muốn đóng ticket này? Kênh sẽ bị xoá sau khi đóng.",
            view=ConfirmCloseView(interaction.client),
            ephemeral=True,
        )


# ---------------------------------------------------------------- Lệnh
def current_ticket(interaction: discord.Interaction):
    data = load()
    return data, data["tickets"].get(str(interaction.channel.id)) if interaction.channel else None


class Tickets(commands.Cog):
    help_title = "Ticket"
    help_order = 40

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_load(self):
        self.bot.add_view(TicketPanelView())
        self.bot.add_view(TicketControlView())

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel):
        """Kênh ticket bị xoá thủ công -> dọn dữ liệu."""
        data = load()
        t = data["tickets"].get(str(channel.id))
        if t and t["status"] == "open":
            del data["tickets"][str(channel.id)]
            save(data)

    ticket = app_commands.Group(name="ticket", description="Hệ thống ticket", guild_only=True)

    # ---- Quản trị
    @ticket.command(name="setup", description="Cấu hình hệ thống ticket")
    @app_commands.describe(
        staff_role="Role staff xử lý ticket",
        category="Danh mục chứa các kênh ticket (tuỳ chọn)",
        log_channel="Kênh lưu transcript khi đóng ticket (tuỳ chọn)",
        max_open="Số ticket tối đa mỗi người được mở cùng lúc (mặc định 1)",
    )
    @app_commands.checks.has_permissions(manage_guild=True)
    async def ticket_setup(
        self, interaction: discord.Interaction, staff_role: discord.Role,
        category: discord.CategoryChannel | None = None,
        log_channel: discord.TextChannel | None = None,
        max_open: app_commands.Range[int, 1, 5] = 1,
    ):
        perms = interaction.guild.me.guild_permissions
        if not (perms.manage_channels and perms.manage_roles):
            await interaction.response.send_message(
                "❌ Bot cần quyền **Manage Channels** và **Manage Roles** để tạo kênh ticket riêng tư.", ephemeral=True
            )
            return
        data = load()
        cfg = guild_cfg(data, interaction.guild.id)
        cfg.update(
            staff_role=staff_role.id,
            category=category.id if category else None,
            log_channel=log_channel.id if log_channel else None,
            max_open=max_open,
        )
        save(data)
        await interaction.response.send_message(
            f"✅ Đã lưu cấu hình\n• Staff: {staff_role.mention}\n"
            f"• Danh mục: {category.mention if category else '*không (tạo ở ngoài cùng)*'}\n"
            f"• Kênh log: {log_channel.mention if log_channel else '*không*'}\n"
            f"• Tối đa mỗi người: {max_open} ticket",
            ephemeral=True,
        )

    @ticket.command(name="panel", description="Đăng bảng mở ticket vào một kênh")
    @app_commands.describe(channel="Kênh đăng bảng (mặc định là kênh hiện tại)", title="Tiêu đề", description="Nội dung")
    @app_commands.checks.has_permissions(manage_guild=True)
    async def ticket_panel(
        self, interaction: discord.Interaction, channel: discord.TextChannel | None = None,
        title: str = "🎫 Hỗ trợ",
        description: str = "Bấm nút bên dưới để mở ticket.\nMột kênh riêng sẽ được tạo để bạn trao đổi trực tiếp với staff.",
    ):
        cfg = guild_cfg(load(), interaction.guild.id)
        if not cfg.get("staff_role"):
            await interaction.response.send_message("Hãy chạy `/ticket setup` trước.", ephemeral=True)
            return
        channel = channel or interaction.channel
        embed = discord.Embed(title=title, description=description, color=discord.Color.blurple())
        try:
            await channel.send(embed=embed, view=TicketPanelView())
        except discord.Forbidden:
            await interaction.response.send_message(f"❌ Bot không có quyền gửi tin nhắn trong {channel.mention}.", ephemeral=True)
            return
        await interaction.response.send_message(f"✅ Đã đăng bảng ở {channel.mention}", ephemeral=True)

    # ---- Dùng trong kênh ticket
    @ticket.command(name="close", description="Đóng ticket hiện tại")
    @app_commands.describe(reason="Lý do đóng (tuỳ chọn)")
    async def ticket_close(self, interaction: discord.Interaction, reason: str | None = None):
        data, t = current_ticket(interaction)
        if not t or t["status"] != "open":
            await interaction.response.send_message("Đây không phải kênh ticket đang mở.", ephemeral=True)
            return
        cfg = guild_cfg(data, interaction.guild.id)
        if not (interaction.user.id == t["owner_id"] or is_staff(interaction.user, cfg)):
            await interaction.response.send_message("❌ Chỉ người mở ticket hoặc staff mới đóng được.", ephemeral=True)
            return
        await interaction.response.send_message("🔒 Đang đóng ticket...", ephemeral=True)
        await close_ticket(self.bot, interaction.channel, interaction.user, reason)

    @ticket.command(name="add", description="Thêm một người vào ticket (staff)")
    @app_commands.describe(member="Người cần thêm")
    async def ticket_add(self, interaction: discord.Interaction, member: discord.Member):
        data, t = current_ticket(interaction)
        if not t:
            await interaction.response.send_message("Đây không phải kênh ticket.", ephemeral=True)
            return
        if not is_staff(interaction.user, guild_cfg(data, interaction.guild.id)):
            await interaction.response.send_message("❌ Chỉ staff mới dùng được lệnh này.", ephemeral=True)
            return
        await interaction.channel.set_permissions(
            member, view_channel=True, send_messages=True, read_message_history=True, attach_files=True
        )
        await interaction.response.send_message(f"➕ Đã thêm {member.mention} vào ticket.")

    @ticket.command(name="remove", description="Gỡ một người khỏi ticket (staff)")
    @app_commands.describe(member="Người cần gỡ")
    async def ticket_remove(self, interaction: discord.Interaction, member: discord.Member):
        data, t = current_ticket(interaction)
        if not t:
            await interaction.response.send_message("Đây không phải kênh ticket.", ephemeral=True)
            return
        if not is_staff(interaction.user, guild_cfg(data, interaction.guild.id)):
            await interaction.response.send_message("❌ Chỉ staff mới dùng được lệnh này.", ephemeral=True)
            return
        if member.id == t["owner_id"]:
            await interaction.response.send_message("Không thể gỡ người mở ticket.", ephemeral=True)
            return
        await interaction.channel.set_permissions(member, overwrite=None)
        await interaction.response.send_message(f"➖ Đã gỡ {member.mention} khỏi ticket.")

    @ticket.command(name="giverole", description="Cấp role cho người mở ticket (staff)")
    @app_commands.describe(role="Role cần cấp")
    async def ticket_giverole(self, interaction: discord.Interaction, role: discord.Role):
        data, t = current_ticket(interaction)
        if not t:
            await interaction.response.send_message("Đây không phải kênh ticket.", ephemeral=True)
            return
        if not is_staff(interaction.user, guild_cfg(data, interaction.guild.id)):
            await interaction.response.send_message("❌ Chỉ staff mới dùng được lệnh này.", ephemeral=True)
            return
        guild = interaction.guild
        if not assignable(guild, role):
            await interaction.response.send_message("❌ Role không hợp lệ hoặc cao hơn/bằng role của bot.", ephemeral=True)
            return
        if is_dangerous(role):
            await interaction.response.send_message("❌ Role có quyền nhạy cảm, không cấp qua ticket.", ephemeral=True)
            return
        if role >= interaction.user.top_role and interaction.user.id != guild.owner_id:
            await interaction.response.send_message("❌ Role này cao hơn hoặc bằng role cao nhất của bạn.", ephemeral=True)
            return
        owner = guild.get_member(t["owner_id"])
        if owner is None:
            await interaction.response.send_message("Người mở ticket đã rời server.", ephemeral=True)
            return
        try:
            await owner.add_roles(role, reason=f"Ticket #{t['id']:04d} — cấp bởi {interaction.user}")
        except discord.Forbidden:
            await interaction.response.send_message("❌ Bot không đủ quyền cấp role này.", ephemeral=True)
            return
        await interaction.response.send_message(f"✅ Đã cấp {role.mention} cho {owner.mention}.")


async def setup(bot: commands.Bot):
    await bot.add_cog(Tickets(bot))
