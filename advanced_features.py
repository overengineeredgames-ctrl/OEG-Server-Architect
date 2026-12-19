import json
import logging
import random
from datetime import timedelta
from pathlib import Path

import discord
from discord import app_commands

log = logging.getLogger("oeg_architect")
DATA_FILE = Path(__file__).parent / "advanced_settings.json"


def load_data():
    try:
        return json.loads(DATA_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_data(data):
    temp = DATA_FILE.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    temp.replace(DATA_FILE)


def guild_data(data, guild_id):
    return data.setdefault(str(guild_id), {})


def can_manage(interaction):
    return interaction.guild and interaction.user.guild_permissions.manage_guild


# ---------------- Phase 1: protection ----------------
protection = app_commands.Group(name="protect", description="Audit, back up, restore, and lock down your server.")


@protection.command(name="audit", description="Check server structure and the bot's permissions.")
async def audit(interaction: discord.Interaction):
    guild = interaction.guild
    if not guild:
        await interaction.response.send_message("Use this command in a server.", ephemeral=True)
        return
    me = guild.me
    missing = [name for name in ("manage_channels", "manage_roles", "view_channel", "send_messages") if not getattr(me.guild_permissions, name, False)]
    lines = [
        f"**Server audit — {guild.name}**",
        f"Members: {guild.member_count or 'unknown'} | Roles: {len(guild.roles)} | Categories: {len(guild.categories)}",
        f"Text channels: {len(guild.text_channels)} | Voice channels: {len(guild.voice_channels)}",
    ]
    if missing:
        lines.append("**Bot permissions missing:** " + ", ".join(missing))
    else:
        lines.append("Bot has the core channel/role permissions.")
    if not guild.text_channels:
        lines.append("**Issue:** No text channels exist.")
    if not any(c.name in ("rules", "server-rules") for c in guild.text_channels):
        lines.append("**Suggestion:** Add a rules channel.")
    if not any(c.name in ("general", "chat") for c in guild.text_channels):
        lines.append("**Suggestion:** Add a general chat channel.")
    duplicates = []
    names = [c.name for c in guild.channels]
    for name in sorted(set(names)):
        if names.count(name) > 1:
            duplicates.append(name)
    if duplicates:
        lines.append("Duplicate channel names: " + ", ".join(duplicates[:10]))
    await interaction.response.send_message("\n".join(lines)[:1900], ephemeral=True)


@protection.command(name="repair", description="Safely create missing basic rules/general channels.")
@app_commands.checks.has_permissions(manage_guild=True)
async def repair(interaction: discord.Interaction):
    guild = interaction.guild
    if not guild:
        await interaction.response.send_message("Use this command in a server.", ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True, thinking=True)
    created = []
    for name, topic in (
        ("rules", "Read the server rules before participating."),
        ("general", "General community conversation."),
    ):
        if not discord.utils.get(guild.text_channels, name=name):
            try:
                channel = await guild.create_text_channel(name, topic=topic, reason="OEG safe repair")
                created.append(channel.mention)
            except (discord.Forbidden, discord.HTTPException) as error:
                created.append(f"Could not create #{name}: {error}")
    await interaction.followup.send("**Repair complete.** " + (", ".join(created) if created else "No basic channels were missing."), ephemeral=True)


@protection.command(name="backup", description="Save a structural backup of this server.")
@app_commands.checks.has_permissions(manage_guild=True)
async def backup(interaction: discord.Interaction):
    from templates import take_snapshot, read_store, write_store, BACKUP_FILE
    await interaction.response.defer(ephemeral=True, thinking=True)
    store = read_store(BACKUP_FILE)
    history = store.setdefault(str(interaction.guild.id), {})
    # Keep a small rolling history in a separate per-guild list.
    records = history if isinstance(history, list) else ([history] if history else [])
    records.append({"saved_at": discord.utils.utcnow().isoformat(), "snapshot": take_snapshot(interaction.guild)})
    records = records[-5:]
    store[str(interaction.guild.id)] = records
    write_store(BACKUP_FILE, store)
    await interaction.followup.send(f"Saved structural backup #{len(records)}. The latest five backups are retained. Messages and member data are not included.", ephemeral=True)


@protection.command(name="restore", description="Restore the latest structural backup additively.")
@app_commands.checks.has_permissions(manage_guild=True)
async def restore(interaction: discord.Interaction):
    from templates import apply_snapshot, read_store, BACKUP_FILE
    store = read_store(BACKUP_FILE)
    entry = store.get(str(interaction.guild.id))
    if isinstance(entry, list):
        entry = entry[-1] if entry else None
    if not entry or not entry.get("snapshot"):
        await interaction.response.send_message("No structural backup found.", ephemeral=True)
        return
    await interaction.response.defer(ephemeral=True, thinking=True)
    roles, categories, channels, failures = await apply_snapshot(interaction.guild, entry["snapshot"])
    msg = f"Restored additively: {roles} roles, {categories} categories, {channels} channels. Existing items were not deleted."
    if failures:
        msg += "\nIssues: " + "; ".join(failures[:5])
    await interaction.followup.send(msg[:1900], ephemeral=True)


@protection.command(name="lockdown", description="Temporarily prevent @everyone from sending messages.")
@app_commands.describe(action="Enable or disable server lockdown")
@app_commands.choices(action=[
    app_commands.Choice(name="Enable", value="enable"),
    app_commands.Choice(name="Disable", value="disable"),
])
@app_commands.checks.has_permissions(manage_guild=True)
async def lockdown(interaction: discord.Interaction, action: app_commands.Choice[str]):
    guild = interaction.guild
    data = load_data()
    cfg = guild_data(data, guild.id)
    if action.value == "enable":
        if cfg.get("lockdown"):
            await interaction.response.send_message("Lockdown is already enabled.", ephemeral=True)
            return
        saved = {}
        await interaction.response.defer(ephemeral=True, thinking=True)
        for channel in guild.text_channels:
            overwrite = channel.overwrites_for(guild.default_role)
            saved[str(channel.id)] = overwrite.send_messages
            overwrite.send_messages = False
            try:
                await channel.set_permissions(guild.default_role, overwrite=overwrite, reason=f"Lockdown by {interaction.user}")
            except (discord.Forbidden, discord.HTTPException):
                pass
        cfg["lockdown"] = saved
        save_data(data)
        await interaction.followup.send("Lockdown enabled. @everyone can no longer send messages in text channels. Use /protect lockdown action:Disable to restore saved settings.", ephemeral=True)
    else:
        saved = cfg.get("lockdown")
        if not saved:
            await interaction.response.send_message("No saved lockdown state was found.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        restored = 0
        for channel_id, prior in saved.items():
            channel = guild.get_channel(int(channel_id))
            if not isinstance(channel, discord.TextChannel):
                continue
            overwrite = channel.overwrites_for(guild.default_role)
            overwrite.send_messages = prior
            try:
                await channel.set_permissions(guild.default_role, overwrite=overwrite, reason=f"Lockdown lifted by {interaction.user}")
                restored += 1
            except (discord.Forbidden, discord.HTTPException):
                pass
        cfg.pop("lockdown", None)
        save_data(data)
        await interaction.followup.send(f"Lockdown lifted. Restored saved @everyone message permissions on {restored} channels.", ephemeral=True)


# ---------------- Phase 2: advanced architecture ----------------
architecture = app_commands.Group(name="architect", description="Advanced channel and permission configuration.")


@architecture.command(name="permission", description="Allow or deny one permission for a role in a channel.")
@app_commands.describe(permission="Discord permission name, e.g. send_messages or view_channel", mode="Allow, deny, or reset")
@app_commands.choices(mode=[
    app_commands.Choice(name="Allow", value="allow"),
    app_commands.Choice(name="Deny", value="deny"),
    app_commands.Choice(name="Reset override", value="reset"),
])
@app_commands.checks.has_permissions(manage_channels=True, manage_roles=True)
async def permission(interaction: discord.Interaction, channel: discord.abc.GuildChannel, role: discord.Role, permission: str, mode: app_commands.Choice[str]):
    permission = permission.strip().lower()
    valid = set(discord.Permissions.VALID_FLAGS)
    if permission not in valid:
        await interaction.response.send_message("Unknown permission. Try names such as view_channel, send_messages, connect, or manage_messages.", ephemeral=True)
        return
    if role.is_default() is False and (role.managed or role >= interaction.guild.me.top_role):
        await interaction.response.send_message("I cannot edit that role because of role hierarchy.", ephemeral=True)
        return
    overwrite = channel.overwrites_for(role)
    setattr(overwrite, permission, True if mode.value == "allow" else False if mode.value == "deny" else None)
    await channel.set_permissions(role, overwrite=overwrite, reason=f"Permission editor by {interaction.user}")
    await interaction.response.send_message(f"Set **{permission}** to **{mode.value}** for {role.mention} in {channel.mention}.", ephemeral=True)


@architecture.command(name="role-position", description="Move a manageable role above or below another role.")
@app_commands.checks.has_permissions(manage_roles=True)
async def role_position(interaction: discord.Interaction, role: discord.Role, position: int):
    if role.is_default() or role.managed or role >= interaction.guild.me.top_role:
        await interaction.response.send_message("I cannot move that role due to role hierarchy.", ephemeral=True)
        return
    if position < 1 or position >= interaction.guild.me.top_role.position:
        await interaction.response.send_message("Choose a position below the bot's highest role.", ephemeral=True)
        return
    await role.edit(position=position, reason=f"Role position adjusted by {interaction.user}")
    await interaction.response.send_message(f"Moved **{role.name}** to position {role.position}.", ephemeral=True)


# ---------------- Phase 3: community tools ----------------
community = app_commands.Group(name="community", description="Suggestions, polls, giveaways, verification, and leveling.")


@community.command(name="suggest", description="Submit a suggestion to the configured suggestions channel.")
async def suggest(interaction: discord.Interaction, suggestion: str):
    cfg = load_data().get(str(interaction.guild.id), {}).get("suggestions_channel")
    channel = interaction.guild.get_channel(cfg or 0)
    if not isinstance(channel, discord.TextChannel):
        await interaction.response.send_message("An admin must configure a suggestions channel first.", ephemeral=True)
        return
    embed = discord.Embed(title="New suggestion", description=suggestion[:1800], colour=discord.Colour.blurple())
    embed.set_footer(text=f"Submitted by {interaction.user} • ID {interaction.user.id}")
    msg = await channel.send(embed=embed)
    await msg.add_reaction("👍")
    await msg.add_reaction("👎")
    await interaction.response.send_message("Your suggestion was submitted.", ephemeral=True)


@community.command(name="suggestions-channel", description="Choose where suggestions are posted.")
@app_commands.checks.has_permissions(manage_guild=True)
async def suggestions_channel(interaction: discord.Interaction, channel: discord.TextChannel):
    data = load_data()
    guild_data(data, interaction.guild.id)["suggestions_channel"] = channel.id
    save_data(data)
    await interaction.response.send_message(f"Suggestions will be posted in {channel.mention}.", ephemeral=True)


@community.command(name="poll", description="Create a simple yes/no poll.")
async def poll(interaction: discord.Interaction, question: str, duration_minutes: app_commands.Range[int, 1, 10080] = 60):
    embed = discord.Embed(title="Community poll", description=question[:1800], colour=discord.Colour.blurple())
    embed.set_footer(text=f"Closes in {duration_minutes} minutes")
    msg = await interaction.channel.send(embed=embed)
    await msg.add_reaction("👍")
    await msg.add_reaction("👎")
    await interaction.response.send_message(f"Poll created: {msg.jump_url}", ephemeral=True)


class VerifyView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Verify", style=discord.ButtonStyle.success, custom_id="oeg:verify")
    async def verify(self, interaction: discord.Interaction, button: discord.ui.Button):
        cfg = load_data().get(str(interaction.guild.id), {}).get("verification", {})
        role = interaction.guild.get_role(cfg.get("role", 0))
        if not role or role >= interaction.guild.me.top_role:
            await interaction.response.send_message("Verification is not configured correctly. Contact staff.", ephemeral=True)
            return
        await interaction.user.add_roles(role, reason="OEG member verification")
        await interaction.response.send_message("You're verified. Welcome!", ephemeral=True)


@community.command(name="verification-setup", description="Configure a verified role and post a verification button.")
@app_commands.checks.has_permissions(manage_guild=True)
async def verification_setup(interaction: discord.Interaction, channel: discord.TextChannel, role: discord.Role):
    if role.is_default() or role.managed or role >= interaction.guild.me.top_role:
        await interaction.response.send_message("Move the bot above the verified role first.", ephemeral=True)
        return
    data = load_data()
    guild_data(data, interaction.guild.id)["verification"] = {"role": role.id}
    save_data(data)
    await channel.send("Press **Verify** after reading the server rules.", view=VerifyView())
    await interaction.response.send_message(f"Verification panel posted in {channel.mention}.", ephemeral=True)


@community.command(name="giveaway", description="Start a simple reaction-entry giveaway.")
async def giveaway(interaction: discord.Interaction, prize: str, duration_minutes: app_commands.Range[int, 1, 10080] = 60):
    if not interaction.user.guild_permissions.manage_guild:
        await interaction.response.send_message("You need Manage Server to start a giveaway.", ephemeral=True)
        return
    embed = discord.Embed(title="🎉 Giveaway", description=f"Prize: **{prize[:200]}**\nReact with 🎉 to enter!", colour=discord.Colour.gold())
    embed.set_footer(text=f"Ends in {duration_minutes} minutes")
    message = await interaction.channel.send(embed=embed)
    await message.add_reaction("🎉")
    await interaction.response.send_message(f"Giveaway started: {message.jump_url}. When it ends, use /community giveaway-draw.", ephemeral=True)


@community.command(name="giveaway-draw", description="Pick a winner from a giveaway message.")
@app_commands.checks.has_permissions(manage_guild=True)
async def giveaway_draw(interaction: discord.Interaction, message_id: str):
    try:
        message = await interaction.channel.fetch_message(int(message_id))
    except (ValueError, discord.NotFound, discord.Forbidden):
        await interaction.response.send_message("I couldn't find that message here.", ephemeral=True)
        return
    reaction = discord.utils.get(message.reactions, emoji="🎉")
    if reaction is None:
        await interaction.response.send_message("That message has no 🎉 entry reaction.", ephemeral=True)
        return
    users = [user async for user in reaction.users() if not user.bot]
    if not users:
        await interaction.response.send_message("No entries yet.", ephemeral=True)
        return
    winner = random.choice(users)
    await interaction.response.send_message(f"🎉 Giveaway winner: {winner.mention}!", ephemeral=False)


# Persistent verify button
def register_advanced_commands(bot):
    for group in (protection, architecture, community):
        bot.tree.add_command(group)
    bot.add_view(VerifyView())
