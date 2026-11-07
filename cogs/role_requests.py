"""Hệ thống xin nhận / gỡ role bằng nút bấm, có mod duyệt (giống ticket bot).

Luồng hoạt động:
  1. Admin cấu hình:   /roles setup  (kênh duyệt + role mod)
                       /roles add    (thêm role cho phép xin; có thể bật/tắt duyệt)
                       /roles panel  (đăng bảng có 2 nút: Xin nhận role / Xin gỡ role)
  2. Thành viên bấm nút -> chọn role trong menu (chỉ mình họ thấy) -> gửi yêu cầu.
  3. Yêu cầu hiện ở kênh duyệt kèm nút ✅ Duyệt / ❌ Từ chối. Mod bấm -> bot áp dụng
     (hoặc từ chối kèm lý do) và nhắn tin cho người yêu cầu.

Dữ liệu lưu trong role_requests.json (cùng thư mục).
"""
import logging
import time

import discord
from discord import app_commands
from discord.ext import commands

from utils.roles import assignable, is_dangerous
from utils.storage import JsonStore

log = logging.getLogger("role_requests")

store = JsonStore("role_requests.json", {"guilds": {}, "requests": {}, "next_id": 1})
MAX_ROLES = 25  # giới hạn của Discord cho 1 menu chọn


# ---------------------------------------------------------------- Lưu trữ
def load() -> dict:
    return store.load()


def save(data: dict) -> None:
    store.save(data)


def guild_cfg(data: dict, guild_id: int) -> dict:
    return data["guilds"].setdefault(
        str(guild_id), {"review_channel": None, "mod_role": None, "roles": []}
    )


# ---------------------------------------------------------------- Tiện ích
def is_reviewer(member: discord.Member, cfg: dict) -> bool:
    if member.guild_permissions.manage_roles:
        return True
    mod_role = cfg.get("mod_role")
    return bool(mod_role and any(r.id == mod_role for r in member.roles))


async def notify_user(guild: discord.Guild, user_id: int, text: str):
    """Nhắn tin riêng cho người yêu cầu (bỏ qua nếu họ tắt DM)."""
    try:
        user = guild.get_member(user_id) or await guild.fetch_member(user_id)
        await user.send(text)
    except discord.HTTPException:
        pass


def request_embed(req: dict, status: str = "pending", reviewer: discord.abc.User | None = None,
                  reason: str | None = None) -> discord.Embed:
    colors = {"pending": discord.Color.gold(), "approved": discord.Color.green(), "rejected": discord.Color.red()}
    action = "➕ Xin nhận role" if req["action"] == "add" else "➖ Xin gỡ role"
    embed = discord.Embed(title=f"Yêu cầu #{req['id']} — {action}", color=colors[status])
    embed.add_field(name="Người yêu cầu", value=f"<@{req['user_id']}>")
    embed.add_field(name="Role", value=", ".join(f"<@&{i}>" for i in req["role_ids"]))
    embed.add_field(name="Gửi lúc", value=f"<t:{req['created']}:R>")
    if status == "pending":
        embed.add_field(name="Trạng thái", value="⏳ Đang chờ duyệt", inline=False)
    elif status == "approved":
        embed.add_field(name="Trạng thái", value=f"✅ Đã duyệt bởi {reviewer.mention}", inline=False)
    else:
        text = f"❌ Từ chối bởi {reviewer.mention}"
        if reason:
            text += f"\n**Lý do:** {reason}"
        embed.add_field(name="Trạng thái", value=text, inline=False)
    return embed


def review_view(req_id: int) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(ApproveButton(req_id))
    view.add_item(RejectButton(req_id))
    return view


