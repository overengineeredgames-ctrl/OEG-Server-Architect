import discord
from datetime import datetime, timezone
from discord.ext import commands

SECTIONS = {
    "setup": ("Server Setup", "Build, preview, and configure a server layout."),
    "templates": ("My Templates", "Save and reuse layouts tied to your Discord account."),
    "protection": ("Protection & Moderation", "Audits, backups, lockdown, and moderation tools."),
    "management": ("Server Management", "Channels, roles, and permissions."),
    "community": ("Community", "Welcome, tickets, suggestions, verification, and more."),
    "stats": ("Statistics", "Server and community insights."),
}


def can_manage(interaction):
    return bool(interaction.guild and interaction.user.guild_permissions.manage_guild)


class OwnedView(discord.ui.View):
    def __init__(self, owner_id, timeout=300):
        super().__init__(timeout=timeout)
        self.owner_id = owner_id

    async def interaction_check(self, interaction):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message(
                "This menu belongs to the person who opened it. Run /menu to open your own.",
                ephemeral=True,
            )
            return False
        return True


class SectionSelect(discord.ui.Select):
    def __init__(self):
        options = [
            discord.SelectOption(label="Server Setup", value="setup", emoji="🛠️"),
            discord.SelectOption(label="My Templates", value="templates", emoji="📁"),
            discord.SelectOption(label="Protection & Moderation", value="protection", emoji="🛡️"),
            discord.SelectOption(label="Server Management", value="management", emoji="⚙️"),
            discord.SelectOption(label="Community", value="community", emoji="👥"),
            discord.SelectOption(label="Statistics", value="stats", emoji="📊"),
        ]
        super().__init__(placeholder="Choose a section...", min_values=1, max_values=1, options=options)

    async def callback(self, interaction):
        key = self.values[0]
        if key == "setup":
            view, embed = SetupView(self.view.owner_id), section_embed("setup")
        elif key == "templates":
            view, embed = TemplateView(self.view.owner_id), section_embed("templates")
        else:
            view, embed = SectionView(self.view.owner_id, key), section_embed(key)
        await interaction.response.edit_message(embed=embed, view=view)


class MenuView(OwnedView):
    def __init__(self, owner_id):
        super().__init__(owner_id)
        self.add_item(SectionSelect())

    @discord.ui.button(label="Home", style=discord.ButtonStyle.secondary, emoji="🏠", row=1)
    async def home(self, interaction, button):
        await interaction.response.edit_message(embed=home_embed(), view=self)


class SectionView(OwnedView):
    def __init__(self, owner_id, key):
        super().__init__(owner_id)
        self.key = key
        self.add_item(SectionSelect())

    @discord.ui.button(label="Back to menu", style=discord.ButtonStyle.secondary, row=1)
    async def back(self, interaction, button):
        await interaction.response.edit_message(embed=home_embed(), view=MenuView(self.owner_id))


def home_embed():
    embed = discord.Embed(
        title="OEG Server Architect",
        description=(
            "Welcome to your server control panel. Choose a section below.\n\n"
            "**Server Setup** — Build and preview server layouts.\n"
            "**My Templates** — Save and reuse your own server designs.\n"
            "**Protection & Moderation** — Audits, backups, lockdown, and moderation.\n"
            "**Server Management** — Channels, roles, and permissions.\n"
            "**Community** — Welcome, tickets, suggestions, verification, and more.\n"
            "**Statistics** — Server and community insights."
        ),
        colour=discord.Colour.blurple(),
    )
    embed.set_footer(text="OEG Server Architect • Don't dream it, build it.")
    return embed


def section_embed(key, extra=None):
    title, description = SECTIONS[key]
    embed = discord.Embed(title=f"OEG Server Architect • {title}", description=description, colour=discord.Colour.blurple())
    if extra:
        embed.add_field(name="Available actions", value=extra, inline=False)
    embed.set_footer(text="Use the dropdown to switch sections. This panel is private to you.")
    return embed


class ConfirmView(OwnedView):
    def __init__(self, owner_id, action, label):
        super().__init__(owner_id, timeout=90)
        self.action = action
        self.label = label

    @discord.ui.button(label="Confirm", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction, button):
        await interaction.response.edit_message(content=f"{self.label} started. Please wait...", embed=None, view=None)
        try:
            await self.action(interaction)
        except Exception:
            await interaction.followup.send("That action failed. Check the FadeHost logs for details.", ephemeral=True)
            raise

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction, button):
        await interaction.response.edit_message(content="Cancelled. Nothing was changed.", embed=None, view=None)


TYPE_NAMES = {
    "business": "Business", "community": "Community", "faction": "Faction",
    "gaming": "Gaming", "government": "Government", "news": "News",
    "rp": "Roleplay", "starter": "Starter Community", "support": "Support",
}
THEME_NAMES = ["gaming", "politics", "modern", "professional", "community"]


