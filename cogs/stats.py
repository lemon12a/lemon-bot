"""Thống kê server.

- Bảng thống kê là MỘT tin nhắn embed duy nhất trong kênh riêng (STATS_CHANNEL_ID).
- Bot tự chỉnh sửa tin nhắn đó định kỳ, không bao giờ tự gửi tin mới.
- Lệnh /serverstats (chỉ Admin): tạo tin nhắn nếu chưa có, còn có rồi thì chỉ làm mới.
- ID tin nhắn được lưu trong data/stats_message.json để bot khởi động lại vẫn chỉnh sửa đúng tin cũ.
"""
import asyncio
import json
import logging
from pathlib import Path

import discord
from discord import app_commands
from discord.ext import commands, tasks

import config

log = logging.getLogger("bot.stats")

STATE_FILE = Path(__file__).resolve().parent.parent / "data" / "stats_message.json"


class StatsError(Exception):
    """Lỗi có thể nói thẳng cho Admin biết (sai cấu hình, thiếu quyền...)."""


def _load_state() -> dict | None:
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def _save_state(channel_id: int, message_id: int) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(
        json.dumps({"channel_id": channel_id, "message_id": message_id}),
        encoding="utf-8",
    )


class Stats(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._lock = asyncio.Lock()  # tránh 2 Admin bấm lệnh cùng lúc tạo ra 2 tin nhắn

    async def cog_load(self):
        self.refresh_loop.change_interval(minutes=config.STATS_UPDATE_MINUTES)
        self.refresh_loop.start()

    async def cog_unload(self):
        self.refresh_loop.cancel()

    # ---------- Dựng nội dung ----------

    def _get_channel(self) -> discord.TextChannel:
        if not config.STATS_CHANNEL_ID:
            raise StatsError("Chưa điền `STATS_CHANNEL_ID` trong file .env.")
        channel = self.bot.get_channel(config.STATS_CHANNEL_ID)
        if not isinstance(channel, discord.TextChannel):
            raise StatsError("Không thấy kênh thống kê (sai ID, hoặc bot không có quyền xem kênh).")
        return channel

    async def _build_embed(self, guild: discord.Guild) -> tuple[discord.Embed, list[int]]:
        if not guild.chunked:  # đảm bảo cache thành viên đầy đủ trước khi đếm
            await guild.chunk()

        total = guild.member_count or len(guild.members)
        bots = sum(1 for m in guild.members if m.bot)  # Discord tự đánh dấu bot, không cần role "Bot"
        humans = total - bots

        role_lines: list[str] = []
        missing: list[int] = []
        for role_id in config.STATS_ROLE_IDS:  # đúng thứ tự bạn khai báo
            role = guild.get_role(role_id)
            if role is None:
                missing.append(role_id)
                continue
            role_lines.append(f"{role.mention}: **{len(role.members):,}**")

        embed = discord.Embed(
            title="📊 Thống kê server",
            color=discord.Color.gold(),
            timestamp=discord.utils.utcnow(),  # hiện "cập nhật lúc ..." ở chân embed
        )
        if guild.icon:
            embed.set_thumbnail(url=guild.icon.url)
        embed.add_field(name="👥 Tổng thành viên", value=f"**{total:,}**", inline=True)
        embed.add_field(name="🧑 Người dùng", value=f"**{humans:,}**", inline=True)
        embed.add_field(name="🤖 Bot", value=f"**{bots:,}**", inline=True)
        if role_lines:
            embed.add_field(name="🎭 Theo role", value="\n".join(role_lines), inline=False)
        embed.set_footer(text=f"Tự động cập nhật mỗi {config.STATS_UPDATE_MINUTES} phút")

        if missing:
            log.warning("Không tìm thấy role trong server: %s", ", ".join(map(str, missing)))
        return embed, missing

    # ---------- Tạo / chỉnh sửa tin nhắn ----------

    async def _sync(self, *, create: bool) -> tuple[str, list[int]]:
        """Chỉnh sửa tin nhắn thống kê. Chỉ khi create=True mới được phép gửi tin mới.

        Trả về ("updated" | "created", danh sách role ID không tìm thấy).
        """
        channel = self._get_channel()
        embed, missing = await self._build_embed(channel.guild)

        state = _load_state()
        if state and state.get("channel_id") == channel.id:
            try:
                await channel.get_partial_message(state["message_id"]).edit(embed=embed)
                return "updated", missing
            except discord.NotFound:
                log.warning("Tin nhắn thống kê đã bị xoá khỏi kênh.")

        if not create:
            raise StatsError("Không tìm thấy tin nhắn thống kê. Hãy chạy /serverstats để tạo lại.")

        message = await channel.send(embed=embed)
        _save_state(channel.id, message.id)
        return "created", missing

    @tasks.loop(minutes=10)  # chu kỳ thật được đặt lại từ config trong cog_load
    async def refresh_loop(self):
        if _load_state() is None:
            return  # chưa ai chạy /serverstats lần đầu thì chưa có gì để chỉnh sửa
        try:
            async with self._lock:
                await self._sync(create=False)
        except StatsError as e:
            log.warning("Bỏ qua lượt cập nhật stats: %s", e)
        except discord.HTTPException:
            log.exception("Không chỉnh sửa được tin nhắn stats")
        except Exception:
            log.exception("Lỗi không mong đợi khi cập nhật stats")  # nuốt lỗi để vòng lặp không bị dừng

    @refresh_loop.before_loop
    async def _before_refresh_loop(self):
        await self.bot.wait_until_ready()

    # ---------- Lệnh ----------

    @app_commands.command(
        name="serverstats",
        description="Tạo bảng thống kê server (nếu chưa có) hoặc làm mới ngay (chỉ Admin)",
    )
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)  # ẩn khỏi danh sách lệnh của người không phải Admin
    @app_commands.checks.has_permissions(administrator=True)  # chặn thật sự ở phía bot
    async def serverstats(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        try:
            async with self._lock:
                status, missing = await self._sync(create=True)
        except StatsError as e:
            await interaction.followup.send(f"❌ {e}", ephemeral=True)
            return
        except discord.Forbidden:
            await interaction.followup.send(
                "❌ Bot thiếu quyền trong kênh thống kê "
                "(cần: Xem kênh, Gửi tin nhắn, Nhúng liên kết, Xem lịch sử tin nhắn).",
                ephemeral=True,
            )
            return

        if status == "created":
            text = f"✅ Đã tạo bảng thống kê tại <#{config.STATS_CHANNEL_ID}>."
        else:
            text = "✅ Đã làm mới bảng thống kê (không tạo tin nhắn mới)."
        if missing:
            text += "\n⚠️ Không tìm thấy role ID: " + ", ".join(f"`{i}`" for i in missing)
        await interaction.followup.send(text, ephemeral=True)

    async def cog_app_command_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError):
        if isinstance(error, app_commands.MissingPermissions):
            message = "❌ Lệnh này chỉ dành cho Admin."
        else:
            log.error("Lỗi lệnh /serverstats", exc_info=error)
            message = "❌ Có lỗi xảy ra, xem log của bot để biết thêm."
        if interaction.response.is_done():
            await interaction.followup.send(message, ephemeral=True)
        else:
            await interaction.response.send_message(message, ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(Stats(bot))