# ---------------------------------------------------------------- Nút duyệt / từ chối (bền vững)
class ApproveButton(discord.ui.DynamicItem[discord.ui.Button], template=r"rolereq:approve:(?P<id>[0-9]+)"):
    def __init__(self, req_id: int):
        super().__init__(
            discord.ui.Button(
                label="Duyệt", emoji="✅", style=discord.ButtonStyle.success,
                custom_id=f"rolereq:approve:{req_id}",
            )
        )
        self.req_id = req_id

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match, /):
        return cls(int(match["id"]))

    async def callback(self, interaction: discord.Interaction):
        data = load()
        cfg = guild_cfg(data, interaction.guild.id)
        if not is_reviewer(interaction.user, cfg):
            await interaction.response.send_message("❌ Bạn không có quyền duyệt yêu cầu.", ephemeral=True)
            return
        req = data["requests"].get(str(self.req_id))
        if not req or req["status"] != "pending":
            await interaction.response.send_message("Yêu cầu này đã được xử lý hoặc không tồn tại.", ephemeral=True)
            return

        guild = interaction.guild
        try:
            member = guild.get_member(req["user_id"]) or await guild.fetch_member(req["user_id"])
        except discord.NotFound:
            req.update(status="rejected", reviewer=interaction.user.id, reason="Người dùng đã rời server")
            save(data)
            await interaction.response.edit_message(
                embed=request_embed(req, "rejected", interaction.user, req["reason"]), view=None
            )
            return

        allowed_ids = {r["role_id"] for r in cfg["roles"]}
        roles = [guild.get_role(i) for i in req["role_ids"]]
        roles = [r for r in roles if r and r.id in allowed_ids and assignable(guild, r)]
        if not roles:
            await interaction.response.send_message(
                "❌ Không thể áp dụng: role đã bị xoá, bị gỡ khỏi danh sách, hoặc cao hơn role của bot.",
                ephemeral=True,
            )
            return

        try:
            if req["action"] == "add":
                await member.add_roles(*roles, reason=f"Yêu cầu #{req['id']} duyệt bởi {interaction.user}")
            else:
                await member.remove_roles(*roles, reason=f"Yêu cầu #{req['id']} duyệt bởi {interaction.user}")
        except discord.Forbidden:
            await interaction.response.send_message(
                "❌ Bot không đủ quyền. Hãy kéo role của bot lên cao hơn các role này.", ephemeral=True
            )
            return

        req.update(status="approved", reviewer=interaction.user.id)
        save(data)
        await interaction.response.edit_message(embed=request_embed(req, "approved", interaction.user), view=None)
        verb = "nhận" if req["action"] == "add" else "gỡ"
        await notify_user(
            guild, req["user_id"],
            f"✅ Yêu cầu {verb} role {', '.join(r.name for r in roles)} của bạn ở **{guild.name}** đã được duyệt.",
        )


class RejectModal(discord.ui.Modal, title="Từ chối yêu cầu"):
    reason = discord.ui.TextInput(
        label="Lý do (không bắt buộc)", style=discord.TextStyle.paragraph, required=False, max_length=200
    )

    def __init__(self, req_id: int):
        super().__init__()
        self.req_id = req_id

    async def on_submit(self, interaction: discord.Interaction):
        data = load()
        req = data["requests"].get(str(self.req_id))
        if not req or req["status"] != "pending":
            await interaction.response.send_message("Yêu cầu này đã được xử lý hoặc không tồn tại.", ephemeral=True)
            return
        reason = self.reason.value.strip() or None
        req.update(status="rejected", reviewer=interaction.user.id, reason=reason)
        save(data)
        await interaction.response.edit_message(embed=request_embed(req, "rejected", interaction.user, reason), view=None)
        text = f"❌ Yêu cầu role của bạn ở **{interaction.guild.name}** đã bị từ chối."
        if reason:
            text += f"\nLý do: {reason}"
        await notify_user(interaction.guild, req["user_id"], text)


class RejectButton(discord.ui.DynamicItem[discord.ui.Button], template=r"rolereq:reject:(?P<id>[0-9]+)"):
    def __init__(self, req_id: int):
        super().__init__(
            discord.ui.Button(
                label="Từ chối", emoji="❌", style=discord.ButtonStyle.danger,
                custom_id=f"rolereq:reject:{req_id}",
            )
        )
        self.req_id = req_id

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match, /):
        return cls(int(match["id"]))

    async def callback(self, interaction: discord.Interaction):
        data = load()
        cfg = guild_cfg(data, interaction.guild.id)
        if not is_reviewer(interaction.user, cfg):
            await interaction.response.send_message("❌ Bạn không có quyền duyệt yêu cầu.", ephemeral=True)
            return
        req = data["requests"].get(str(self.req_id))
        if not req or req["status"] != "pending":
            await interaction.response.send_message("Yêu cầu này đã được xử lý hoặc không tồn tại.", ephemeral=True)
            return
        await interaction.response.send_modal(RejectModal(self.req_id))


