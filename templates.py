import json
import logging
import os
import re
from datetime import datetime, timezone
from pathlib import Path

import discord
from discord import app_commands

log = logging.getLogger("oeg_architect")
TEMPLATE_FILE = Path(__file__).parent / "user_templates.json"
BACKUP_FILE = Path(__file__).parent / "server_backups.json"
FREE_TEMPLATE_LIMIT = 3


def read_store(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def write_store(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    temp.replace(path)


def owner_ids():
    raw = os.getenv("OEG_OWNER_IDS", "")
    return {int(value.strip()) for value in raw.split(",") if value.strip().isdigit()}


def has_premium_access(user_id):
    # Developer bypass: set OEG_OWNER_IDS to comma-separated Discord user IDs.
    return int(user_id) in owner_ids()


def safe_channel_name(value):
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9-]", "-", value.lower())).strip("-")[:90] or "new-channel"


def take_snapshot(guild):
    roles = []
    for role in sorted(guild.roles, key=lambda item: item.position):
        if role.is_default() or role.managed:
            continue
        roles.append({
            "name": role.name,
            "colour": role.colour.value,
            "permissions": role.permissions.value,
            "hoist": role.hoist,
            "mentionable": role.mentionable,
        })

    def save_overwrites(overwrites):
        saved = {}
        for target, overwrite in overwrites.items():
            if isinstance(target, discord.Role):
                key = "@everyone" if target.is_default() else target.name
                saved[key] = {name: value for name, value in overwrite if value is not None}
        return saved

    categories = []
    for category in sorted(guild.categories, key=lambda item: item.position):
        category_data = {
            "name": category.name,
            "overwrites": save_overwrites(category.overwrites),
            "channels": [],
        }
        for channel in sorted(category.channels, key=lambda item: item.position):
            if isinstance(channel, discord.TextChannel):
                channel_data = {
                    "type": "text",
                    "name": channel.name,
                    "topic": channel.topic,
                    "nsfw": channel.nsfw,
                    "slowmode_delay": channel.slowmode_delay,
                    "overwrites": save_overwrites(channel.overwrites),
                }
            elif isinstance(channel, discord.VoiceChannel):
                channel_data = {
                    "type": "voice",
                    "name": channel.name,
                    "bitrate": channel.bitrate,
                    "user_limit": channel.user_limit,
                    "overwrites": save_overwrites(channel.overwrites),
                }
            else:
                continue
            category_data["channels"].append(channel_data)
        categories.append(category_data)

    uncategorized = []
    for channel in guild.channels:
        if isinstance(channel, discord.TextChannel) and channel.category is None:
            uncategorized.append({
                "type": "text", "name": channel.name, "topic": channel.topic,
                "nsfw": channel.nsfw, "slowmode_delay": channel.slowmode_delay,
                "overwrites": save_overwrites(channel.overwrites),
            })
        elif isinstance(channel, discord.VoiceChannel) and channel.category is None:
            uncategorized.append({
                "type": "voice", "name": channel.name, "bitrate": channel.bitrate,
                "user_limit": channel.user_limit, "overwrites": save_overwrites(channel.overwrites),
            })
    return {"roles": roles, "categories": categories, "uncategorized": uncategorized}


def make_overwrites(guild, saved, role_map):
    result = {}
    for role_name, permissions in saved.items():
        role = guild.default_role if role_name == "@everyone" else role_map.get(role_name)
        if role is not None:
            result[role] = discord.PermissionOverwrite(**permissions)
    return result


async def apply_snapshot(guild, snapshot):
    made_roles = made_categories = made_channels = 0
    failures = []
    role_map = {}
    for item in snapshot.get("roles", []):
        role = discord.utils.get(guild.roles, name=item["name"])
        if role is None:
            try:
                role = await guild.create_role(
                    name=item["name"][:100],
                    colour=discord.Colour(int(item.get("colour", 0))),
                    permissions=discord.Permissions(int(item.get("permissions", 0))),
                    hoist=bool(item.get("hoist", False)),
                    mentionable=bool(item.get("mentionable", False)),
                    reason="OEG template deployment",
                )
                made_roles += 1
            except (discord.Forbidden, discord.HTTPException, ValueError) as error:
                failures.append(f"Role {item['name']}: {error}")
                continue
        role_map[item["name"]] = role

    async def create_channel(channel_data, category=None):
        nonlocal made_channels
        name = safe_channel_name(channel_data["name"])
        overwrites = make_overwrites(guild, channel_data.get("overwrites", {}), role_map)
        try:
            if channel_data.get("type") == "voice":
                existing = discord.utils.get(category.voice_channels, name=name) if category else discord.utils.get(guild.voice_channels, name=name)
                if existing:
                    return
                await guild.create_voice_channel(
                    name, category=category, overwrites=overwrites,
                    bitrate=min(channel_data.get("bitrate", 64000), guild.bitrate_limit),
                    user_limit=channel_data.get("user_limit", 0),
                    reason="OEG template deployment",
                )
            else:
                existing = discord.utils.get(category.text_channels, name=name) if category else discord.utils.get(guild.text_channels, name=name)
                if existing:
                    return
                await guild.create_text_channel(
                    name, category=category, overwrites=overwrites,
                    topic=(channel_data.get("topic") or "")[:1024] or None,
                    nsfw=bool(channel_data.get("nsfw", False)),
                    slowmode_delay=min(channel_data.get("slowmode_delay", 0), 21600),
                    reason="OEG template deployment",
                )
            made_channels += 1
        except (discord.Forbidden, discord.HTTPException, ValueError) as error:
            failures.append(f"Channel {name}: {error}")

    for category_data in snapshot.get("categories", []):
        name = category_data["name"][:100]
        category = discord.utils.get(guild.categories, name=name)
        if category is None:
            try:
                category = await guild.create_category(
                    name,
                    overwrites=make_overwrites(guild, category_data.get("overwrites", {}), role_map),
                    reason="OEG template deployment",
                )
                made_categories += 1
            except (discord.Forbidden, discord.HTTPException) as error:
                failures.append(f"Category {name}: {error}")
                continue
        for channel_data in category_data.get("channels", []):
            await create_channel(channel_data, category)

    for channel_data in snapshot.get("uncategorized", []):
        await create_channel(channel_data)

    return made_roles, made_categories, made_channels, failures


async def purge_layout(guild):
    failures = []
    deleted_channels = deleted_categories = deleted_roles = 0
    me = guild.me
    top_role = me.top_role if me else None
    for channel in list(guild.channels):
        if isinstance(channel, discord.CategoryChannel):
            continue
        try:
            await channel.delete(reason="OEG template purge")
            deleted_channels += 1
        except (discord.Forbidden, discord.HTTPException) as error:
            failures.append(f"Channel {channel.name}: {error}")
    for category in list(guild.categories):
        try:
            await category.delete(reason="OEG template purge")
            deleted_categories += 1
        except (discord.Forbidden, discord.HTTPException) as error:
            failures.append(f"Category {category.name}: {error}")
    for role in list(guild.roles):
        if role.is_default() or role.managed or (top_role and role >= top_role):
            continue
        try:
            await role.delete(reason="OEG template purge")
            deleted_roles += 1
        except (discord.Forbidden, discord.HTTPException) as error:
            failures.append(f"Role {role.name}: {error}")
    return deleted_channels, deleted_categories, deleted_roles, failures


def store_template(user_id, name, snapshot):
    data = read_store(TEMPLATE_FILE)
    entries = data.setdefault(str(user_id), {})
    key = name.strip()[:50]
    if not key:
        raise ValueError("Template name cannot be empty.")
    if key not in entries and len(entries) >= FREE_TEMPLATE_LIMIT and not has_premium_access(user_id):
        raise ValueError(f"Free accounts can save {FREE_TEMPLATE_LIMIT} templates. The owner bypass is enabled through OEG_OWNER_IDS.")
    entries[key] = {"created_at": datetime.now(timezone.utc).isoformat(), "snapshot": snapshot}
    write_store(TEMPLATE_FILE, data)


def get_template(user_id, name):
    entry = read_store(TEMPLATE_FILE).get(str(user_id), {}).get(name)
    return entry.get("snapshot") if entry else None


async def deploy_template(interaction, name, purge=False):
    snapshot = get_template(interaction.user.id, name)
    if snapshot is None:
        await interaction.followup.send(f"I couldn't find your template **{name}**. Use /temp list to see your saved templates.", ephemeral=True)
        return
    guild = interaction.guild
    if purge:
        backups = read_store(BACKUP_FILE)
        backups[str(guild.id)] = {
            "saved_at": datetime.now(timezone.utc).isoformat(),
            "snapshot": take_snapshot(guild),
        }
        write_store(BACKUP_FILE, backups)
        removed = await purge_layout(guild)
    else:
        removed = None
    result = await apply_snapshot(guild, snapshot)
    roles, categories, channels, failures = result
    message = f"**Template {name} deployed.** Created {roles} roles, {categories} categories and {channels} channels."
    if removed:
        message += f"\nPurged {removed[0]} channels, {removed[1]} categories and {removed[2]} roles. A pre-purge backup was saved."
        failures = removed[3] + failures
    if failures:
        message += f"\n\n**{len(failures)} issue(s):**\n" + "\n".join(f"• {item}" for item in failures[:8])
        if len(failures) > 8:
            message += f"\n• And {len(failures) - 8} more."
    await interaction.followup.send(message[:1900], ephemeral=True)


class ConfirmAction(discord.ui.View):
    def __init__(self, requester_id, callback, label):
        super().__init__(timeout=60)
        self.requester_id = requester_id
        self.callback_action = callback
        self.label = label

    async def interaction_check(self, interaction):
        if interaction.user.id != self.requester_id:
            await interaction.response.send_message("Only the person who started this action can confirm it.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Confirm", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction, button):
        await interaction.response.edit_message(content=f"{self.label} started. Please wait...", view=None)
        await self.callback_action(interaction)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction, button):
        await interaction.response.edit_message(content="Cancelled. Nothing was changed.", view=None)


