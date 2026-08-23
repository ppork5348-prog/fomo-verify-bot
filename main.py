import asyncio
import os
import logging

import discord
from discord import app_commands
from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

DISCORD_TOKEN = os.getenv("DISCORD_TOKEN", "").strip()
VERIFIED_ROLE_ID = int(os.getenv("VERIFIED_ROLE_ID", "0") or "0")
LOG_CHANNEL_ID = int(os.getenv("LOG_CHANNEL_ID", "0") or "0")

if not DISCORD_TOKEN:
    raise SystemExit("❌ Set DISCORD_TOKEN in .env")
if VERIFIED_ROLE_ID == 0:
    raise SystemExit("❌ Set VERIFIED_ROLE_ID in .env")
if LOG_CHANNEL_ID == 0:
    raise SystemExit("❌ Set LOG_CHANNEL_ID in .env")

logger.info("✅ Environment loaded")


class UsernameModal(discord.ui.Modal, title="FOMO Verification"):
    username = discord.ui.TextInput(
        label="FOMO username",
        placeholder="Enter your fomo.family username",
        min_length=1,
        max_length=32,
        required=True,
    )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)

        handle = str(self.username).strip()
        logger.info(f"🔍 User {interaction.user} entered username: {handle}")

        if not handle:
            await interaction.followup.send("❌ Please enter a username.", ephemeral=True)
            return

        member = interaction.user
        if not isinstance(member, discord.Member):
            await interaction.followup.send("❌ This must be used in a server.", ephemeral=True)
            return

        if not interaction.guild:
            await interaction.followup.send("❌ This must be used in a server.", ephemeral=True)
            return

        role = interaction.guild.get_role(VERIFIED_ROLE_ID)
        if role is None:
            await interaction.followup.send("❌ Verification role not configured.", ephemeral=True)
            return

        if role in member.roles:
            await interaction.followup.send("✅ You are already verified!", ephemeral=True)
            return

        try:
            await member.add_roles(role, reason=f"Verified FOMO user: {handle}")
        except discord.Forbidden:
            logger.error(f"❌ No permission to assign role to {member.id}")
            await interaction.followup.send(
                "❌ I don't have permission to assign roles. "
                "Make sure my role is above the verified role.",
                ephemeral=True,
            )
            return
        except discord.HTTPException as e:
            logger.error(f"❌ Failed to add role: {e}")
            await interaction.followup.send("❌ An error occurred. Try again.", ephemeral=True)
            return

        logger.info(f"✅ Verified {member.id} as {handle}")

        await interaction.followup.send(
            f"✅ {member.mention} verified with username **{handle}**.\n"
            f"You now have the {role.mention} role.",
            ephemeral=True,
        )

        bot = interaction.client
        if isinstance(bot, Bot):
            asyncio.create_task(bot.log_verification(member, handle))


class VerifyView(discord.ui.View):
    def __init__(self) -> None:
        super().__init__(timeout=None)

    @discord.ui.button(label="Verify", style=discord.ButtonStyle.primary, custom_id="fomo_verify")
    async def verify(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await interaction.response.send_modal(UsernameModal())


class Bot(discord.Client):
    def __init__(self) -> None:
        intents = discord.Intents.default()
        intents.members = True
        super().__init__(intents=intents)
        self.tree = app_commands.CommandTree(self)

    async def setup_hook(self) -> None:
        self.add_view(VerifyView())
        await self.tree.sync()
        logger.info("✅ Bot setup complete")

    async def log_verification(self, member: discord.Member, handle: str) -> None:
        try:
            logger.info(f"📝 Attempting to log verification for {member.id}")
            logger.info(f"📝 Log channel ID: {LOG_CHANNEL_ID}")

            channel = self.get_channel(LOG_CHANNEL_ID)
            if channel is None:
                logger.warning(f"⚠️ Channel not found in cache, fetching...")
                channel = await self.fetch_channel(LOG_CHANNEL_ID)

            if not isinstance(channel, discord.TextChannel):
                logger.error(f"❌ Log channel {LOG_CHANNEL_ID} is not a text channel")
                logger.error(f"❌ Channel type: {type(channel)}")
                return

            logger.info(f"✅ Found log channel: #{channel.name}")

            perms = channel.permissions_for(channel.guild.me)
            logger.info(f"📋 Bot permissions: Send={perms.send_messages}, Embed={perms.embed_links}")

            if not perms.send_messages:
                logger.error(f"❌ Bot cannot send messages in {channel.name}")
                return

            embed = discord.Embed(
                title="✅ User Verified",
                description=f"{member.mention} verified with username **{handle}**",
                color=discord.Color.green(),
                timestamp=discord.utils.utcnow()
            )
            embed.add_field(
                name="Discord User",
                value=f"{member} (`{member.id}`)\n{member.mention}",
                inline=False
            )
            embed.add_field(name="FOMO Username", value=handle, inline=False)
            embed.set_footer(text=f"User ID: {member.id}")

            await channel.send(embed=embed)
            logger.info(f"✅ Log sent to #{channel.name}")

        except discord.Forbidden as e:
            logger.error(f"❌ Permission denied in log channel: {e}")
        except discord.HTTPException as e:
            logger.error(f"❌ HTTP error sending log: {e}")
        except Exception as e:
            logger.error(f"❌ Unexpected error in log_verification: {e}")
            import traceback
            logger.error(traceback.format_exc())

    async def on_ready(self) -> None:
        logger.info(f"✅ Logged in as {self.user} ({self.user.id})")


bot = Bot()


@bot.tree.command(name="verify", description="Post the FOMO verification panel")
@app_commands.default_permissions(manage_guild=True)
async def verify_command(interaction: discord.Interaction) -> None:
    embed = discord.Embed(
        title="🔐 FOMO Verification",
        description="Click **Verify** and enter your FOMO username.",
        color=discord.Color.blurple(),
    )
    await interaction.response.send_message(embed=embed, view=VerifyView())


@bot.tree.command(name="test_log", description="Test the log channel")
@app_commands.default_permissions(manage_guild=True)
async def test_log(interaction: discord.Interaction) -> None:
    await interaction.response.defer(ephemeral=True)

    try:
        channel = bot.get_channel(LOG_CHANNEL_ID)
        if channel is None:
            channel = await bot.fetch_channel(LOG_CHANNEL_ID)

        if not isinstance(channel, discord.TextChannel):
            await interaction.followup.send(f"❌ Channel {LOG_CHANNEL_ID} is not a text channel", ephemeral=True)
            return

        await channel.send("🧪 **Test message from FOMO Bot!**\nThis verifies the log channel is working.")
        await interaction.followup.send(f"✅ Test message sent to #{channel.name}!", ephemeral=True)

    except Exception as e:
        await interaction.followup.send(f"❌ Error: {e}", ephemeral=True)


if __name__ == "__main__":
    logger.info("🚀 Starting bot...")
    bot.run(DISCORD_TOKEN)