# ---------------------------------------------------------------- Gửi yêu cầu
async def submit_request(interaction: discord.Interaction, action: str, selected_ids: list[int]):
    await interaction.response.edit_message(content="⏳ Đang xử lý...", view=None)

    guild, member = interaction.guild, interaction.user
    data = load()
    cfg = guild_cfg(data, guild.id)
    by_id = {r["role_id"]: r for r in cfg["roles"]}

    # Role đang chờ duyệt của chính người này -> không gửi trùng
    pending = {
        rid
        for r in data["requests"].values()
        if r["status"] == "pending" and r["guild_id"] == guild.id
        and r["user_id"] == member.id and r["action"] == action
        for rid in r["role_ids"]
    }

    instant, need_review, skipped = [], [], []
    for rid in selected_ids:
        role, info = guild.get_role(rid), by_id.get(rid)
        if not role or not info or not assignable(guild, role):
            continue
        has = role in member.roles
        if (action == "add" and has) or (action == "remove" and not has):
            continue
        if rid in pending:
            skipped.append(role)
        elif info.get("needs_approval", True):
            need_review.append(role)
        else:
            instant.append(role)

    lines = []
    channel = guild.get_channel(cfg["review_channel"]) if cfg.get("review_channel") else None
    if need_review and channel is None:
        await interaction.edit_original_response(
            content="❌ Server chưa cấu hình kênh duyệt. Hãy báo admin dùng `/roles setup`."
        )
        return

    if instant:
        try:
            if action == "add":
                await member.add_roles(*instant, reason="Tự nhận role (không cần duyệt)")
            else:
                await member.remove_roles(*instant, reason="Tự gỡ role (không cần duyệt)")
            verb = "nhận" if action == "add" else "gỡ"
            lines.append(f"✅ Đã {verb} ngay: " + ", ".join(r.mention for r in instant))
        except discord.Forbidden:
            lines.append("❌ Bot không đủ quyền để cấp/gỡ một số role.")

    if need_review:
        req = {
            "id": data["next_id"], "guild_id": guild.id, "user_id": member.id,
            "action": action, "role_ids": [r.id for r in need_review],
            "status": "pending", "created": int(time.time()),
        }
        mod_role = guild.get_role(cfg["mod_role"]) if cfg.get("mod_role") else None
        try:
            msg = await channel.send(
                content=mod_role.mention if mod_role else None,
                embed=request_embed(req),
                view=review_view(req["id"]),
                allowed_mentions=discord.AllowedMentions(roles=[mod_role] if mod_role else False),
            )
        except discord.HTTPException:
            lines.append("❌ Không gửi được yêu cầu tới kênh duyệt. Hãy báo admin.")
        else:
            req["message_id"], req["channel_id"] = msg.id, channel.id
            data["requests"][str(req["id"])] = req
            data["next_id"] += 1
            save(data)
            lines.append(
                f"📨 Đã gửi yêu cầu **#{req['id']}** ({', '.join(r.mention for r in need_review)}). "
                "Bạn sẽ được nhắn tin khi có kết quả."
            )

    if skipped:
        lines.append("⏳ Đang chờ duyệt sẵn: " + ", ".join(r.mention for r in skipped))
    if not lines:
        lines.append("Không có thay đổi nào.")
    await interaction.edit_original_response(content="\n".join(lines))


# ---------------------------------------------------------------- Menu chọn role + bảng điều khiển
class RoleSelect(discord.ui.Select):
    def __init__(self, action: str, infos: list[dict]):
        options = [
            discord.SelectOption(
                label=i["label"][:100], value=str(i["role_id"]),
                emoji=i.get("emoji") or None, description=i.get("description") or None,
            )
            for i in infos
        ]
        placeholder = "Chọn role muốn nhận..." if action == "add" else "Chọn role muốn gỡ..."
        super().__init__(placeholder=placeholder, min_values=1, max_values=len(options), options=options)
        self.action = action

    async def callback(self, interaction: discord.Interaction):
        await submit_request(interaction, self.action, [int(v) for v in self.values])