temp = app_commands.Group(name="temp", description="Save and deploy your personal server templates.")


@temp.command(name="copy", description="Save this server's structure to your personal templates.")
@app_commands.checks.has_permissions(manage_guild=True)
async def temp_copy(interaction: discord.Interaction, name: str):
    if not interaction.guild:
        await interaction.response.send_message("Use this command inside a server.", ephemeral=True)
        return
    name = name.strip()[:50]
    if not name:
        await interaction.response.send_message("Template name cannot be empty.", ephemeral=True)
        return
    try:
        store_template(interaction.user.id, name, take_snapshot(interaction.guild))
    except ValueError as error:
        await interaction.response.send_message(str(error), ephemeral=True)
        return
    await interaction.response.send_message(f"Saved this server as **{name}** to your personal templates. Role permissions and channel layout are included; members and messages are not copied.", ephemeral=True)


@temp.command(name="paste", description="Add a saved template to this server without deleting existing items.")
@app_commands.checks.has_permissions(manage_guild=True)
async def temp_paste(interaction: discord.Interaction, name: str):
    if not interaction.guild:
        await interaction.response.send_message("Use this command inside a server.", ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True, thinking=True)
    await deploy_template(interaction, name, purge=False)


@temp.command(name="purge", description="Back up, clear the manageable server layout, and deploy a saved template.")
@app_commands.checks.has_permissions(manage_guild=True)
async def temp_purge(interaction: discord.Interaction, name: str):
    if not interaction.guild:
        await interaction.response.send_message("Use this command inside a server.", ephemeral=True)
        return
    if get_template(interaction.user.id, name) is None:
        await interaction.response.send_message(f"Template **{name}** was not found. Use /temp list.", ephemeral=True)
        return
    warning = (
        f"**Replace this server with template {name}?**\n"
        "The bot will save a backup, then delete channels, categories and custom roles it can manage. "
        "Messages in deleted channels will be lost. @everyone, managed roles and roles at or above the bot's highest role are preserved."
    )
    async def run(interaction_after_confirm):
        await interaction_after_confirm.followup.send("Starting template replacement...", ephemeral=True)
        await deploy_template(interaction_after_confirm, name, purge=True)
    await interaction.response.send_message(warning, view=ConfirmAction(interaction.user.id, run, "Template replacement"), ephemeral=True)


