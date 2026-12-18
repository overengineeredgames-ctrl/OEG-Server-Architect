import json
import logging
import re
from pathlib import Path

import discord
from discord import app_commands

log = logging.getLogger("oeg_architect")
DATA_FILE = Path(__file__).parent / "server_settings.json"


def load_data():
    try:
        return json.loads(DATA_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_data(data):
    temp = DATA_FILE.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    temp.replace(DATA_FILE)


def settings_for(data, guild_id):
    return data.setdefault(str(guild_id), {})


def safe_name(value):
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9-]", "-", value.lower())).strip("-")[:90] or "new-channel"


async def mod_log(guild, message):
    settings = load_data().get(str(guild.id), {})
    channel = guild.get_channel(settings.get("mod_log_channel", 0))
    if channel:
        try:
            await channel.send(message)
        except discord.HTTPException:
            log.exception("Moderation log failed")


def hierarchy_ok(interaction, member):
    if member == interaction.guild.owner or member == interaction.user:
        return False
    me = interaction.guild.me
    return bool(me and member.top_role < me.top_role and (interaction.user == interaction.guild.owner or member.top_role < interaction.user.top_role))


# /manage
manage = app_commands.Group(name="manage", description="Manage server channels and roles.")


@manage.command(name="channel-name", description="Rename a text channel.")
@app_commands.checks.has_permissions(manage_channels=True)
async def channel_name(interaction: discord.Interaction, channel: discord.TextChannel, name: str):
    name = safe_name(name)
    await channel.edit(name=name, reason=f"Requested by {interaction.user}")
    await interaction.response.send_message(f"Renamed channel to #{name}.", ephemeral=True)


@manage.command(name="channel-topic", description="Edit a text channel topic.")
@app_commands.checks.has_permissions(manage_channels=True)
async def channel_topic(interaction: discord.Interaction, channel: discord.TextChannel, topic: str):
    await channel.edit(topic=topic[:1024], reason=f"Requested by {interaction.user}")
    await interaction.response.send_message(f"Updated {channel.mention}.", ephemeral=True)


@manage.command(name="create-channel", description="Create a text channel.")
@app_commands.checks.has_permissions(manage_channels=True)
async def create_channel(interaction: discord.Interaction, name: str, category: discord.CategoryChannel = None):
    channel = await interaction.guild.create_text_channel(safe_name(name), category=category, reason=f"Requested by {interaction.user}")
    await interaction.response.send_message(f"Created {channel.mention}.", ephemeral=True)


@manage.command(name="delete-channel", description="Delete a text channel.")
@app_commands.checks.has_permissions(manage_channels=True)
async def delete_channel(interaction: discord.Interaction, channel: discord.TextChannel):
    await interaction.response.send_message(f"Delete {channel.mention}? Its messages will be lost.", view=DeleteChannelView(channel, interaction.user.id), ephemeral=True)


class DeleteChannelView(discord.ui.View):
    def __init__(self, channel, owner):
        super().__init__(timeout=45)
        self.channel, self.owner = channel, owner

    async def interaction_check(self, interaction):
        if interaction.user.id != self.owner:
            await interaction.response.send_message("Only the requester can confirm.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Confirm delete", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction, button):
        name = self.channel.name
        await self.channel.delete(reason=f"Confirmed by {interaction.user}")
        await interaction.response.edit_message(content=f"Deleted #{name}.", view=None)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction, button):
        await interaction.response.edit_message(content="Cancelled.", view=None)


@manage.command(name="create-role", description="Create a role with a hex color.")
@app_commands.checks.has_permissions(manage_roles=True)
async def create_role(interaction: discord.Interaction, name: str, colour: str = "5865F2"):
    try:
        value = int(colour.replace("#", ""), 16)
        if value < 0 or value > 0xFFFFFF:
            raise ValueError()
    except ValueError:
        await interaction.response.send_message("Enter a hex color such as 5865F2.", ephemeral=True)
        return
    role = await interaction.guild.create_role(name=name[:100], colour=discord.Colour(value), reason=f"Requested by {interaction.user}")
    await interaction.response.send_message(f"Created role {role.name}.", ephemeral=True)