async def open_menu(interaction: discord.Interaction, action: str):
    guild, member = interaction.guild, interaction.user
    cfg = guild_cfg(load(), guild.id)
    infos = []
    for info in cfg["roles"]:
        role = guild.get_role(info["role_id"])
        if not role or not assignable(guild, role):
            continue
        if (action == "add") != (role in member.roles):  # add: chưa có | remove: đang có
            infos.append(info)
    infos = infos[:MAX_ROLES]

    if not infos:
        text = "Bạn đã có tất cả role khả dụng rồi 🎉" if action == "add" else "Bạn chưa có role nào có thể gỡ."
        if not cfg["roles"]:
            text = "Server chưa có role nào để chọn. Hãy nhờ admin thêm bằng `/roles add`."
        await interaction.response.send_message(text, ephemeral=True)
        return

    view = discord.ui.View(timeout=120)
    view.add_item(RoleSelect(action, infos))
    prompt = "Chọn role bạn muốn **nhận**:" if action == "add" else "Chọn role bạn muốn **gỡ**:"
    await interaction.response.send_message(prompt, view=view, ephemeral=True)


class RolePanelView(discord.ui.View):
    """View bền vững: vẫn hoạt động sau khi bot khởi động lại."""

    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Xin nhận role", emoji="➕", style=discord.ButtonStyle.success, custom_id="rolepanel:add")
    async def add_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await open_menu(interaction, "add")

    @discord.ui.button(label="Xin gỡ role", emoji="➖", style=discord.ButtonStyle.secondary, custom_id="rolepanel:remove")
    async def remove_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await open_menu(interaction, "remove")


