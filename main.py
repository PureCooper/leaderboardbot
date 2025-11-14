import discord
import os
import asyncio
from dotenv import load_dotenv
from discord.ext import commands
from discord import app_commands
import re

load_dotenv()
token = os.getenv("DISCORD_TOKEN")

intents = discord.Intents.default()
intents.message_content = True
intents.members = True
bot = commands.Bot(command_prefix="!", intents=intents)

# ===============================
# HARDCODED USER WHITELIST
# ===============================
ALLOWED_USER_IDS = [
    158479265757659136,
    515485271395926018,
    287835458585493504
]


def is_user_allowed(interaction: discord.Interaction) -> bool:
    return interaction.user.id in ALLOWED_USER_IDS


# ===============================
# SHARED HELPER
# ===============================

async def format_entry(entry_value: str) -> str:
    """
    Convert "UserID1|UserID2|UserID3;Time;Link" → "@User1, @User2, @User3 — Time — [Proof](Link)"
    Uses ; as separators to avoid comma conflicts in names
    """
    parts = [p.strip() for p in entry_value.split(';')]  # Change to ;
    if len(parts) < 3:
        return entry_value

    user_ids_str, time, link = parts[0], parts[1], parts[2]

    # Split multiple user IDs by | and format each one
    user_ids = [uid.strip() for uid in user_ids_str.split('|') if uid.strip()]
    user_mentions = []

    for user_id_str in user_ids:
        # Just use the text as-is (could be **Name** or user ID)
        user_mentions.append(user_id_str)

    # Join all user mentions with commas
    users_display = ', '.join(user_mentions)

    return f"{users_display} — {time} — [Proof]({link})"


# ===============================
# POST COLLECTION STORAGE
# ===============================

user_collections = {}  # {user_id: [list_of_posts]}


# ===============================
# MODALS
# ===============================

class AddPostModal(discord.ui.Modal, title="Add Post to Collection"):
    title_input = discord.ui.TextInput(label="Post Title", required=True, placeholder="Boss/Raid - Week 1")
    first_place = discord.ui.TextInput(
        label="1st Place (Names;Time;Link)",
        required=True,
        placeholder="**Player One**|**Player Two**;18:12.0;https://example.com/image1.png",
        style=discord.TextStyle.paragraph
    )
    second_place = discord.ui.TextInput(
        label="2nd Place (Names;Time;Link)",
        required=True,
        placeholder="**Player One**|**Player Two**;18:13.0;https://example.com/image2.png",
        style=discord.TextStyle.paragraph
    )
    third_place = discord.ui.TextInput(
        label="3rd Place (Names;Time;Link)",
        required=True,
        placeholder="**Player One**|**Player Two**;18:14.0;https://example.com/image3.png",
        style=discord.TextStyle.paragraph
    )

    async def on_submit(self, interaction: discord.Interaction):
        user_id = interaction.user.id

        # Store post data temporarily
        if user_id not in user_collections:
            user_collections[user_id] = []

        user_collections[user_id].append({
            'title': self.title_input.value,
            'first_place': self.first_place.value,
            'second_place': self.second_place.value,
            'third_place': self.third_place.value,
            'thumbnail_url': None  # Store CDN link instead of file
        })

        await interaction.response.send_message(
            f"✅ Post added to collection! You now have {len(user_collections[user_id])} post(s).\n"
            f"Please send a CDN link for the thumbnail image in this channel (e.g., https://i.imgur.com/abc123.png)",
            ephemeral=True
        )

        def check(m: discord.Message):
            return m.author.id == user_id and m.channel == interaction.channel and m.content

        try:
            msg: discord.Message = await bot.wait_for('message', check=check, timeout=120)

            # Store the CDN link directly
            cdn_link = msg.content.strip()
            user_collections[user_id][-1]['thumbnail_url'] = cdn_link
            await msg.delete()
            await interaction.followup.send(
                "✅ Thumbnail URL saved! Use `/add` to add another post or `/finish` to post them all.", ephemeral=True)

        except TimeoutError:
            await interaction.followup.send(
                "⏰ Timeout! Post saved without thumbnail. Use `/add` to add another or `/finish` to post.",
                ephemeral=True)


