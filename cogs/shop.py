"""Mua bán: /mua."""
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from core.db import AccountMissing, InsufficientFunds
from core.helpers import MAX_MONEY, channel_of, deny, fmt, money, no_account, remember
from core.logs import send_log
from core.services import cfg, db

OTHER = "khac"


class Shop(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="mua", description="Mua món đồ hoặc dịch vụ")
    @app_commands.describe(
        so_tien="Tổng số tiền",
        noi_dung="Mua gì",
    )
    @app_commands.guild_only()
    async def mua(
        self,
        interaction: discord.Interaction,
        so_tien: app_commands.Range[int, 1, MAX_MONEY],
        noi_dung: app_commands.Range[str, 1, 100],
    ):
        if cfg.owner_id is None:
            return await deny(interaction, "Chưa điền `owner_id` trong ids.json.")
        here = channel_of(interaction.channel)

        name, total, so_luong = noi_dung, so_tien, 1

        try:
            res = db.buy(
                interaction.guild_id, interaction.user.id, cfg.owner_id, here, name, so_luong, total
            )
        except AccountMissing as e:
            if e.user_id == interaction.user.id:
                return await no_account(interaction)
            return await deny(interaction, "Người quản lý kênh này chưa có tài khoản, hãy báo mod.")
        except InsufficientFunds as e:
            return await deny(interaction, f"Không đủ tiền. Bạn có {fmt(e.balance)} {cfg.currency}.")

        remember(interaction.guild_id, interaction.user)
        await interaction.response.send_message(
            f"🛒 {interaction.user.mention} mua {name}, hết {money(total)}.\n"
            f"Còn lại: {money(res['balance'])}",
            allowed_mentions=discord.AllowedMentions.none(),
        )

        detail = f"{interaction.user.mention} mua {name}: {money(total)}"
        if res["contractor_id"]:
            detail += (
                f"\nQuản lý <@{res['contractor_id']}> nhận {money(total - res['owner_cut'])}, "
                f"phần chủ {money(res['owner_cut'])} đã vào kho bạc."
            )
        else:
            detail += "\nKênh chưa có quản lý, tiền vào kho bạc."
        if interaction.user.id == cfg.owner_id:
            detail += "\nPhần chủ của bạn đã vào kho bạc."
        detail += f"\nKênh: <#{interaction.channel_id}>"
        await send_log(self.bot, "Mua hàng", detail)

async def setup(bot: commands.Bot):
    await bot.add_cog(Shop(bot))