class BuildModal(discord.ui.Modal, title="Choose a server layout"):
    server_type = discord.ui.TextInput(label="Server type", placeholder="gaming, business, faction, government...", max_length=20)
    theme = discord.ui.TextInput(label="Theme (optional)", placeholder="gaming, politics, modern, professional, community", required=False, max_length=20)

    def __init__(self, owner_id, replace=False, preview=False):
        super().__init__()
        self.owner_id = owner_id
        self.replace = replace
        self.preview = preview

    async def on_submit(self, interaction):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("This form belongs to another user.", ephemeral=True)
            return
        import __main__ as running_bot
        load_blueprint = running_bot.load_blueprint
        blueprint_summary = running_bot.blueprint_summary
        from templates import take_snapshot, write_store, read_store, BACKUP_FILE, purge_layout
        try:
            key, blueprint, fallback = load_blueprint(self.server_type.value, self.theme.value)
        except (ValueError, FileNotFoundError, Exception) as error:
            await interaction.response.send_message(f"Couldn't load that layout: {error}", ephemeral=True)
            return
        summary = blueprint_summary(key, blueprint)
        if self.preview:
            await interaction.response.send_message(summary[:1900], ephemeral=True)
            return
        if not can_manage(interaction):
            await interaction.response.send_message("You need Manage Server permission to build or replace a layout.", ephemeral=True)
            return
        if len(summary) > 1300:
            summary = summary[:1280] + "\n…"
        warning = f"**{blueprint.get('display_name', key)}**\n{summary}\n\n"
        if self.replace:
            warning += "⚠️ This will save a backup, then delete manageable channels, categories, and custom roles. Messages in deleted channels will be lost."
        else:
            warning += "This is an additive build. Existing server items will be left untouched."
        if fallback:
            warning += "\nThe requested theme was unavailable; the default type layout will be used."
        async def run(after):
            if self.replace:
                backups = read_store(BACKUP_FILE)
                backups[str(after.guild.id)] = {"saved_at": datetime.now(timezone.utc).isoformat(), "snapshot": take_snapshot(after.guild)}
                write_store(BACKUP_FILE, backups)
                removed = await purge_layout(after.guild)
            else:
                removed = None
            roles, categories, channels, failures = await running_bot.build_server(after.guild, blueprint)
            result = f"**Layout built.** Created {roles} roles, {categories} categories, and {channels} channels."
            if removed:
                result += f"\nRemoved {removed[0]} channels, {removed[1]} categories, and {removed[2]} roles. Backup saved."
                failures = removed[3] + failures
            if failures:
                result += "\n\nIssues:\n" + "\n".join(f"• {item}" for item in failures[:7])
            await after.followup.send(result[:1900], ephemeral=True)
        await interaction.response.send_message(warning[:1900], view=ConfirmView(self.owner_id, run, "Layout build"), ephemeral=True)


class QuicksetAction(OwnedView):
    def __init__(self, owner_id, replace):
        super().__init__(owner_id, timeout=90)
        self.replace = replace

    @discord.ui.button(label="Confirm Quickset", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction, button):
        await interaction.response.edit_message(content="Building Quickset...", embed=None, view=None)
        from templates import quickset_build
        result = await quickset_build(interaction.guild, replace=self.replace)
        await interaction.followup.send(result, ephemeral=True)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction, button):
        await interaction.response.edit_message(content="Quickset cancelled.", embed=None, view=None)


class SetupActionSelect(discord.ui.Select):
    def __init__(self):
        options = [
            discord.SelectOption(label="Preview a layout", value="preview", description="Inspect roles and channels before building"),
            discord.SelectOption(label="Build a layout", value="build", description="Add a selected layout without deleting existing items"),
            discord.SelectOption(label="Replace with a layout", value="replace", description="Back up, then replace the manageable layout"),
            discord.SelectOption(label="Quickset", value="quickset", description="Create a basic community server"),
            discord.SelectOption(label="Replace with Quickset", value="quickset_replace", description="Back up and replace the current layout"),
        ]
        super().__init__(placeholder="Choose a setup action...", min_values=1, max_values=1, options=options)

    async def callback(self, interaction):
        action = self.values[0]
        if action == "preview":
            await interaction.response.send_modal(BuildModal(self.view.owner_id, replace=False, preview=True))
        elif action == "build":
            await interaction.response.send_modal(BuildModal(self.view.owner_id, replace=False, preview=False))
        elif action == "replace":
            await interaction.response.send_modal(BuildModal(self.view.owner_id, replace=True, preview=False))
        elif action in ("quickset", "quickset_replace"):
            if not can_manage(interaction):
                await interaction.response.send_message("You need Manage Server permission.", ephemeral=True)
                return
            replace = action == "quickset_replace"
            if replace:
                await interaction.response.send_message(
                    "⚠️ **Replace this server with Quickset?** A backup will be saved first. Manageable channels, categories and roles will be deleted; messages in deleted channels will be lost.",
                    view=QuicksetAction(self.view.owner_id, True), ephemeral=True
                )
            else:
                await interaction.response.defer(ephemeral=True, thinking=True)
                from templates import quickset_build
                await interaction.followup.send(await quickset_build(interaction.guild), ephemeral=True)


