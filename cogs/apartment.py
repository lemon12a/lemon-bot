"""Nhà trọ: /taicanho, /thuenha, /thanhtoanthue, /danhsachthue."""
from datetime import datetime, timedelta, timezone
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from core.db import InsufficientFunds
from core.helpers import deny, fmt, is_mod, money, no_account, remember, require_mod
from core.logs import send_log
from core.services import cfg, db


def _now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Apartment(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="taicanho", description="(Mod/Admin) Tạo một căn nhà trọ")
    @app_commands.describe(
        ma_can="Mã căn nhà (ví dụ: A101)",
        so_tien="Số tiền thuê mỗi kỳ (bỏ trống dùng mặc định trong file)",
        ngay_khoang_cach="Số ngày giữa các lần thu thuê (bỏ trống dùng mặc định trong file)",
    )
    @app_commands.guild_only()
    async def taicanho(
        self,
        interaction: discord.Interaction,
        ma_can: str,
        so_tien: Optional[app_commands.Range[int, 0, cfg.max_money]] = None,
        ngay_khoang_cach: Optional[app_commands.Range[int, 1, 365]] = None,
    ):
        if not await require_mod(interaction):
            return
        ma_can = ma_can.strip()
        if not ma_can or len(ma_can) > 50:
            return await deny(interaction, "Mã căn không hợp lệ (1-50 ký tự).")
        if db.get_apartment(interaction.guild_id, ma_can) is not None:
            return await deny(interaction, f"Mã căn **{ma_can}** đã tồn tại.")
        rent = so_tien if so_tien is not None else cfg.apartment_rent_amount()
        interval = ngay_khoang_cach if ngay_khoang_cach is not None else cfg.apartment_interval_days()
        try:
            ap = db.create_apartment(
                interaction.guild_id, ma_can, interaction.user.id, rent, interval, interaction.user.id
            )
        except Exception:
            return await deny(interaction, "Không tạo được căn nhà (bạn có thể chưa có tài khoản).")
        remember(interaction.guild_id, interaction.user)
        text = (
            f"🏠 Đã tạo căn **{ma_can}**: thu {money(rent)} mỗi {interval} ngày. "
            f"Chủ nhà: {interaction.user.mention}."
        )
        await interaction.response.send_message(text)
        await send_log(
            self.bot, "Tạo nhà trọ",
            f"{interaction.user.mention} tạo căn {ma_can}, thu {money(rent)} mỗi {interval} ngày.",
        )

    @app_commands.command(name="thuenha", description="Thuê một căn nhà trọ")
    @app_commands.describe(ma_can="Mã căn nhà muốn thuê")
    @app_commands.guild_only()
    async def thuenha(
        self, interaction: discord.Interaction, ma_can: str
    ):
        gid, uid = interaction.guild_id, interaction.user.id
        if db.get_user(gid, uid) is None:
            return await no_account(interaction)
        ma_can = ma_can.strip()
        ap = db.get_apartment(gid, ma_can)
        if ap is None or not ap["active"]:
            return await deny(interaction, f"Không tìm thấy căn **{ma_can}** hoặc căn đã bị khóa.")
        if db.get_tenant(gid, ma_can) is not None:
            return await deny(interaction, f"Căn **{ma_can}** đã có người thuê rồi.")
        max_per_user = cfg.apartment_max_per_user()
        if max_per_user > 0 and db.count_user_tenants(gid, uid) >= max_per_user:
            return await deny(interaction, f"Bạn đã thuê đủ {max_per_user} căn, không thể thu thêm.")
        try:
            db.assign_tenant(gid, ma_can, uid)
        except ValueError as e:
            return await deny(interaction, str(e))
        remember(gid, interaction.user)
        text = (
            f"🏠 {interaction.user.mention} đã thuê căn **{ma_can}**, "
            f"tiền thuê {money(ap['rent_amount'])} mỗi {ap['interval_days']} ngày."
        )
        await interaction.response.send_message(text)
        await send_log(self.bot, "Thuê nhà", f"{interaction.user.mention} thuê căn {ma_can}.")

    @thuenha.autocomplete("ma_can")
    async def thuenha_ma_can_autocomplete(self, interaction: discord.Interaction, current: str):
        gid = interaction.guild_id
        choices = []
        for ap in db.list_apartments(gid, active_only=True):
            if db.get_tenant(gid, ap["apartment_id"]) is not None:
                continue
            label = f"{ap['apartment_id']} · {money(ap['rent_amount'])}/{ap['interval_days']}ngày"
            if current.lower() in ap["apartment_id"].lower():
                choices.append(app_commands.Choice(name=label[:100], value=ap["apartment_id"]))
        return choices[:25]

    @app_commands.command(name="thanhtoanthue", description="(Mod/Admin) Thu tiền thuê từ các căn đến hạn")
    @app_commands.describe(ma_can="Căn cụ thể cần thu (bỏ trống = thu tất cả căn đến hạn)")
    @app_commands.guild_only()
    async def thanhtoanthue(
        self,
        interaction: discord.Interaction,
        ma_can: Optional[str] = None,
    ):
        if not await require_mod(interaction):
            return
        gid = interaction.guild_id
        if ma_can:
            ma_can = ma_can.strip()
            ap = db.get_apartment(gid, ma_can)
            if ap is None or not ap["active"]:
                return await deny(interaction, f"Không tìm thấy căn **{ma_can}** hoặc căn đã bị khóa.")
            due_list = [ap]
        else:
            due_list = db.rent_due(gid)
        if not due_list:
            return await deny(interaction, "Không có căn nào đến hạn thu thuê.")
        await interaction.response.defer(ephemeral=True)
        results = []
        skipped = []
        for ap in due_list:
            try:
                res = db.collect_rent(gid, ap["apartment_id"], interaction.user.id)
            except InsufficientFunds as e:
                skipped.append(f"{ap['apartment_id']} (không đủ tiền: {money(e.balance)})")
                continue
            except Exception:
                skipped.append(ap["apartment_id"])
                continue
            if res is None:
                skipped.append(ap["apartment_id"])
                continue
            if res["tenant_id"] is None:
                results.append(f"• {ap['apartment_id']}: phòng trống, kéo hạn.")
            else:
                tenant_mention = f"<@{res['tenant_id']}>"
                owner_mention = f"<@{res['owner_id']}>"
                results.append(
                    f"• {ap['apartment_id']}: {tenant_mention} trả {money(res['rent_amount'])}, "
                    f"chủ {owner_mention} nhận. Số dư người thuê: {money(res['balance'])}."
                )
        text = "\n".join(results) if results else "Không thu được tiền thuê nào."
        if skipped:
            text += f"\n\n⚠️ Bỏ qua: {', '.join(skipped)}"
        await interaction.followup.send(text[:4000], ephemeral=True)
        await send_log(
            self.bot, "Thu tiền thuê",
            f"{interaction.user.mention} thu thuê {len(results)} căn"
            + (f", bỏ qua {len(skipped)}" if skipped else "") + ".",
        )

    @app_commands.command(name="danhsachthue", description="Xem danh sách các căn nhà trọ")
    @app_commands.guild_only()
    async def danhsachthue(self, interaction: discord.Interaction):
        gid = interaction.guild_id
        apartments = db.list_apartments(gid, active_only=True)
        if not apartments:
            return await deny(interaction, "Chưa có căn nhà trọ nào.")
        lines = []
        for ap in apartments:
            tenant = db.get_tenant(gid, ap["apartment_id"])
            who = f"<@{tenant['user_id']}>" if tenant else "chưa có người thuê"
            due = ap["next_due"][:10]
            lines.append(
                f"**{ap['apartment_id']}** · thu {money(ap['rent_amount'])}/{ap['interval_days']}ngày · "
                f"hạn: {due} · {who}"
            )
        embed = discord.Embed(
            title="Danh sách nhà trọ", description="\n".join(lines)[:4000], color=discord.Color.blue()
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(Apartment(bot))
