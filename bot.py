import json
import logging
import os
import re
from pathlib import Path

import discord
from discord import app_commands
from discord.ext import commands

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("oeg_architect")

BLUEPRINT_DIR = Path(__file__).parent / "blueprints"
BLUEPRINT_DIR.mkdir(exist_ok=True)

intents = discord.Intents.default()
bot = commands.Bot(command_prefix="!", intents=intents)


def load_blueprint(name: str):
    # Blueprint names are filenames, not arbitrary paths.
    safe_name = re.sub(r"[^a-z0-9_-]", "", name.lower().replace(" ", "-"))
    if not safe_name:
        raise ValueError("Enter a valid blueprint name.")
    path = BLUEPRINT_DIR / f"{safe_name}.json"
    if not path.is_file():
        raise FileNotFoundError(f"I couldn't find a blueprint named **{safe_name}**.")
    with path.open("r", encoding="utf-8") as file:
        data = json.load(file)
    return safe_name, data


def blueprint_summary(name: str, data: dict) -> str:
    roles = data.get("roles", [])
    categories = data.get("categories", [])
    channel_count = sum(len(category.get("channels", [])) for category in categories)
    lines = [
        f"**Blueprint:** {data.get('display_name', name)}",
        f"**Description:** {data.get('description', 'No description provided.')}",
        f"**Roles:** {len(roles)}",
        f"**Categories:** {len(categories)}",
        f"**Channels:** {channel_count}",
        "",
        "**Roles**",
    ]
    lines.extend(f"• {role['name']}" for role in roles[:12])
    lines.extend(["", "**Server layout**"])
    for category in categories:
        lines.append(f"**{category['name']}**")
        for channel in category.get("channels", []):
            prefix = "🔊" if channel.get("type") == "voice" else "#"
            lines.append(f"  {prefix} {channel['name']}")
    return "\n".join(lines)


async def build_server(guild: discord.Guild, data: dict):
    # Safe, additive build: creates missing items and never deletes or edits
    # existing channels, roles, or permissions.
    created_roles = 0
    created_categories = 0
    created_channels = 0

    existing_role_names = {role.name for role in guild.roles}
    role_map = {}
    for role_data in data.get("roles", []):
        role_name = role_data["name"]
        role = discord.utils.get(guild.roles, name=role_name)
        if role is None:
            colour = discord.Colour(int(role_data.get("colour", "5865F2"), 16))
            role = await guild.create_role(
                name=role_name,
                colour=colour,
                hoist=bool(role_data.get("hoist", False)),
                mentionable=bool(role_data.get("mentionable", False)),
                reason="OEG Server Architect blueprint",
            )
            created_roles += 1
        role_map[role_name] = role

    for category_data in data.get("categories", []):
        category_name = category_data["name"]
        category = discord.utils.get(guild.categories, name=category_name)
        if category is None:
            overwrites = None
            visible_to = category_data.get("visible_to_roles", [])
            if visible_to:
                overwrites = {
                    guild.default_role: discord.PermissionOverwrite(view_channel=False)
                }
                for role_name in visible_to:
                    role = role_map.get(role_name)
                    if role is not None:
                        overwrites[role] = discord.PermissionOverwrite(
                            view_channel=True,
                            send_messages=True,
                            read_message_history=True,
                        )
            category = await guild.create_category(
                category_name,
                overwrites=overwrites,
                reason="OEG Server Architect blueprint",
            )
            created_categories += 1

        for channel_data in category_data.get("channels", []):
            channel_name = channel_data["name"]
            channel_type = channel_data.get("type", "text")
            existing = (
                discord.utils.get(category.text_channels, name=channel_name)
                if channel_type == "text"
                else discord.utils.get(category.voice_channels, name=channel_name)
            )
            if existing is not None:
                continue
            if channel_type == "voice":
                await guild.create_voice_channel(
                    channel_name, category=category,
                    reason="OEG Server Architect blueprint",
                )
            else:
                await guild.create_text_channel(
                    channel_name, category=category,
                    topic=channel_data.get("topic"),
                    reason="OEG Server Architect blueprint",
                )
            created_channels += 1

    return created_roles, created_categories, created_channels


@bot.event
async def on_ready():
    try:
        synced = await bot.tree.sync()
        log.info("Logged in as %s; synced %s slash commands", bot.user, len(synced))
    except Exception:
        log.exception("Slash command sync failed")
    log.info("OEG Server Architect is online.")


@bot.tree.command(name="config", description="Preview or build a saved server blueprint.")
@app_commands.describe(
    action="Choose what to do",
    name="The blueprint name, such as starter",
)
@app_commands.choices(action=[
    app_commands.Choice(name="List blueprints", value="list"),
    app_commands.Choice(name="Preview blueprint", value="preview"),
    app_commands.Choice(name="Build server", value="print"),
    app_commands.Choice(name="Blueprint info", value="info"),
])
async def config(
    interaction: discord.Interaction,
    action: app_commands.Choice[str],
    name: str = "",
):
    if action.value == "list":
        names = sorted(path.stem for path in BLUEPRINT_DIR.glob("*.json"))
        if not names:
            await interaction.response.send_message("No blueprints have been added yet.", ephemeral=True)
        else:
            await interaction.response.send_message(
                "**Available blueprints**\n" + "\n".join(f"• {item}" for item in names),
                ephemeral=True,
            )
        return

    if not name.strip():
        await interaction.response.send_message("Please provide a blueprint name.", ephemeral=True)
        return

    try:
        safe_name, data = load_blueprint(name)
    except (ValueError, FileNotFoundError, json.JSONDecodeError) as error:
        await interaction.response.send_message(str(error), ephemeral=True)
        return

    if action.value in ("preview", "info"):
        await interaction.response.send_message(
            blueprint_summary(safe_name, data)[:1900],
            ephemeral=True,
        )
        return

    if not interaction.guild:
        await interaction.response.send_message("This command must be used inside a server.", ephemeral=True)
        return

    if not interaction.user.guild_permissions.manage_guild:
        await interaction.response.send_message(
            "You need the **Manage Server** permission to build a blueprint.",
            ephemeral=True,
        )
        return

    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        roles, categories, channels = await build_server(interaction.guild, data)
        await interaction.followup.send(
            f"**{data.get('display_name', safe_name)} deployed!**\n"
            f"Created {roles} roles, {categories} categories, and {channels} channels.\n"
            "Existing items were left untouched.",
            ephemeral=True,
        )
    except discord.Forbidden:
        await interaction.followup.send(
            "Discord denied a creation request. Check that my bot role is above the roles "
            "it needs to create and that it has Manage Roles and Manage Channels.",
            ephemeral=True,
        )
    except discord.HTTPException as error:
        log.exception("Discord API error while building blueprint")
        await interaction.followup.send(f"Discord returned an error: {error}", ephemeral=True)


token = os.getenv("DISCORD_TOKEN")
if not token:
    raise RuntimeError("Set the DISCORD_TOKEN environment variable before starting the bot.")
bot.run(token)
