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
intents.members = True  # Required for welcome messages, verification and member features.
intents.message_content = True  # Required for blocked-phrase moderation and XP leveling.
bot = commands.Bot(command_prefix="!", intents=intents)

from features import register_feature_commands
register_feature_commands(bot)
from templates import register_template_commands
register_template_commands(bot)
from advanced_features import register_advanced_commands
register_advanced_commands(bot)
from menu import register_menu_command
register_menu_command(bot)

TYPE_CHOICES = [
    app_commands.Choice(name="Business", value="business"),
    app_commands.Choice(name="Community", value="community"),
    app_commands.Choice(name="Faction", value="faction"),
    app_commands.Choice(name="Gaming", value="gaming"),
    app_commands.Choice(name="Government", value="government"),
    app_commands.Choice(name="News", value="news"),
    app_commands.Choice(name="Roleplay (RP)", value="rp"),
    app_commands.Choice(name="Starter Community", value="starter"),
    app_commands.Choice(name="Support", value="support"),
]
THEME_CHOICES = [
    app_commands.Choice(name="Gaming", value="gaming"),
    app_commands.Choice(name="Politics", value="politics"),
    app_commands.Choice(name="Modern", value="modern"),
    app_commands.Choice(name="Professional", value="professional"),
    app_commands.Choice(name="Community", value="community"),
]


def safe_key(value: str) -> str:
    return re.sub(r"[^a-z0-9_-]", "", value.lower().strip().replace(" ", "-"))


def load_blueprint(server_type: str, theme: str = ""):
    type_key = safe_key(server_type)
    theme_key = safe_key(theme) if theme else ""
    if not type_key:
        raise ValueError("Choose a server type from the dropdown.")

    if theme_key:
        themed_path = BLUEPRINT_DIR / f"{type_key}-{theme_key}.json"
        if themed_path.is_file():
            selected_path = themed_path
            selected_key = f"{type_key}-{theme_key}"
            used_fallback = False
        else:
            selected_path = BLUEPRINT_DIR / f"{type_key}.json"
            selected_key = type_key
            used_fallback = True
    else:
        selected_path = BLUEPRINT_DIR / f"{type_key}.json"
        selected_key = type_key
        used_fallback = False

    if not selected_path.is_file():
        raise FileNotFoundError(
            f"No blueprint exists for **{type_key}**"
            + (f" with the **{theme_key}** theme" if theme_key else "")
            + ". Use `/config action:List server types` to see available options."
        )

    with selected_path.open("r", encoding="utf-8") as file:
        data = json.load(file)
    return selected_key, data, used_fallback


def blueprint_summary(name: str, data: dict) -> str:
    roles = data.get("roles", [])
    categories = data.get("categories", [])
    channel_count = sum(len(category.get("channels", [])) for category in categories)
    lines = [
        f"**Blueprint:** {data.get('display_name', name)}",
        f"**Description:** {data.get('description', 'No description provided.')}",
        f"**Roles:** {len(roles)}  |  **Categories:** {len(categories)}  |  **Channels:** {channel_count}",
        "",
        "**Roles**",
    ]
    for role in roles[:15]:
        colour = role.get("colour", "5865F2").replace("#", "")
        permissions = [name.replace("_", " ") for name, enabled in role.get("permissions", {}).items() if enabled]
        permission_note = f" | Permissions: {', '.join(permissions[:5])}" if permissions else ""
        lines.append(f"• {role['name']} — #{colour.upper()}{permission_note}")
    lines.extend(["", "**Server layout**"])
    for category in categories:
        visible_to = category.get("visible_to_roles", [])
        access_note = f" _(private: {', '.join(visible_to)})_" if visible_to else ""
        lines.append(f"**{category['name']}**{access_note}")
        for channel in category.get("channels", []):
            prefix = "🔊" if channel.get("type") == "voice" else "#"
            topic = channel.get("topic") or channel.get("description")
            suffix = f" — {topic}" if topic else ""
            lines.append(f"  {prefix} {channel['name']}{suffix}")
    return "\n".join(lines)


async def send_private_chunks(interaction: discord.Interaction, content: str):
    # Discord message content is limited to 2,000 characters.
    chunks = []
    remaining = content
    while len(remaining) > 1900:
        split_at = remaining.rfind("\n", 0, 1900)
        if split_at < 500:
            split_at = 1900
        chunks.append(remaining[:split_at])
        remaining = remaining[split_at:].lstrip()
    if remaining:
        chunks.append(remaining)
    for index, chunk in enumerate(chunks):
        if index == 0 and not interaction.response.is_done():
            await interaction.response.send_message(chunk, ephemeral=True)
        else:
            await interaction.followup.send(chunk, ephemeral=True)