@temp.command(name="list", description="List your saved templates.")
async def temp_list(interaction: discord.Interaction):
    entries = read_store(TEMPLATE_FILE).get(str(interaction.user.id), {})
    if not entries:
        await interaction.response.send_message("You have no saved templates yet. Use /temp copy name in a server.", ephemeral=True)
        return
    lines = [f"• **{name}** — saved {entry.get('created_at', 'date unavailable')[:10]}" for name, entry in entries.items()]
    await interaction.response.send_message("**Your templates**\n" + "\n".join(lines), ephemeral=True)


@temp.command(name="info", description="Preview the contents of one of your templates.")
async def temp_info(interaction: discord.Interaction, name: str):
    snapshot = get_template(interaction.user.id, name)
    if snapshot is None:
        await interaction.response.send_message("Template not found. Use /temp list.", ephemeral=True)
        return
    roles = len(snapshot.get("roles", []))
    categories = snapshot.get("categories", [])
    channels = sum(len(item.get("channels", [])) for item in categories) + len(snapshot.get("uncategorized", []))
    await interaction.response.send_message(f"**{name}**\nRoles: {roles}\nCategories: {len(categories)}\nChannels: {channels}\nIncludes role-based channel permissions. Does not include members or message history.", ephemeral=True)


@temp.command(name="delete", description="Delete one of your saved templates.")
async def temp_delete(interaction: discord.Interaction, name: str):
    data = read_store(TEMPLATE_FILE)
    entries = data.get(str(interaction.user.id), {})
    if name not in entries:
        await interaction.response.send_message("Template not found.", ephemeral=True)
        return
    del entries[name]
    write_store(TEMPLATE_FILE, data)
    await interaction.response.send_message(f"Deleted template **{name}**.", ephemeral=True)


