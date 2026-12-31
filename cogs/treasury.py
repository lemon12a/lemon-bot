"""Kho bạc: /khobac, /rutkhobac."""
import discord
from discord import app_commands
from discord.ext import commands

from core.db import InsufficientFunds, MoneyLimitExceeded, AccountMissing
from core.helpers import MAX_MONEY, deny, fmt, is_owner, money, no_account
from core.logs import send_log
from core.services import cfg, db


class Treasury(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="khobac", description="Xem số dư kho bạc")
    @app_commands.guild_only()
    async def khobac(self, interaction: discord.Interaction):
        if not is_owner(interaction.user):
            return await deny(interaction, "Lệnh này chỉ dành cho chủ.")
        bal = db.treasury_balance(interaction.guild_id)
        txs = db.treasury_transactions(interaction.guild_id, 10)
        lines = [f"🏦 Số dư kho bạc: {money(bal)}"]
        if txs:
            lines.append("Giao dịch gần đây:")
            for t in txs:
                sign = "+" if t["delta"] >= 0 else ""
                lines.append(f"• {sign}{fmt(t['delta'])} — {t['reason']}")
        await interaction.response.send_message("\n".join(lines), ephemeral=True)

    @app_commands.command(name="rutkhobac", description="Rút tiền từ kho bạc")
    @app_commands.describe(so_tien="Số tiền muốn rút")
    @app_commands.guild_only()
    async def rutkhobac(
        self, interaction: discord.Interaction, so_tien: app_commands.Range[int, 1, MAX_MONEY]
    ):
        if not is_owner(interaction.user):
            return await deny(interaction, "Lệnh này chỉ dành cho chủ.")
        try:
            res = db.withdraw_treasury(interaction.guild_id, interaction.user.id, so_tien)
        except InsufficientFunds as e:
            return await deny(interaction, f"Kho bạc không đủ tiền. Còn {fmt(e.balance)} {cfg.currency}.")
        except MoneyLimitExceeded as e:
            return await deny(interaction, f"Vượt giới hạn tiền tối đa ({fmt(e.limit)}).")
        except Exception as e:
            from core.db import AccountMissing
            if isinstance(e, AccountMissing):
                return await no_account(interaction)
            raise
        await interaction.response.send_message(
            f"✅ Rút {money(so_tien)} từ kho bạc.\n"
            f"Ví: {money(res['owner_balance'])}\n"
            f"Kho bạc còn: {money(res['treasury_balance'])}",
            ephemeral=True,
        )
        await send_log(
            self.bot, "Rút kho bạc",
            f"{interaction.user.mention} rút {money(so_tien)} từ kho bạc. Kho còn {money(res['treasury_balance'])}.",
        )


async def setup(bot: commands.Bot):
    await bot.add_cog(Treasury(bot))