async def build_server(guild: discord.Guild, data: dict):
    # Additive build: existing roles, categories, and channels are never edited or deleted.
    created_roles = 0
    created_categories = 0
    created_channels = 0
    failures = []
    role_map = {}

    for role_data in data.get("roles", []):
        role_name = role_data["name"]
        role = discord.utils.get(guild.roles, name=role_name)
        if role is None:
            try:
                colour_value = str(role_data.get("colour", "5865F2")).replace("#", "")
                colour = discord.Colour(int(colour_value, 16))
                role_permissions = discord.Permissions.none()
                for permission_name, enabled in role_data.get("permissions", {}).items():
                    if hasattr(role_permissions, permission_name):
                        setattr(role_permissions, permission_name, bool(enabled))
                role = await guild.create_role(
                    name=role_name,
                    colour=colour,
                    permissions=role_permissions,
                    hoist=bool(role_data.get("hoist", False)),
                    mentionable=bool(role_data.get("mentionable", False)),
                    reason="OEG Server Architect blueprint",
                )
                created_roles += 1
            except (discord.Forbidden, discord.HTTPException, ValueError) as error:
                failures.append(f"Role **{role_name}**: {error}")
                continue
        role_map[role_name] = role

    for category_data in data.get("categories", []):
        category_name = category_data["name"]
        category = discord.utils.get(guild.categories, name=category_name)
        if category is None:
            overwrites = {}
            visible_to = category_data.get("visible_to_roles", [])
            if visible_to:
                overwrites[guild.default_role] = discord.PermissionOverwrite(view_channel=False)
                for role_name in visible_to:
                    role = role_map.get(role_name)
                    if role is not None:
                        overwrites[role] = discord.PermissionOverwrite(
                            view_channel=True,
                            send_messages=True,
                            read_message_history=True,
                        )
            try:
                category = await guild.create_category(
                    category_name,
                    overwrites=overwrites,
                    reason="OEG Server Architect blueprint",
                )
                created_categories += 1
            except (discord.Forbidden, discord.HTTPException) as error:
                failures.append(f"Category **{category_name}**: {error}")
                continue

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
            try:
                if channel_type == "voice":
                    await guild.create_voice_channel(
                        channel_name, category=category,
                        reason="OEG Server Architect blueprint",
                    )
                else:
                    topic = channel_data.get("topic") or channel_data.get("description")
                    await guild.create_text_channel(
                        channel_name, category=category,
                        topic=topic[:1024] if topic else None,
                        reason="OEG Server Architect blueprint",
                    )
                created_channels += 1
            except (discord.Forbidden, discord.HTTPException) as error:
                failures.append(f"Channel **{channel_name}**: {error}")

    return created_roles, created_categories, created_channels, failures


@bot.event
async def on_ready():
    try:
        synced = await bot.tree.sync()
        log.info("Logged in as %s; synced %s slash commands", bot.user, len(synced))
    except Exception:
        log.exception("Slash command sync failed")
    log.info("OEG Server Architect is online.")