@manage.command(name="rename-role", description="Rename an existing role.")
@app_commands.checks.has_permissions(manage_roles=True)
async def rename_role(interaction: discord.Interaction, role: discord.Role, name: str):
    if role.is_default() or role.managed or role >= interaction.guild.me.top_role:
        await interaction.response.send_message("I cannot edit that role because of role hierarchy.", ephemeral=True)
        return
    await role.edit(name=name[:100], reason=f"Requested by {interaction.user}")
    await interaction.response.send_message(f"Renamed role to {role.name}.", ephemeral=True)


# /moderation
moderation = app_commands.Group(name="moderation", description="Warnings, timeouts, kicks, bans, and logs.")


@moderation.command(name="warn", description="Warn a member and save the warning.")
@app_commands.checks.has_permissions(moderate_members=True)
async def warn(interaction: discord.Interaction, member: discord.Member, reason: str):
    if not hierarchy_ok(interaction, member):
        await interaction.response.send_message("You cannot moderate that member due to role hierarchy.", ephemeral=True)
        return
    data = load_data()
    records = settings_for(data, interaction.guild.id).setdefault("warnings", {}).setdefault(str(member.id), [])
    records.append({"reason": reason[:500], "by": interaction.user.id, "at": discord.utils.utcnow().isoformat()})
    save_data(data)
    await interaction.response.send_message(f"Warned {member.mention}. Total saved warnings: {len(records)}.", ephemeral=True)
    await mod_log(interaction.guild, f"Warning: {member.mention} | By {interaction.user.mention} | {reason}")


@moderation.command(name="warnings", description="View a member's saved warnings.")
@app_commands.checks.has_permissions(moderate_members=True)
async def warnings(interaction: discord.Interaction, member: discord.Member):
    entries = load_data().get(str(interaction.guild.id), {}).get("warnings", {}).get(str(member.id), [])
    if not entries:
        await interaction.response.send_message(f"{member} has no saved warnings.", ephemeral=True)
        return
    lines = [f"Warnings for {member} ({len(entries)} total):"]
    lines += [f"{i}. {item['reason']}" for i, item in enumerate(entries[-10:], 1)]
    await interaction.response.send_message("\n".join(lines)[:1900], ephemeral=True)


@moderation.command(name="timeout", description="Timeout a member for 1 to 40320 minutes.")
@app_commands.checks.has_permissions(moderate_members=True)
async def timeout_member(interaction: discord.Interaction, member: discord.Member, minutes: app_commands.Range[int, 1, 40320], reason: str = "No reason provided"):
    if not hierarchy_ok(interaction, member):
        await interaction.response.send_message("You cannot moderate that member due to role hierarchy.", ephemeral=True)
        return
    from datetime import timedelta
    await member.timeout(discord.utils.utcnow() + timedelta(minutes=minutes), reason=reason)
    await interaction.response.send_message(f"Timed out {member.mention} for {minutes} minutes.", ephemeral=True)
    await mod_log(interaction.guild, f"Timeout: {member} | {minutes} minutes | By {interaction.user} | {reason}")


@moderation.command(name="kick", description="Kick a member.")
@app_commands.checks.has_permissions(kick_members=True)
async def kick_member(interaction: discord.Interaction, member: discord.Member, reason: str = "No reason provided"):
    if not hierarchy_ok(interaction, member):
        await interaction.response.send_message("You cannot moderate that member due to role hierarchy.", ephemeral=True)
        return
    await member.kick(reason=f"{reason} | By {interaction.user}")
    await interaction.response.send_message(f"Kicked {member}.", ephemeral=True)
    await mod_log(interaction.guild, f"Kick: {member} | By {interaction.user} | {reason}")


@moderation.command(name="ban", description="Ban a member.")
@app_commands.checks.has_permissions(ban_members=True)
async def ban_member(interaction: discord.Interaction, member: discord.Member, reason: str = "No reason provided"):
    if not hierarchy_ok(interaction, member):
        await interaction.response.send_message("You cannot moderate that member due to role hierarchy.", ephemeral=True)
        return
    await member.ban(reason=f"{reason} | By {interaction.user}", delete_message_seconds=0)
    await interaction.response.send_message(f"Banned {member}.", ephemeral=True)
    await mod_log(interaction.guild, f"Ban: {member} | By {interaction.user} | {reason}")