@temp.command(name="rename", description="Rename one of your saved templates.")
async def temp_rename(interaction: discord.Interaction, old_name: str, new_name: str):
    data = read_store(TEMPLATE_FILE)
    entries = data.get(str(interaction.user.id), {})
    if old_name not in entries:
        await interaction.response.send_message("Template not found.", ephemeral=True)
        return
    new_name = new_name.strip()[:50]
    if not new_name:
        await interaction.response.send_message("New template name cannot be empty.", ephemeral=True)
        return
    if new_name in entries:
        await interaction.response.send_message("A template with that name already exists.", ephemeral=True)
        return
    entries[new_name] = entries.pop(old_name)
    write_store(TEMPLATE_FILE, data)
    await interaction.response.send_message(f"Renamed **{old_name}** to **{new_name}**.", ephemeral=True)


@temp.command(name="restore-backup", description="Restore the most recent automatic pre-purge backup into this server.")
@app_commands.checks.has_permissions(manage_guild=True)
async def temp_restore_backup(interaction: discord.Interaction):
    if not interaction.guild:
        await interaction.response.send_message("Use this command inside a server.", ephemeral=True)
        return
    backup = read_store(BACKUP_FILE).get(str(interaction.guild.id))
    if not backup or not backup.get("snapshot"):
        await interaction.response.send_message("No automatic backup was found for this server.", ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True, thinking=True)
    roles, categories, channels, failures = await apply_snapshot(interaction.guild, backup["snapshot"])
    message = f"**Backup restored additively.** Created {roles} roles, {categories} categories and {channels} channels. Existing items were left in place."
    if failures:
        message += "\n\n**Issues:**\n" + "\n".join(f"• {item}" for item in failures[:8])
    await interaction.followup.send(message[:1900], ephemeral=True)


swap = app_commands.Group(name="swap", description="Quickly transform this server using OEG layouts.")


