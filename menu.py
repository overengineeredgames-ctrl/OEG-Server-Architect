import discord
from discord import app_commands
from discord.ext import commands


SECTIONS = {
    "setup": {
        "title": "Server Setup",
        "description": "Build and manage complete server layouts.",
        "actions": [
            ("Build a server", "Choose one of 9 server types and 5 themes. Current command: /config"),
            ("Quickset", "Create a basic server with rules, general chat, and voice. Current command: /swap quickset"),
            ("Preview a layout", "Preview a blueprint before building it. Current command: /config"),
            ("Reset server", "Destructive: removes manageable channels, categories, and roles. Separate command: /reset"),
        ],
    },
    "templates": {
        "title": "My Templates",
        "description": "Save and reuse server layouts tied to your Discord account.",
        "actions": [
            ("Save a template", "Save this server's structure. Current command: /temp copy"),
            ("Load a template", "Add your saved layout to this server. Current command: /temp paste"),
            ("Replace with a template", "Back up, then replace the manageable layout. Current command: /temp purge"),
            ("Manage saved templates", "List, view, rename, or delete your saved templates. Current commands: /temp list, /temp info, /temp rename, /temp delete"),
            ("Restore backup", "Additively restore the latest pre-replacement backup. Current command: /temp restore-backup"),
        ],
    },
    "protection": {
        "title": "Protection & Moderation",
        "description": "Audit server setup, protect channels, and moderate members.",
        "actions": [
            ("Server audit and repair", "Check common setup issues and safely create missing #rules/#general. Current commands: /protect audit, /protect repair"),
            ("Backups", "Save or additively restore a structural backup. Current commands: /protect backup, /protect restore"),
            ("Lockdown", "Temporarily stop @everyone from sending messages, with saved permissions for restoration. Current command: /protect lockdown"),
            ("Member moderation", "Warn, inspect warnings, timeout, kick, and ban. Current group: /moderation"),
            ("Auto moderation", "Manage blocked words and phrases. Current group: /automod"),
        ],
    },
    "management": {
        "title": "Server Management",
        "description": "Control channels, roles, permissions, and reusable channel settings.",
        "actions": [
            ("Channels", "Rename, edit topics, create, or delete text channels. Current group: /manage"),
            ("Roles", "Create, rename, and reposition roles. Current commands: /manage and /architect"),
            ("Permissions", "Allow, deny, or reset a role permission in a channel. Current command: /architect permission"),
            ("Channel templates", "Save and apply channel settings. Current commands: /architect save-channel, /architect apply-channel"),
        ],
    },
    "community": {
        "title": "Community",
        "description": "Set up the systems that keep a server active and organized.",
        "actions": [
            ("Welcome and autorole", "Configure welcome/goodbye messages and automatic roles. Current group: /welcome"),
            ("Tickets", "Configure ticket categories and post ticket panels. Current group: /tickets"),
            ("Suggestions and polls", "Configure suggestions and create polls. Current commands: /community suggest, /community poll"),
            ("Verification", "Set up a verified role and verification panel. Current command: /community verification-setup"),
            ("Giveaways", "Start giveaways and draw winners. Current commands: /community giveaway, /community giveaway-draw"),
            ("Levels", "View member levels and the server leaderboard. Current commands: /community level, /community leaderboard"),
            ("Self-assign roles", "Post a role-selection panel. Current command: /roles panel"),
        ],
    },
    "stats": {
        "title": "Statistics",
        "description": "Review server information and community activity.",
        "actions": [
            ("Server overview", "View member, role, category, and channel counts. Current command: /stats server"),
            ("Community leaderboard", "See the top members by earned XP. Current command: /community leaderboard"),
            ("My level", "View your XP and current level. Current command: /community level"),
        ],
    },
}


class MenuSelect(discord.ui.Select):
    def __init__(self):
        options = [
            discord.SelectOption(label="Server Setup", value="setup", emoji="🛠️"),
            discord.SelectOption(label="My Templates", value="templates", emoji="📁"),
            discord.SelectOption(label="Protection & Moderation", value="protection", emoji="🛡️"),
            discord.SelectOption(label="Server Management", value="management", emoji="⚙️"),
            discord.SelectOption(label="Community", value="community", emoji="👥"),
            discord.SelectOption(label="Statistics", value="stats", emoji="📊"),
        ]
        super().__init__(
            placeholder="Choose a section...",
            min_values=1,
            max_values=1,
            options=options,
            custom_id="oeg:menu:section",
        )

    async def callback(self, interaction: discord.Interaction):
        await self.view.show_section(interaction, self.values[0])


class MenuView(discord.ui.View):
    def __init__(self, owner_id: int):
        super().__init__(timeout=180)
        self.owner_id = owner_id
        self.add_item(MenuSelect())

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message(
                "This menu belongs to the person who opened it. Run /menu to open your own.",
                ephemeral=True,
            )
            return False
        return True

    async def show_section(self, interaction: discord.Interaction, key: str):
        section = SECTIONS[key]
        lines = [section["description"], ""]
        for title, details in section["actions"]:
            lines.append(f"**{title}**\n{details}")
        embed = discord.Embed(
            title=f"OEG Server Architect • {section['title']}",
            description="\n\n".join(lines),
            colour=discord.Colour.blurple(),
        )
        embed.set_footer(text="Select another section above to navigate. Run /menu to reopen this panel.")
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="Home", style=discord.ButtonStyle.secondary, emoji="🏠", row=1)
    async def home(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.edit_message(embed=home_embed(), view=self)


def home_embed():
    embed = discord.Embed(
        title="OEG Server Architect",
        description=(
            "Welcome to your server control panel. Choose a section from the menu below.\n\n"
            "**Server Setup** — Build layouts and configure your server.\n"
            "**My Templates** — Save and reuse your own server designs.\n"
            "**Protection & Moderation** — Audits, backups, lockdown, and member moderation.\n"
            "**Server Management** — Channels, roles, and permissions.\n"
            "**Community** — Welcome, tickets, suggestions, verification, and more.\n"
            "**Statistics** — Server and community insights.\n\n"
            "This is the new central dashboard. Existing actions are being moved into interactive controls in stages."
        ),
        colour=discord.Colour.blurple(),
    )
    embed.set_footer(text="OEG Server Architect • Don't dream it, build it.")
    return embed


def register_menu_command(bot: commands.Bot):
    @bot.tree.command(name="menu", description="Open the OEG Server Architect control panel.")
    async def menu(interaction: discord.Interaction):
        if interaction.guild is None:
            await interaction.response.send_message(
                "Open this command inside a Discord server.", ephemeral=True
            )
            return
        await interaction.response.send_message(
            embed=home_embed(),
            view=MenuView(interaction.user.id),
            ephemeral=True,
        )