@moderation.command(name="log-channel", description="Set the moderation log channel.")
@app_commands.checks.has_permissions(manage_guild=True)
async def log_channel(interaction: discord.Interaction, channel: discord.TextChannel):
    data = load_data()
    settings_for(data, interaction.guild.id)["mod_log_channel"] = channel.id
    save_data(data)
    await interaction.response.send_message(f"Moderation logs go to {channel.mention}.", ephemeral=True)


# /welcome
welcome = app_commands.Group(name="welcome", description="Welcome messages, goodbye messages, and auto-roles.")


@welcome.command(name="setup", description="Set a welcome channel and message.")
@app_commands.checks.has_permissions(manage_guild=True)
async def welcome_setup(interaction: discord.Interaction, channel: discord.TextChannel, message: str):
    data = load_data()
    cfg = settings_for(data, interaction.guild.id).setdefault("welcome", {})
    cfg.update({"channel": channel.id, "message": message[:1800]})
    save_data(data)
    await interaction.response.send_message("Welcome message saved. Placeholders: {user}, {server}, {member_count}.", ephemeral=True)


@welcome.command(name="goodbye", description="Set a goodbye channel and message.")
@app_commands.checks.has_permissions(manage_guild=True)
async def goodbye_setup(interaction: discord.Interaction, channel: discord.TextChannel, message: str):
    data = load_data()
    cfg = settings_for(data, interaction.guild.id).setdefault("welcome", {})
    cfg.update({"goodbye_channel": channel.id, "goodbye_message": message[:1800]})
    save_data(data)
    await interaction.response.send_message(f"Goodbye message saved for {channel.mention}.", ephemeral=True)


@welcome.command(name="autorole", description="Give new members a role automatically.")
@app_commands.checks.has_permissions(manage_roles=True)
async def autorole_setup(interaction: discord.Interaction, role: discord.Role):
    if role.is_default() or role.managed or role >= interaction.guild.me.top_role:
        await interaction.response.send_message("Move the bot's role above that role first.", ephemeral=True)
        return
    data = load_data()
    settings_for(data, interaction.guild.id).setdefault("welcome", {})["autorole"] = role.id
    save_data(data)
    await interaction.response.send_message(f"New members will receive {role.mention}.", ephemeral=True)


async def member_join(member):
    cfg = load_data().get(str(member.guild.id), {}).get("welcome", {})
    role = member.guild.get_role(cfg.get("autorole", 0))
    if role and member.guild.me and role < member.guild.me.top_role:
        try:
            await member.add_roles(role, reason="OEG Server Architect auto-role")
        except discord.HTTPException:
            log.exception("Auto-role failed")
    channel = member.guild.get_channel(cfg.get("channel", 0))
    if channel:
        msg = cfg.get("message", "Welcome {user} to {server}!")
        msg = msg.replace("{user}", member.mention).replace("{server}", member.guild.name).replace("{member_count}", str(member.guild.member_count or 0))
        await channel.send(msg)


async def member_remove(member):
    cfg = load_data().get(str(member.guild.id), {}).get("welcome", {})
    channel = member.guild.get_channel(cfg.get("goodbye_channel", 0))
    if channel:
        msg = cfg.get("goodbye_message", "Goodbye {user}!")
        msg = msg.replace("{user}", str(member)).replace("{server}", member.guild.name).replace("{member_count}", str(member.guild.member_count or 0))
        await channel.send(msg)


# /stats
stats = app_commands.Group(name="stats", description="View server statistics.")