async def quickset_build(guild, replace=False):
    failures = []
    removed = None
    if replace:
        backups = read_store(BACKUP_FILE)
        backups[str(guild.id)] = {"saved_at": datetime.now(timezone.utc).isoformat(), "snapshot": take_snapshot(guild)}
        write_store(BACKUP_FILE, backups)
        removed = await purge_layout(guild)

    role_specs = [
        ("Owner", discord.Permissions(administrator=True), 0x5865F2),
        ("Administrator", discord.Permissions(manage_guild=True, manage_channels=True, manage_roles=True), 0xE74C3C),
        ("Moderator", discord.Permissions(manage_messages=True, moderate_members=True), 0xE67E22),
        ("Member", discord.Permissions.none(), 0x2ECC71),
    ]
    role_map = {}
    for name, perms, colour in role_specs:
        role = discord.utils.get(guild.roles, name=name)
        if role is None:
            try:
                role = await guild.create_role(name=name, permissions=perms, colour=discord.Colour(colour), reason="OEG quickset")
            except (discord.Forbidden, discord.HTTPException) as error:
                failures.append(f"Role {name}: {error}")
                continue
        role_map[name] = role

    layout = [
        ("INFORMATION", [("rules", "text"), ("announcements", "text")]),
        ("COMMUNITY", [("general", "text"), ("media", "text")]),
        ("VOICE", [("general-voice", "voice")]),
    ]
    created_categories = created_channels = 0
    for category_name, channel_specs in layout:
        category = discord.utils.get(guild.categories, name=category_name)
        if category is None:
            try:
                category = await guild.create_category(category_name, reason="OEG quickset")
                created_categories += 1
            except (discord.Forbidden, discord.HTTPException) as error:
                failures.append(f"Category {category_name}: {error}")
                continue
        for channel_name, kind in channel_specs:
            existing = discord.utils.get(category.channels, name=channel_name)
            if existing:
                continue
            try:
                if kind == "voice":
                    channel = await guild.create_voice_channel(channel_name, category=category, reason="OEG quickset")
                else:
                    channel = await guild.create_text_channel(channel_name, category=category, reason="OEG quickset")
                created_channels += 1
                if channel_name == "rules" and isinstance(channel, discord.TextChannel):
                    await channel.send(
                        "**SERVER RULES**\n"
                        "1. Respect everyone. Harassment and bullying are not allowed.\n"
                        "2. No spam, flooding or disruptive behavior.\n"
                        "3. Keep content appropriate and follow Discord's Terms of Service.\n"
                        "4. Use channels for their intended topics.\n"
                        "5. No scams, phishing or malicious links.\n"
                        "6. Follow moderator instructions and use the appropriate appeal process."
                    )
            except (discord.Forbidden, discord.HTTPException) as error:
                failures.append(f"Channel {channel_name}: {error}")

    result = f"Created {len([1 for role in role_specs if role[0] in role_map])} roles, {created_categories} categories and {created_channels} channels."
    if removed:
        result += f"\nRemoved {removed[0]} channels, {removed[1]} categories and {removed[2]} roles. A pre-swap backup was saved."
        failures = removed[3] + failures
    if failures:
        result += f"\n\n**{len(failures)} issue(s):**\n" + "\n".join(f"• {item}" for item in failures[:8])
    return result[:1900]


@swap.command(name="quickset", description="Create a basic server with rules, community channels and voice.")
@app_commands.describe(replace="If true, back up and replace the existing server layout.")
@app_commands.checks.has_permissions(manage_guild=True)
async def swap_quickset(interaction: discord.Interaction, replace: bool = False):
    if not interaction.guild:
        await interaction.response.send_message("Use this command inside a server.", ephemeral=True)
        return
    async def run(interaction_after_confirm):
        await interaction_after_confirm.followup.send(await quickset_build(interaction.guild, replace=replace), ephemeral=True)
    if replace:
        warning = "**Replace this server with Quickset?** A backup will be saved first. Manageable channels, categories and custom roles will be deleted; messages in deleted channels will be lost. Roles the bot cannot manage and Discord-managed roles will remain."
        await interaction.response.send_message(warning, view=ConfirmAction(interaction.user.id, run, "Quickset replacement"), ephemeral=True)
    else:
        await interaction.response.defer(ephemeral=True, thinking=True)
        await interaction.followup.send(await quickset_build(interaction.guild), ephemeral=True)