class SetupView(OwnedView):
    def __init__(self, owner_id):
        super().__init__(owner_id)
        self.add_item(SectionSelect())
        self.add_item(SetupActionSelect())

    @discord.ui.button(label="Back to menu", style=discord.ButtonStyle.secondary, row=2)
    async def back(self, interaction, button):
        await interaction.response.edit_message(embed=home_embed(), view=MenuView(self.owner_id))


class SaveTemplateModal(discord.ui.Modal, title="Save this server"):
    name = discord.ui.TextInput(label="Template name", placeholder="My community server", max_length=50)

    def __init__(self, owner_id):
        super().__init__()
        self.owner_id = owner_id

    async def on_submit(self, interaction):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("This form belongs to another user.", ephemeral=True)
            return
        if not can_manage(interaction):
            await interaction.response.send_message("You need Manage Server permission to save a server template.", ephemeral=True)
            return
        from templates import store_template, take_snapshot
        try:
            store_template(interaction.user.id, self.name.value, take_snapshot(interaction.guild))
        except ValueError as error:
            await interaction.response.send_message(str(error), ephemeral=True)
            return
        await interaction.response.send_message(
            f"Saved **{self.name}** to your personal templates. Templates are private to your Discord account; members and messages are not copied.",
            ephemeral=True
        )


class TemplateNameSelect(discord.ui.Select):
    def __init__(self, owner_id, action, names):
        self.action = action
        options = [discord.SelectOption(label=name[:100], value=name[:100]) for name in names[:25]]
        super().__init__(placeholder="Choose one of your saved templates...", min_values=1, max_values=1, options=options)

    async def callback(self, interaction):
        name = self.values[0]
        from templates import get_template, deploy_template, read_store, TEMPLATE_FILE, write_store
        if self.action == "load":
            if not can_manage(interaction):
                await interaction.response.send_message("You need Manage Server permission to load a template.", ephemeral=True)
                return
            await interaction.response.defer(ephemeral=True, thinking=True)
            await deploy_template(interaction, name, purge=False)
        elif self.action == "replace":
            if not can_manage(interaction):
                await interaction.response.send_message("You need Manage Server permission to replace a server layout.", ephemeral=True)
                return
            if get_template(interaction.user.id, name) is None:
                await interaction.response.send_message("Template not found.", ephemeral=True)
                return
            async def run(after):
                await after.followup.send("Starting replacement...", ephemeral=True)
                await deploy_template(after, name, purge=True)
            await interaction.response.send_message(
                f"⚠️ **Replace this server with {name}?** A backup will be saved first. Manageable channels, categories, and roles will be deleted. Messages in deleted channels will be lost.",
                view=ConfirmView(interaction.user.id, run, "Template replacement"), ephemeral=True
            )
        elif self.action == "delete":
            async def run(after):
                data = read_store(TEMPLATE_FILE)
                entries = data.get(str(after.user.id), {})
                if name in entries:
                    del entries[name]
                    write_store(TEMPLATE_FILE, data)
                await after.followup.send(f"Deleted your template **{name}**.", ephemeral=True)
            await interaction.response.send_message(
                f"Delete your personal template **{name}**?",
                view=ConfirmView(interaction.user.id, run, "Template deletion"), ephemeral=True
            )
        elif self.action == "info":
            snapshot = get_template(interaction.user.id, name)
            if snapshot is None:
                await interaction.response.send_message("Template not found.", ephemeral=True)
                return
            roles = len(snapshot.get("roles", []))
            categories = snapshot.get("categories", [])
            channels = sum(len(item.get("channels", [])) for item in categories) + len(snapshot.get("uncategorized", []))
            await interaction.response.send_message(
                f"**{name}**\nRoles: {roles}\nCategories: {len(categories)}\nChannels: {channels}\nIncludes role-based channel permissions. Members and message history are not copied.",
                ephemeral=True
            )