@stats.command(name="server", description="Show member, role, and channel counts.")
async def server_stats(interaction: discord.Interaction):
    guild = interaction.guild
    if not guild:
        await interaction.response.send_message("Use this command inside a server.", ephemeral=True)
        return
    embed = discord.Embed(title=f"{guild.name} — Server Stats", colour=discord.Colour.blurple())
    embed.add_field(name="Members", value=str(guild.member_count or "Unavailable"))
    embed.add_field(name="Roles", value=str(len(guild.roles)))
    embed.add_field(name="Categories", value=str(len(guild.categories)))
    embed.add_field(name="Text channels", value=str(len(guild.text_channels)))
    embed.add_field(name="Voice channels", value=str(len(guild.voice_channels)))
    embed.add_field(name="Created", value=discord.utils.format_dt(guild.created_at, style="D"), inline=False)
    if guild.icon:
        embed.set_thumbnail(url=guild.icon.url)
    await interaction.response.send_message(embed=embed, ephemeral=True)


# /tickets
tickets = app_commands.Group(name="tickets", description="Set up private support tickets.")


class TicketCloseView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Close ticket", style=discord.ButtonStyle.danger, custom_id="oeg:ticket:close")
    async def close(self, interaction: discord.Interaction, button: discord.ui.Button):
        topic = interaction.channel.topic or ""
        owner = int(topic.split(":", 1)[1]) if topic.startswith("ticket-owner:") and topic.split(":", 1)[1].isdigit() else 0
        cfg = load_data().get(str(interaction.guild.id), {}).get("tickets", {})
        staff_id = cfg.get("staff_role")
        staff = staff_id and any(r.id == staff_id for r in interaction.user.roles)
        if interaction.user.id != owner and not staff and not interaction.user.guild_permissions.manage_channels:
            await interaction.response.send_message("Only the ticket owner or staff can close this.", ephemeral=True)
            return
        await interaction.response.send_message("Closing ticket.", ephemeral=True)
        await interaction.channel.delete(reason=f"Ticket closed by {interaction.user}")


class TicketOpenView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Open a ticket", style=discord.ButtonStyle.primary, emoji="🎫", custom_id="oeg:ticket:open")
    async def open_ticket(self, interaction: discord.Interaction, button: discord.ui.Button):
        cfg = load_data().get(str(interaction.guild.id), {}).get("tickets", {})
        category = interaction.guild.get_channel(cfg.get("category", 0))
        if not isinstance(category, discord.CategoryChannel):
            await interaction.response.send_message("Tickets are not configured. Ask an admin to run /tickets setup.", ephemeral=True)
            return
        existing = discord.utils.get(category.text_channels, topic=f"ticket-owner:{interaction.user.id}")
        if existing:
            await interaction.response.send_message(f"You already have a ticket: {existing.mention}", ephemeral=True)
            return
        overwrites = {
            interaction.guild.default_role: discord.PermissionOverwrite(view_channel=False),
            interaction.user: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True),
            interaction.guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True, manage_channels=True)
        }
        staff_role = interaction.guild.get_role(cfg.get("staff_role", 0))
        if staff_role:
            overwrites[staff_role] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True)
        await interaction.response.defer(ephemeral=True, thinking=True)
        channel = await interaction.guild.create_text_channel(
            f"ticket-{safe_name(interaction.user.display_name)}",
            category=category, topic=f"ticket-owner:{interaction.user.id}",
            overwrites=overwrites, reason=f"Ticket opened by {interaction.user}"
        )
        await channel.send(f"{interaction.user.mention} Your support ticket is open.", view=TicketCloseView())
        await interaction.followup.send(f"Created {channel.mention}.", ephemeral=True)


@tickets.command(name="setup", description="Choose the ticket category and optional staff role.")
@app_commands.checks.has_permissions(manage_guild=True)
async def ticket_setup(interaction: discord.Interaction, category: discord.CategoryChannel, staff_role: discord.Role = None):
    data = load_data()
    settings_for(data, interaction.guild.id)["tickets"] = {"category": category.id, "staff_role": staff_role.id if staff_role else None}
    save_data(data)
    await interaction.response.send_message("Ticket system configured. Use /tickets panel to post the opening panel.", ephemeral=True)