@swap.command(name="template", description="Deploy one of your saved templates without deleting existing items.")
@app_commands.checks.has_permissions(manage_guild=True)
async def swap_template(interaction: discord.Interaction, name: str):
    if not interaction.guild:
        await interaction.response.send_message("Use this command inside a server.", ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True, thinking=True)
    await deploy_template(interaction, name, purge=False)


@swap.command(name="config", description="Replace this server with a selected server type and theme.")
@app_commands.describe(server_type="Choose the new server type", theme="Optional theme")
@app_commands.choices(server_type=[
    app_commands.Choice(name="Business", value="business"),
    app_commands.Choice(name="Community", value="community"),
    app_commands.Choice(name="Faction", value="faction"),
    app_commands.Choice(name="Gaming", value="gaming"),
    app_commands.Choice(name="Government", value="government"),
    app_commands.Choice(name="News", value="news"),
    app_commands.Choice(name="Roleplay (RP)", value="rp"),
    app_commands.Choice(name="Starter Community", value="starter"),
    app_commands.Choice(name="Support", value="support"),
], theme=[
    app_commands.Choice(name="Gaming", value="gaming"),
    app_commands.Choice(name="Politics", value="politics"),
    app_commands.Choice(name="Modern", value="modern"),
    app_commands.Choice(name="Professional", value="professional"),
    app_commands.Choice(name="Community", value="community"),
])
@app_commands.checks.has_permissions(manage_guild=True)
async def swap_config(interaction: discord.Interaction, server_type: str, theme: str = None):
    if not interaction.guild:
        await interaction.response.send_message("Use this command inside a server.", ephemeral=True)
        return
    from bot import load_blueprint, blueprint_summary, build_server
    try:
        selected_key, blueprint, fallback = load_blueprint(server_type, theme or "")
    except (ValueError, FileNotFoundError, json.JSONDecodeError) as error:
        await interaction.response.send_message(str(error), ephemeral=True)
        return
    summary = blueprint_summary(selected_key, blueprint)
    if len(summary) > 1200:
        summary = summary[:1180] + "\n…"
    warning = (
        f"**Swap this server to {blueprint.get('display_name', selected_key)}?**\n"
        f"{summary}\n\n"
        "The bot will save a backup, then delete manageable channels, categories and custom roles before building the selected layout. "
        "Messages in deleted channels will be lost. The @everyone role, managed roles and roles the bot cannot manage are preserved."
    )
    if fallback:
        warning += "\n\nThe selected theme is unavailable; the default type layout will be used."
    async def run(interaction_after_confirm):
        backups = read_store(BACKUP_FILE)
        backups[str(interaction.guild.id)] = {
            "saved_at": datetime.now(timezone.utc).isoformat(),
            "snapshot": take_snapshot(interaction.guild),
        }
        write_store(BACKUP_FILE, backups)
        await interaction_after_confirm.followup.send("Backup saved. Replacing the server layout…", ephemeral=True)
        removed = await purge_layout(interaction.guild)
        roles, categories, channels, failures = await build_server(interaction.guild, blueprint)
        message = f"**Swap complete.** Created {roles} roles, {categories} categories and {channels} channels. A pre-swap backup was saved."
        all_failures = removed[3] + failures
        if all_failures:
            message += "\n\n**Issues:**\n" + "\n".join(f"• {item}" for item in all_failures[:8])
        await interaction_after_confirm.followup.send(message[:1900], ephemeral=True)
    await interaction.response.send_message(warning[:1900], view=ConfirmAction(interaction.user.id, run, "Server swap"), ephemeral=True)


def register_template_commands(bot):
    # Template and swap actions are now exposed through the private /menu interface.
    # Keep the legacy groups defined for compatibility with helper logic, but do not register them.
    return
