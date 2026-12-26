"""Công ty: /chamcong."""
from datetime import datetime

import discord
from discord import app_commands
from discord.ext import commands

from core.db import AlreadyCheckedIn
from core.helpers import check_channel, deny, money, no_account, remember
from core.logs import send_log
from core.services import cfg, db


class Company(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="chamcong", description="Chấm công ở công ty để nhận lương ca hiện tại")
    @app_commands.guild_only()
    async def chamcong(self, interaction: discord.Interaction):
        if not await check_channel(interaction, "cong_ty", "kênh công ty"):
            return
        gid, uid = interaction.guild_id, interaction.user.id
        if db.get_user(gid, uid) is None:
            return await no_account(interaction)

        remember(gid, interaction.user)
        now = datetime.now(cfg.tz)
        shift = cfg.current_shift(now.strftime("%H:%M"))
        if shift is None:
            lines = "\n".join(f"• {s['name']}: {s['start']} – {s['end']}" for s in cfg.shifts)
            return await deny(interaction, f"Công ty đang đóng cửa. Các ca làm việc:\n{lines}")

        try:
            res = db.checkin(
                gid,
                uid,
                now.strftime("%Y-%m-%d"),
                shift["id"],
                lambda total: cfg.rank_for(total)["salary_per_shift"],
            )
        except AlreadyCheckedIn:
            return await deny(interaction, f"Bạn đã chấm công **{shift['name']}** rồi, hãy quay lại ca sau.")

        old_rank = cfg.rank_for(res["old_total"])
        new_rank = cfg.rank_for(res["new_total"])
        text = (
            f"💼 {interaction.user.mention} chấm công **{shift['name']}**, "
            f"nhận {money(res['salary'])}.\n"
            f"Số dư: {money(res['balance'])} · Hôm nay: "
            f"{res['today_count']}/{cfg.max_checkins_per_day} ca"
        )
        if new_rank["name"] != old_rank["name"]:
            text += (
                f"\n🎉 Chúc mừng, bạn được thăng chức lên **{new_rank['name']}**! "
                f"Lương mỗi ca giờ là {money(new_rank['salary_per_shift'])}."
            )
        await interaction.response.send_message(text)
        await send_log(
            self.bot, "Chấm công",
            f"{interaction.user.mention} · {shift['name']} · +{money(res['salary'])}",
        )


async def setup(bot: commands.Bot):
    await bot.add_cog(Company(bot))