@tickets.command(name="panel", description="Post a ticket-opening panel.")
@app_commands.checks.has_permissions(manage_guild=True)
async def ticket_panel(interaction: discord.Interaction, channel: discord.TextChannel):
    cfg = load_data().get(str(interaction.guild.id), {}).get("tickets", {})
    if not isinstance(interaction.guild.get_channel(cfg.get("category", 0)), discord.CategoryChannel):
        await interaction.response.send_message("Run /tickets setup first.", ephemeral=True)
        return
    embed = discord.Embed(title="Need help?", description="Press below to open a private support ticket.", colour=discord.Colour.blurple())
    await channel.send(embed=embed, view=TicketOpenView())
    await interaction.response.send_message(f"Ticket panel posted in {channel.mention}.", ephemeral=True)


@tickets.command(name="close", description="Close the current ticket.")
async def ticket_close(interaction: discord.Interaction):
    if not interaction.channel or not (interaction.channel.topic or "").startswith("ticket-owner:"):
        await interaction.response.send_message("This is not an OEG ticket channel.", ephemeral=True)
        return
    owner = int(interaction.channel.topic.split(":", 1)[1])
    cfg = load_data().get(str(interaction.guild.id), {}).get("tickets", {})
    staff_id = cfg.get("staff_role")
    staff = staff_id and any(r.id == staff_id for r in interaction.user.roles)
    if interaction.user.id != owner and not staff and not interaction.user.guild_permissions.manage_channels:
        await interaction.response.send_message("Only the ticket owner or staff can close this.", ephemeral=True)
        return
    await interaction.response.send_message("Closing ticket.", ephemeral=True)
    await interaction.channel.delete(reason=f"Ticket closed by {interaction.user}")


# /roles
roles_group = app_commands.Group(name="roles", description="Post self-assignable role menus.")


class RoleSelect(discord.ui.Select):
    def __init__(self, role_list):
        options = [discord.SelectOption(label=r.name[:100], value=str(r.id)) for r in role_list[:25]]
        super().__init__(placeholder="Choose a role to toggle", min_values=1, max_values=1, options=options)

    async def callback(self, interaction: discord.Interaction):
        role = interaction.guild.get_role(int(self.values[0]))
        if not role or role.is_default() or role.managed or role >= interaction.guild.me.top_role:
            await interaction.response.send_message("That role is unavailable.", ephemeral=True)
            return
        if role in interaction.user.roles:
            await interaction.user.remove_roles(role, reason="Self-service role menu")
            await interaction.response.send_message(f"Removed {role.name}.", ephemeral=True)
        else:
            await interaction.user.add_roles(role, reason="Self-service role menu")
            await interaction.response.send_message(f"Added {role.name}.", ephemeral=True)


class RoleMenuView(discord.ui.View):
    def __init__(self, role_list):
        super().__init__(timeout=None)
        self.add_item(RoleSelect(role_list))


@roles_group.command(name="panel", description="Post a self-assignable role menu (up to five roles).")
@app_commands.checks.has_permissions(manage_guild=True)
async def role_panel(interaction: discord.Interaction, channel: discord.TextChannel, role_one: discord.Role, role_two: discord.Role = None, role_three: discord.Role = None, role_four: discord.Role = None, role_five: discord.Role = None):
    selected = [r for r in (role_one, role_two, role_three, role_four, role_five) if r]
    if any(r.is_default() or r.managed or r >= interaction.guild.me.top_role for r in selected):
        await interaction.response.send_message("Move the bot's role above every menu role first. Managed roles cannot be assigned.", ephemeral=True)
        return
    embed = discord.Embed(title="Choose your roles", description="Select a role to add or remove it. You can change your selection later.", colour=discord.Colour.blurple())
    await channel.send(embed=embed, view=RoleMenuView(selected))
    await interaction.response.send_message(f"Role menu posted in {channel.mention}.", ephemeral=True)


def register_feature_commands(bot):
    for group in (manage, moderation, welcome, stats, tickets, roles_group):
        bot.tree.add_command(group)
    bot.add_listener(member_join, "on_member_join")
    bot.add_listener(member_remove, "on_member_remove")
    bot.add_view(TicketOpenView())
    bot.add_view(TicketCloseView())