# ---------------------------------------------------------------- Lệnh quản trị
class RoleRequests(commands.Cog):
    help_title = "Role"
    help_order = 30

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_load(self):
        self.bot.add_view(RolePanelView())
        self.bot.add_dynamic_items(ApproveButton, RejectButton)

    roles = app_commands.Group(
        name="roles",
        description="Quản lý hệ thống xin role",
        guild_only=True,
        default_permissions=discord.Permissions(manage_roles=True),
    )

    @roles.command(name="setup", description="Chọn kênh nhận yêu cầu và role mod được ping")
    @app_commands.describe(review_channel="Kênh để mod duyệt yêu cầu", mod_role="Role mod được ping & quyền duyệt (tuỳ chọn)")
    @app_commands.checks.has_permissions(manage_roles=True)
    async def roles_setup(
        self, interaction: discord.Interaction,
        review_channel: discord.TextChannel, mod_role: discord.Role | None = None,
    ):
        me = review_channel.permissions_for(interaction.guild.me)
        if not (me.send_messages and me.embed_links):
            await interaction.response.send_message(
                f"❌ Bot cần quyền **Gửi tin nhắn** và **Nhúng liên kết** trong {review_channel.mention}.", ephemeral=True
            )
            return
        data = load()
        cfg = guild_cfg(data, interaction.guild.id)
        cfg["review_channel"] = review_channel.id
        cfg["mod_role"] = mod_role.id if mod_role else None
        save(data)
        await interaction.response.send_message(
            f"✅ Kênh duyệt: {review_channel.mention}"
            + (f"\n✅ Role mod: {mod_role.mention}" if mod_role else "\nChỉ người có quyền **Manage Roles** mới duyệt được."),
            ephemeral=True,
        )

    @roles.command(name="add", description="Cho phép thành viên xin một role")
    @app_commands.describe(
        role="Role cho phép xin", label="Tên hiển thị (mặc định là tên role)",
        emoji="Emoji (tuỳ chọn)", description="Mô tả ngắn (tuỳ chọn)",
        approval="Cần mod duyệt? (mặc định: có)",
    )
    @app_commands.checks.has_permissions(manage_roles=True)
    async def roles_add(
        self, interaction: discord.Interaction, role: discord.Role,
        label: str | None = None, emoji: str | None = None,
        description: str | None = None, approval: bool = True,
    ):
        guild = interaction.guild
        if not assignable(guild, role):
            await interaction.response.send_message(
                "❌ Role không hợp lệ hoặc cao hơn/bằng role của bot. "
                "Hãy kéo role của bot lên cao hơn trong Cài đặt server → Vai trò.", ephemeral=True,
            )
            return
        if is_dangerous(role):
            await interaction.response.send_message(
                "❌ Role này có quyền quản trị/nhạy cảm (admin, kick, ban, quản lý role...). "
                "Vì an toàn, không cho phép thêm vào danh sách xin role.", ephemeral=True,
            )
            return
        if emoji:
            pe = discord.PartialEmoji.from_str(emoji.strip())
            if pe.id is None and emoji.strip().isascii():
                await interaction.response.send_message(
                    "❌ Emoji không hợp lệ. Hãy dùng emoji thật (🎮) hoặc emoji tuỳ chỉnh của server.", ephemeral=True
                )
                return

        data = load()
        cfg = guild_cfg(data, guild.id)
        if any(r["role_id"] == role.id for r in cfg["roles"]):
            await interaction.response.send_message("Role này đã có trong danh sách.", ephemeral=True)
            return
        if len(cfg["roles"]) >= MAX_ROLES:
            await interaction.response.send_message(f"Tối đa {MAX_ROLES} role.", ephemeral=True)
            return
        cfg["roles"].append({
            "role_id": role.id, "label": (label or role.name)[:100],
            "emoji": emoji.strip() if emoji else None,
            "description": description[:100] if description else None,
            "needs_approval": approval,
        })
        save(data)
        note = "cần mod duyệt" if approval else "nhận ngay, không cần duyệt"
        await interaction.response.send_message(f"✅ Đã thêm {role.mention} ({note})", ephemeral=True)

    @roles.command(name="remove", description="Xoá một role khỏi danh sách cho phép xin")
    @app_commands.describe(role="Role cần xoá khỏi danh sách")
    @app_commands.checks.has_permissions(manage_roles=True)
    async def roles_remove(self, interaction: discord.Interaction, role: discord.Role):
        data = load()
        cfg = guild_cfg(data, interaction.guild.id)
        before = len(cfg["roles"])
        cfg["roles"] = [r for r in cfg["roles"] if r["role_id"] != role.id]
        if len(cfg["roles"]) == before:
            await interaction.response.send_message("Role này không có trong danh sách.", ephemeral=True)
            return
        save(data)
        await interaction.response.send_message(f"🗑️ Đã xoá {role.mention} khỏi danh sách.", ephemeral=True)

    @roles.command(name="list", description="Xem cấu hình hiện tại")
    @app_commands.checks.has_permissions(manage_roles=True)
    async def roles_list(self, interaction: discord.Interaction):
        data = load()
        cfg = guild_cfg(data, interaction.guild.id)
        ch = f"<#{cfg['review_channel']}>" if cfg.get("review_channel") else "*chưa đặt*"
        mod = f"<@&{cfg['mod_role']}>" if cfg.get("mod_role") else "*không có*"
        lines = [f"**Kênh duyệt:** {ch}", f"**Role mod:** {mod}", ""]
        if cfg["roles"]:
            for r in cfg["roles"]:
                flag = "🔒 duyệt" if r.get("needs_approval", True) else "⚡ tự động"
                lines.append(f"{r.get('emoji') or '•'} **{r['label']}** → <@&{r['role_id']}> ({flag})")
        else:
            lines.append("Chưa có role nào. Dùng `/roles add`.")
        pending = sum(
            1 for r in data["requests"].values()
            if r["status"] == "pending" and r["guild_id"] == interaction.guild.id
        )
        lines.append(f"\n**Yêu cầu đang chờ:** {pending}")
        await interaction.response.send_message("\n".join(lines), ephemeral=True)

    @roles.command(name="panel", description="Đăng bảng xin role vào một kênh")
    @app_commands.describe(channel="Kênh đăng bảng (mặc định là kênh hiện tại)", title="Tiêu đề", description="Nội dung")
    @app_commands.checks.has_permissions(manage_roles=True)
    async def roles_panel(
        self, interaction: discord.Interaction, channel: discord.TextChannel | None = None,
        title: str = "🎭 Nhận & gỡ role",
        description: str = "Bấm nút bên dưới để xin nhận hoặc gỡ role.\nYêu cầu sẽ được mod xem xét và bạn sẽ được nhắn tin khi có kết quả.",
    ):
        channel = channel or interaction.channel
        cfg = guild_cfg(load(), interaction.guild.id)
        if not cfg["roles"]:
            await interaction.response.send_message("Hãy thêm ít nhất một role bằng `/roles add` trước.", ephemeral=True)
            return
        embed = discord.Embed(title=title, description=description, color=discord.Color.blurple())
        try:
            await channel.send(embed=embed, view=RolePanelView())
        except discord.Forbidden:
            await interaction.response.send_message(f"❌ Bot không có quyền gửi tin nhắn trong {channel.mention}.", ephemeral=True)
            return
        await interaction.response.send_message(f"✅ Đã đăng bảng ở {channel.mention}", ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(RoleRequests(bot))