class EditPostModal(discord.ui.Modal, title="Edit Post"):
    def __init__(self, message: discord.Message):
        super().__init__()
        self.message = message
        self.embeds = message.embeds if message.embeds else []

        if len(self.embeds) > 0:
            embed = self.embeds[0]

            # Get the description and split into lines
            desc = embed.description or ""
            lines = [line.strip() for line in desc.split('\n') if line.strip()]

            # Filter out empty lines and the \u200b character
            lines = [line for line in lines if line and line != '\u200b']

            # Set default values
            first_default = "**Player One**|**Player Two**;00:00.0;https://example.com/proof1.png"
            second_default = "**Player One**|**Player Two**;00:00.0;https://example.com/proof2.png"
            third_default = "**Player One**|**Player Two**;00:00.0;https://example.com/proof3.png"

            # Try to populate from existing lines
            if len(lines) >= 1:
                first_default = lines[0].replace('🥇 ', '')
            if len(lines) >= 2:
                second_default = lines[1].replace('🥈 ', '')
            if len(lines) >= 3:
                third_default = lines[2].replace('🥉 ', '')

            self.title_input = discord.ui.TextInput(
                label="Section Title",
                required=True,
                default=embed.title or "Boss/Raid"
            )

            self.first_place = discord.ui.TextInput(
                label="1st Place (Names;Time;Link)",
                required=True,
                default=first_default,
                style=discord.TextStyle.paragraph
            )
            self.second_place = discord.ui.TextInput(
                label="2nd Place (Names;Time;Link)",
                required=True,
                default=second_default,
                style=discord.TextStyle.paragraph
            )
            self.third_place = discord.ui.TextInput(
                label="3rd Place (Names;Time;Link)",
                required=True,
                default=third_default,
                style=discord.TextStyle.paragraph
            )

            self.add_item(self.title_input)
            self.add_item(self.first_place)
            self.add_item(self.second_place)
            self.add_item(self.third_place)

    async def on_submit(self, interaction: discord.Interaction):
        # Create the updated embed first
        description = f"\u200b\n🥇 {await format_entry(self.first_place.value)}\n\n\n🥈 {await format_entry(self.second_place.value)}\n\n\n🥉 {await format_entry(self.third_place.value)}"
        updated_embed = discord.Embed(title=self.title_input.value, description=description, color=0xFF0000)

        # Send initial response and ask for CDN link
        await interaction.response.send_message(
            "✅ Post content updated! Would you like to add/update the thumbnail?\n"
            "• **Send a CDN link** in the next 2 minutes to update the thumbnail\n"
            "• **Or wait** to keep the current thumbnail (if any)",
            ephemeral=True
        )

        def check(m: discord.Message):
            return m.author.id == interaction.user.id and m.channel == interaction.channel and m.content

        try:
            # Wait for user to send a CDN link (or timeout)
            msg: discord.Message = await bot.wait_for('message', check=check, timeout=120)

            # User sent a CDN link - update with new thumbnail and CLEAR ATTACHMENTS
            cdn_link = msg.content.strip()
            updated_embed.set_thumbnail(url=cdn_link)

            # Clear all attachments by passing empty list
            await self.message.edit(embed=updated_embed, attachments=[])
            await msg.delete()
            await interaction.followup.send("✅ Thumbnail updated successfully!", ephemeral=True)

        except TimeoutError:
            # User didn't send anything - update WITHOUT changing thumbnail but still clear attachments
            await self.message.edit(embed=updated_embed, attachments=[])
            await interaction.followup.send("⏰ Post updated (thumbnail unchanged - no CDN link received)!",
                                            ephemeral=True)


# ===============================
# COMMANDS
# ===============================

