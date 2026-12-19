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
    from templates import take_snapshot
    backup_file = Path(__file__).parent / "advanced_backups.json"
    try:
        store = json.loads(backup_file.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        store = {}
    await interaction.response.defer(ephemeral=True, thinking=True)
    records = store.setdefault(str(interaction.guild.id), [])
    records.append({"saved_at": discord.utils.utcnow().isoformat(), "snapshot": take_snapshot(interaction.guild)})
    store[str(interaction.guild.id)] = records[-5:]
    temp = backup_file.with_suffix(".tmp")
    temp.write_text(json.dumps(store, indent=2), encoding="utf-8")
    temp.replace(backup_file)
    await interaction.followup.send(f"Saved structural backup #{len(records)}. The latest five backups are retained. Messages and member data are not included.", ephemeral=True)


@protection.command(name="restore", description="Restore the latest structural backup additively.")
@app_commands.checks.has_permissions(manage_guild=True)
async def restore(interaction: discord.Interaction):
    from templates import apply_snapshot
    backup_file = Path(__file__).parent / "advanced_backups.json"
    try:
        store = json.loads(backup_file.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        store = {}
    entry = store.get(str(interaction.guild.id))
    entry = entry[-1] if isinstance(entry, list) and entry else None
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
async def permission(interaction: discord.Interaction, channel: discord.TextChannel, role: discord.Role, permission: str, mode: app_commands.Choice[str]):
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


@community.command(name="poll", description="Create a simple yes/no poll with a suggested voting window.")
async def poll(interaction: discord.Interaction, question: str, duration_minutes: app_commands.Range[int, 1, 10080] = 60):
    embed = discord.Embed(title="Community poll", description=question[:1800], colour=discord.Colour.blurple())
    embed.set_footer(text=f"Suggested voting window: {duration_minutes} minutes • Manual close")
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
    embed.set_footer(text=f"Entry window: {duration_minutes} minutes • Draw manually")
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




# Channel templates (Phase 2)
@architecture.command(name="save-channel", description="Save a text channel's topic and settings as a reusable template.")
@app_commands.checks.has_permissions(manage_channels=True)
async def save_channel(interaction: discord.Interaction, channel: discord.TextChannel, name: str):
    name = name.strip()[:40]
    if not name:
        await interaction.response.send_message("Enter a template name.", ephemeral=True)
        return
    data = load_data()
    cfg = guild_data(data, interaction.guild.id).setdefault("channel_templates", {})
    cfg[name] = {"topic": channel.topic, "slowmode": channel.slowmode_delay, "nsfw": channel.nsfw}
    save_data(data)
    await interaction.response.send_message(f"Saved #{channel.name} as channel template **{name}**.", ephemeral=True)


@architecture.command(name="apply-channel", description="Create a text channel from one of your saved channel templates.")
@app_commands.checks.has_permissions(manage_channels=True)
async def apply_channel(interaction: discord.Interaction, name: str, channel_name: str, category: discord.CategoryChannel = None):
    cfg = load_data().get(str(interaction.guild.id), {}).get("channel_templates", {})
    template = cfg.get(name)
    if not template:
        await interaction.response.send_message("Channel template not found. Save one with /architect save-channel.", ephemeral=True)
        return
    channel = await interaction.guild.create_text_channel(
        channel_name[:90],
        category=category,
        topic=template.get("topic"),
        slowmode_delay=template.get("slowmode", 0),
        nsfw=template.get("nsfw", False),
        reason=f"Channel template {name} applied by {interaction.user}",
    )
    await interaction.response.send_message(f"Created {channel.mention} from **{name}**.", ephemeral=True)


# Basic automoderation (Phase 3)
automod = app_commands.Group(name="automod", description="Configure simple blocked-word moderation.")


@automod.command(name="add-word", description="Add a word or phrase that should be removed from messages.")
@app_commands.checks.has_permissions(manage_guild=True)
async def automod_add_word(interaction: discord.Interaction, word_or_phrase: str):
    value = word_or_phrase.casefold().strip()[:80]
    if len(value) < 2:
        await interaction.response.send_message("Enter at least two characters.", ephemeral=True)
        return
    data = load_data()
    words = guild_data(data, interaction.guild.id).setdefault("blocked_phrases", [])
    if value not in words:
        words.append(value)
    save_data(data)
    await interaction.response.send_message(f"Added **{value}** to the blocked phrase list.", ephemeral=True)


@automod.command(name="remove-word", description="Remove a blocked word or phrase.")
@app_commands.checks.has_permissions(manage_guild=True)
async def automod_remove_word(interaction: discord.Interaction, word_or_phrase: str):
    data = load_data()
    cfg = guild_data(data, interaction.guild.id)
    value = word_or_phrase.casefold().strip()
    words = cfg.setdefault("blocked_phrases", [])
    if value not in words:
        await interaction.response.send_message("That phrase is not in the list.", ephemeral=True)
        return
    words.remove(value)
    save_data(data)
    await interaction.response.send_message(f"Removed **{value}**.", ephemeral=True)


@automod.command(name="status", description="Show the blocked phrase list.")
@app_commands.checks.has_permissions(manage_guild=True)
async def automod_status(interaction: discord.Interaction):
    words = load_data().get(str(interaction.guild.id), {}).get("blocked_phrases", [])
    await interaction.response.send_message("Blocked phrases: " + (", ".join(words[:30]) if words else "none"), ephemeral=True)


@community.command(name="level", description="Show your current community level and XP.")
async def level(interaction: discord.Interaction, member: discord.Member = None):
    target = member or interaction.user
    xp = load_data().get(str(interaction.guild.id), {}).get("xp", {}).get(str(target.id), 0)
    current_level = int((xp / 100) ** 0.5)
    next_level_xp = ((current_level + 1) ** 2) * 100
    await interaction.response.send_message(f"**{target.display_name}** — Level {current_level} • {xp} XP • {next_level_xp - xp} XP to next level.", ephemeral=True)


@community.command(name="leaderboard", description="Show the top ten members by XP.")
async def leaderboard(interaction: discord.Interaction):
    records = load_data().get(str(interaction.guild.id), {}).get("xp", {})
    top = sorted(records.items(), key=lambda item: item[1], reverse=True)[:10]
    if not top:
        await interaction.response.send_message("No XP has been earned yet.", ephemeral=True)
        return
    lines = []
    for index, (user_id, xp) in enumerate(top, 1):
        member = interaction.guild.get_member(int(user_id))
        label = member.display_name if member else f"Former member ({user_id})"
        lines.append(f"{index}. **{label}** — Level {int((xp / 100) ** 0.5)} ({xp} XP)")
    await interaction.response.send_message("**Community leaderboard**\n" + "\n".join(lines), ephemeral=True)


async def on_message(message: discord.Message):
    if not message.guild or message.author.bot:
        return
    data = load_data()
    cfg = guild_data(data, message.guild.id)
    content = message.content.casefold()
    blocked = cfg.get("blocked_phrases", [])
    matched = next((phrase for phrase in blocked if phrase and phrase in content), None)
    if matched:
        try:
            await message.delete()
            await message.channel.send(f"{message.author.mention}, that message was removed by automod.", delete_after=6)
        except (discord.Forbidden, discord.HTTPException):
            log.warning("Automod could not remove a blocked message in guild %s", message.guild.id)
        return
    # Award at most one XP point every 60 seconds per member.
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).timestamp()
    cooldowns = cfg.setdefault("xp_cooldowns", {})
    last = cooldowns.get(str(message.author.id), 0)
    if now - last < 60 or len(message.content.strip()) < 5:
        return
    xp = cfg.setdefault("xp", {})
    xp[str(message.author.id)] = xp.get(str(message.author.id), 0) + random.randint(10, 20)
    cooldowns[str(message.author.id)] = now
    save_data(data)


# Persistent verify button
def register_advanced_commands(bot):
    for group in (protection, architecture, community, automod):
        bot.tree.add_command(group)
    bot.add_view(VerifyView())
    bot.add_listener(on_message, 'on_message')
