"""Mua bán: /mua."""
from typing import Optional

import discord
from discord import app_commands
from discord.ext import commands

from core.db import AccountMissing, InsufficientFunds
from core.helpers import MAX_MONEY, category_of, deny, fmt, money, no_account, remember
from core.logs import send_log
from core.services import cfg, db

OTHER = "khac"


class Shop(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="mua", description="Mua món đồ hoặc dịch vụ")
    @app_commands.describe(
        mon="Chọn trong danh sách; chọn 'Khác' để tự nhập",
        so_luong="Mặc định là 1",
        so_tien="Chỉ dùng với 'Khác': tổng số tiền",
        noi_dung="Chỉ dùng với 'Khác': mua gì",
    )
    @app_commands.guild_only()
    async def mua(
        self,
        interaction: discord.Interaction,
        mon: str,
        so_luong: app_commands.Range[int, 1, 20] = 1,
        so_tien: Optional[app_commands.Range[int, 1, MAX_MONEY]] = None,
        noi_dung: Optional[app_commands.Range[str, 1, 100]] = None,
    ):
        if cfg.owner_id is None:
            return await deny(interaction, "Chưa điền `owner_id` trong ids.json.")
        here = category_of(interaction.channel)

        if mon == OTHER:
            if so_tien is None or noi_dung is None:
                return await deny(interaction, "Với 'Khác', hãy điền cả `so_tien` và `noi_dung`.")
            if so_luong != 1:
                return await deny(interaction, "Với 'Khác', `so_tien` đã là tổng tiền, không cần `so_luong`.")
            name, total, area_id = noi_dung, so_tien, here
        else:
            item = cfg.item(mon)
            if item is None:
                return await deny(interaction, "Không có món này, hãy chọn từ danh sách gợi ý.")
            if so_tien is not None or noi_dung is not None:
                return await deny(interaction, "`so_tien` và `noi_dung` chỉ dùng khi chọn 'Khác'.")
            area_id = cfg.area_id(item.get("khu"))
            if area_id and area_id != here:
                area = interaction.guild.get_channel(area_id)
                where = area.name if area else item["khu"]
                return await deny(interaction, f"Món này chỉ mua được ở khu **{where}**.")
            name, total = item["name"], item["price"] * so_luong

        try:
            res = db.buy(
                interaction.guild_id, interaction.user.id, cfg.owner_id, area_id, name, so_luong, total
            )
        except AccountMissing as e:
            if e.user_id == interaction.user.id:
                return await no_account(interaction)
            return await deny(interaction, "Người thầu khu này chưa có tài khoản, hãy báo mod.")
        except InsufficientFunds as e:
            return await deny(interaction, f"Không đủ tiền. Bạn có {fmt(e.balance)} {cfg.currency}.")

        remember(interaction.guild_id, interaction.user)
        await interaction.response.send_message(
            f"🛒 {interaction.user.mention} mua {so_luong} × {name}, hết {money(total)}.\n"
            f"Còn lại: {money(res['balance'])}",
            allowed_mentions=discord.AllowedMentions.none(),
        )

        detail = f"{interaction.user.mention} mua {so_luong} × {name}: {money(total)}"
        if res["contractor_id"]:
            detail += (
                f"\nNgười thầu <@{res['contractor_id']}> nhận {money(total - res['owner_cut'])}, "
                f"chủ thu {money(res['owner_cut'])}"
            )
        else:
            detail += "\nKhu chưa thầu, tiền vào ví chủ."
        detail += f"\nKênh: <#{interaction.channel_id}>"
        await send_log(self.bot, "Mua hàng", detail)

    @mua.autocomplete("mon")
    async def mon_autocomplete(self, interaction: discord.Interaction, current: str):
        here = category_of(interaction.channel)
        choices = []
        for item in cfg.items:
            area_id = cfg.area_id(item.get("khu"))
            if area_id and area_id != here:
                continue  # chỉ hiện món của khu đang đứng
            label = f"{item['name']} · {fmt(item['price'])} {cfg.currency}"
            if current.lower() in label.lower():
                choices.append(app_commands.Choice(name=label[:100], value=item["id"]))
        # Discord cho tối đa 25 gợi ý, luôn chừa 1 chỗ cho "Khác"
        return choices[:24] + [app_commands.Choice(name="Khác (tự nhập số tiền)", value=OTHER)]


async def setup(bot: commands.Bot):
    await bot.add_cog(Shop(bot))