class PostCommands(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="start", description="Start collecting posts for mass posting")
    async def start(self, interaction: discord.Interaction):
        if not is_user_allowed(interaction):
            await interaction.response.send_message("❌ You are not authorized to use this bot.", ephemeral=True)
            return

        user_id = interaction.user.id
        user_collections[user_id] = []

        await interaction.response.send_message(
            "🎬 Started collection mode! Use `/add` to add posts to your collection.\n"
            "When you're done, use `/finish` to post them all at once!",
            ephemeral=True
        )

    @app_commands.command(name="add", description="Add a post to your collection")
    async def add(self, interaction: discord.Interaction):
        if not is_user_allowed(interaction):
            await interaction.response.send_message("❌ You are not authorized to use this bot.", ephemeral=True)
            return

        user_id = interaction.user.id
        if user_id not in user_collections:
            await interaction.response.send_message(
                "❌ You need to start a collection first with `/start`!",
                ephemeral=True
            )
            return

        await interaction.response.send_modal(AddPostModal())

    @app_commands.command(name="finish", description="Post all collected messages at once")
    async def finish(self, interaction: discord.Interaction):
        if not is_user_allowed(interaction):
            await interaction.response.send_message("❌ You are not authorized to use this bot.", ephemeral=True)
            return

        user_id = interaction.user.id
        if user_id not in user_collections or not user_collections[user_id]:
            await interaction.response.send_message(
                "❌ No posts in your collection! Use `/add` to add some posts first.",
                ephemeral=True
            )
            return

        posts = user_collections[user_id]
        await interaction.response.send_message(
            f"🚀 Posting {len(posts)} message(s) simultaneously...",
            ephemeral=True
        )

        # Send posts in the order they were added (FIFO)
        for post_data in posts:
            description = (
                f"\u200b\n"
                f"🥇 {await format_entry(post_data['first_place'])}\n\n\n"
                f"🥈 {await format_entry(post_data['second_place'])}\n\n\n"
                f"🥉 {await format_entry(post_data['third_place'])}"
            )

            embed = discord.Embed(title=post_data['title'], description=description, color=0xFF0000)

            # Use CDN link for thumbnail instead of file attachment
            if post_data['thumbnail_url']:
                embed.set_thumbnail(url=post_data['thumbnail_url'])
                await interaction.channel.send(embed=embed)
            else:
                await interaction.channel.send(embed=embed)

        # Clear the user's collection
        user_collections[user_id] = []

        await interaction.followup.send(
            f"✅ Successfully posted {len(posts)} message(s)! Collection cleared.",
            ephemeral=True
        )

    @app_commands.command(name="status", description="Check your current collection status")
    async def status(self, interaction: discord.Interaction):
        if not is_user_allowed(interaction):
            await interaction.response.send_message("❌ You are not authorized to use this bot.", ephemeral=True)
            return

        user_id = interaction.user.id
        if user_id in user_collections and user_collections[user_id]:
            posts = user_collections[user_id]
            post_list = "\n".join([f"{i + 1}. {post['title']}" for i, post in enumerate(posts)])
            await interaction.response.send_message(
                f"📊 You have {len(posts)} post(s) in your collection:\n{post_list}",
                ephemeral=True
            )
        else:
            await interaction.response.send_message(
                "📭 Your collection is empty. Use `/start` to begin and `/add` to add posts!",
                ephemeral=True
            )

    @app_commands.command(name="editpost", description="Edit a bot post by message ID")
    @app_commands.describe(message_id="The ID of the bot post to edit")
    async def editpost(self, interaction: discord.Interaction, message_id: str):
        if not is_user_allowed(interaction):
            await interaction.response.send_message("❌ You are not authorized to use this bot.", ephemeral=True)
            return

        try:
            message = await interaction.channel.fetch_message(int(message_id))
            if message.author.id != self.bot.user.id or not message.embeds:
                await interaction.response.send_message("❌ You can only edit posts created by this bot.",
                                                        ephemeral=True)
                return

            await interaction.response.send_modal(EditPostModal(message))

        except ValueError:
            await interaction.response.send_message("❌ Invalid message ID format.", ephemeral=True)
        except discord.NotFound:
            await interaction.response.send_message("❌ Message not found in this channel.", ephemeral=True)
        except Exception as e:
            await interaction.response.send_message(f"❌ Error: {str(e)}", ephemeral=True)


@bot.event
async def on_ready():
    print(f"✅ Logged in as {bot.user}")
    print(f"🔒 Whitelisted users: {ALLOWED_USER_IDS}")

    await bot.add_cog(PostCommands(bot))

    try:
        synced = await bot.tree.sync()
        print(f"🔁 Synced {len(synced)} slash command(s)")
        for cmd in synced:
            print(f"   - /{cmd.name}")
    except Exception as e:
        print(f"❌ Sync failed: {e}")


bot.run(token)