class RenameTemplateModal(discord.ui.Modal, title="Rename a template"):
    old_name = discord.ui.TextInput(label="Current template name", max_length=50)
    new_name = discord.ui.TextInput(label="New template name", max_length=50)

    def __init__(self, owner_id):
        super().__init__()
        self.owner_id = owner_id

    async def on_submit(self, interaction):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("This form belongs to another user.", ephemeral=True)
            return
        from templates import read_store, write_store, TEMPLATE_FILE
        data = read_store(TEMPLATE_FILE)
        entries = data.get(str(interaction.user.id), {})
        old, new = self.old_name.value.strip(), self.new_name.value.strip()[:50]
        if old not in entries:
            await interaction.response.send_message("I couldn't find that template in your account.", ephemeral=True)
        elif not new:
            await interaction.response.send_message("Enter a name for the template.", ephemeral=True)
        elif new in entries:
            await interaction.response.send_message("A template with that name already exists.", ephemeral=True)
        else:
            entries[new] = entries.pop(old)
            write_store(TEMPLATE_FILE, data)
            await interaction.response.send_message(f"Renamed **{old}** to **{new}**.", ephemeral=True)


class TemplateActionSelect(discord.ui.Select):
    def __init__(self):
        options = [
            discord.SelectOption(label="Save this server", value="save"),
            discord.SelectOption(label="List my templates", value="list"),
            discord.SelectOption(label="Load a template", value="load"),
            discord.SelectOption(label="Replace server with template", value="replace"),
            discord.SelectOption(label="Template information", value="info"),
            discord.SelectOption(label="Rename a template", value="rename"),
            discord.SelectOption(label="Delete a template", value="delete"),
            discord.SelectOption(label="Restore server backup", value="backup"),
        ]
        super().__init__(placeholder="Choose a template action...", min_values=1, max_values=1, options=options)

    async def callback(self, interaction):
        action = self.values[0]
        from templates import read_store, TEMPLATE_FILE, BACKUP_FILE, apply_snapshot
        if action == "save":
            await interaction.response.send_modal(SaveTemplateModal(self.view.owner_id))
        elif action == "rename":
            await interaction.response.send_modal(RenameTemplateModal(self.view.owner_id))
        elif action == "backup":
            if not can_manage(interaction):
                await interaction.response.send_message("You need Manage Server permission to restore a backup.", ephemeral=True)
                return
            backup = read_store(BACKUP_FILE).get(str(interaction.guild.id))
            if not backup or not backup.get("snapshot"):
                await interaction.response.send_message("No automatic backup was found for this server.", ephemeral=True)
                return
            async def run(after):
                roles, categories, channels, failures = await apply_snapshot(after.guild, backup["snapshot"])
                msg = f"Backup restored additively. Created {roles} roles, {categories} categories, and {channels} channels. Existing items were left in place."
                if failures:
                    msg += "\n\nIssues:\n" + "\n".join(f"• {item}" for item in failures[:7])
                await after.followup.send(msg[:1900], ephemeral=True)
            await interaction.response.send_message(
                "Restore the latest automatic backup additively? Existing items will not be deleted.",
                view=ConfirmView(self.view.owner_id, run, "Backup restore"), ephemeral=True
            )
        elif action == "list":
            entries = read_store(TEMPLATE_FILE).get(str(interaction.user.id), {})
            if not entries:
                await interaction.response.send_message("You haven't saved any templates yet.", ephemeral=True)
                return
            lines = [f"• **{name}** — {entry.get('created_at', 'date unavailable')[:10]}" for name, entry in entries.items()]
            await interaction.response.send_message("**Your personal templates**\n" + "\n".join(lines), ephemeral=True)
        else:
            entries = read_store(TEMPLATE_FILE).get(str(interaction.user.id), {})
            if not entries:
                await interaction.response.send_message("You haven't saved any templates yet.", ephemeral=True)
                return
            await interaction.response.send_message(
                f"Choose a template to {action}.",
                view=TemplateChoiceView(self.view.owner_id, action, list(entries.keys())),
                ephemeral=True
            )


class TemplateChoiceView(OwnedView):
    def __init__(self, owner_id, action, names):
        super().__init__(owner_id)
        self.add_item(TemplateNameSelect(owner_id, action, names))


class TemplateView(OwnedView):
    def __init__(self, owner_id):
        super().__init__(owner_id)
        self.add_item(SectionSelect())
        self.add_item(TemplateActionSelect())

    @discord.ui.button(label="Back to menu", style=discord.ButtonStyle.secondary, row=2)
    async def back(self, interaction, button):
        await interaction.response.edit_message(embed=home_embed(), view=MenuView(self.owner_id))


def register_menu_command(bot: commands.Bot):
    @bot.tree.command(name="menu", description="Open the OEG Server Architect control panel.")
    async def menu(interaction: discord.Interaction):
        if interaction.guild is None:
            await interaction.response.send_message("Open this command inside a Discord server.", ephemeral=True)
            return
        await interaction.response.send_message(embed=home_embed(), view=MenuView(interaction.user.id), ephemeral=True)