class ResetConfirmView(discord.ui.View):
    def __init__(self, guild: discord.Guild, requester_id: int):
        super().__init__(timeout=60)
        self.guild = guild
        self.requester_id = requester_id

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.requester_id:
            await interaction.response.send_message(
                "Only the person who started this reset can confirm it.", ephemeral=True
            )
            return False
        return True

    @discord.ui.button(label="Yes, reset server", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.edit_message(
            content="Reset started. Removing channels, categories, and eligible custom roles...",
            view=None,
        )
        deleted_channels = 0
        deleted_categories = 0
        deleted_roles = 0
        failures = []

        for channel in list(self.guild.channels):
            if isinstance(channel, discord.CategoryChannel):
                continue
            try:
                await channel.delete(reason="OEG Server Architect server reset")
                deleted_channels += 1
            except (discord.Forbidden, discord.HTTPException) as error:
                failures.append(f"Channel **{channel.name}**: {error}")

        for category in list(self.guild.categories):
            try:
                await category.delete(reason="OEG Server Architect server reset")
                deleted_categories += 1
            except (discord.Forbidden, discord.HTTPException) as error:
                failures.append(f"Category **{category.name}**: {error}")

        bot_member = self.guild.get_member(bot.user.id) if bot.user else None
        bot_top_role = bot_member.top_role if bot_member else None
        for role in list(self.guild.roles):
            if role.is_default() or role.managed:
                continue
            if bot_top_role and role >= bot_top_role:
                continue
            try:
                await role.delete(reason="OEG Server Architect server reset")
                deleted_roles += 1
            except (discord.Forbidden, discord.HTTPException) as error:
                failures.append(f"Role **{role.name}**: {error}")

        general_created = False
        try:
            await self.guild.create_text_channel(
                "general",
                topic="The server's general text channel.",
                reason="OEG Server Architect reset default channel",
            )
            general_created = True
        except (discord.Forbidden, discord.HTTPException) as error:
            failures.append(f"Could not create #general: {error}")

        result = (
            "**Server reset finished.**\n"
            f"Deleted **{deleted_channels}** channels, **{deleted_categories}** categories, "
            f"and **{deleted_roles}** custom roles.\n"
            + ("Created the text channel **#general**." if general_created else "**#general could not be created.**")
            + "\nThe @everyone role, managed integration roles, and roles above the bot's highest role were preserved."
        )
        if failures:
            result += f"\n\n**{len(failures)} item(s) could not be processed:**\n"
            result += "\n".join(f"• {item}" for item in failures[:8])
            if len(failures) > 8:
                result += f"\n• And {len(failures) - 8} more."
        await interaction.followup.send(result[:1900], ephemeral=True)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.edit_message(
            content="Server reset cancelled. Nothing was deleted.", view=None
        )


@bot.tree.command(name="reset", description="Delete the server layout and create one #general text channel.")
async def reset(interaction: discord.Interaction):
    if not interaction.guild:
        await interaction.response.send_message(
            "Use this command inside a Discord server.", ephemeral=True
        )
        return
    if not interaction.user.guild_permissions.manage_guild:
        await interaction.response.send_message(
            "You need the **Manage Server** permission to reset this server.", ephemeral=True
        )
        return
    warning = (
        "**Are you sure you want to reset this server?**\n"
        "This permanently deletes all text and voice channels, categories, and custom roles "
        "the bot can manage. Messages in deleted channels will also be lost.\n\n"
        "The @everyone role, managed integration roles, and roles at or above the bot's highest "
        "role will be kept. The bot will then create exactly one text channel: **#general**.\n"
        "**This cannot be undone.**"
    )
    await interaction.response.send_message(
        warning,
        view=ResetConfirmView(interaction.guild, interaction.user.id),
        ephemeral=True,
    )


@bot.tree.command(name="config", description="Preview or build a server layout.")
@app_commands.describe(
    action="Choose what to do",
    type="Choose a server type",
    theme="Optional theme to customize the layout",
)
@app_commands.choices(action=[
    app_commands.Choice(name="List server types and themes", value="list"),
    app_commands.Choice(name="Preview layout", value="preview"),
    app_commands.Choice(name="Build server", value="print"),
])
@app_commands.choices(type=TYPE_CHOICES, theme=THEME_CHOICES)
async def config(
    interaction: discord.Interaction,
    action: app_commands.Choice[str],
    type: app_commands.Choice[str] | None = None,
    theme: app_commands.Choice[str] | None = None,
):
    if action.value == "list":
        files = sorted(path.stem for path in BLUEPRINT_DIR.glob("*.json"))
        types = sorted({item.split("-")[0] for item in files})
        message = "**Available server types**\n" + "\n".join(f"• {item}" for item in types)
        themed = [item for item in files if "-" in item]
        if themed:
            message += "\n\n**Available themed layouts**\n" + "\n".join(f"• {item}" for item in themed)
        await send_private_chunks(interaction, message)
        return

    if type is None:
        await interaction.response.send_message(
            "Choose a **Type** from the dropdown. **Theme** is optional.", ephemeral=True
        )
        return

    theme_value = theme.value if theme else ""
    try:
        selected_key, data, used_fallback = load_blueprint(type.value, theme_value)
    except (ValueError, FileNotFoundError, json.JSONDecodeError) as error:
        await interaction.response.send_message(str(error), ephemeral=True)
        return

    if action.value == "preview":
        message = blueprint_summary(selected_key, data)
        if used_fallback:
            message = (
                f"No **{safe_key(theme_value)}** theme exists for **{type.value}** yet; "
                "showing the default layout instead.\n\n" + message
            )
        await send_private_chunks(interaction, message)
        return

    if not interaction.guild:
        await interaction.response.send_message(
            "Use this command inside a Discord server.", ephemeral=True
        )
        return
    if not interaction.user.guild_permissions.manage_guild:
        await interaction.response.send_message(
            "You need the **Manage Server** permission to build a layout.", ephemeral=True
        )
        return

    await interaction.response.defer(ephemeral=True, thinking=True)
    try:
        roles, categories, channels, failures = await build_server(interaction.guild, data)
        status = "Completed" if not failures else "Completed with issues"
        fallback_note = (
            f"\nThe **{safe_key(theme_value)}** theme was unavailable, so I used the default layout."
            if used_fallback else ""
        )
        report = (
            f"**{data.get('display_name', selected_key)} — {status}**\n"
            f"Created **{roles}** roles, **{categories}** categories, and **{channels}** channels.\n"
            "Existing items were left untouched."
            + fallback_note
        )
        if failures:
            report += f"\n\n**{len(failures)} item(s) failed:**\n"
            report += "\n".join(f"• {item}" for item in failures[:8])
            if len(failures) > 8:
                report += f"\n• And {len(failures) - 8} more. See the host logs for full details."
        await interaction.followup.send(report[:1900], ephemeral=True)
    except Exception:
        log.exception("Unexpected error while building blueprint")
        await interaction.followup.send(
            "The build stopped because of an unexpected error. Check the host logs for details.",
            ephemeral=True,
        )


token = os.getenv("DISCORD_TOKEN")
if not token:
    raise RuntimeError("Set the DISCORD_TOKEN environment variable before starting the bot.")
bot.run(token)
