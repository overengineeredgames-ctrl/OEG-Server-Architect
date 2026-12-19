# OEG Server Architect

A Discord server layout builder by Overengineered Games.

## Commands

### `/config`

- **Action** — List server types and themes, preview a layout, or build a server.
- **Type** — Choose a server type from the dropdown.
- **Theme** — Optional dropdown. Every listed type can be combined with every listed theme; all 45 themed combinations have dedicated blueprints.

Examples:
- `/config action:Preview layout type:Faction`
- `/config action:Preview layout type:News theme:Politics`
- `/config action:Build server type:Gaming theme:Modern`
- `/config action:List server types and themes`

### `/reset`

Privately asks for confirmation, then deletes channels, categories, and custom roles the bot can manage. It creates exactly one text channel named `#general`. Discord-managed roles, `@everyone`, and roles the bot cannot manage are preserved. Deleted messages cannot be recovered.

## Included server types

- Business
- Community
- Faction
- Gaming
- Government
- News
- Roleplay (RP)
- Starter Community
- Support

## Included themes

- Gaming
- Politics
- Modern
- Professional
- Community

Every theme is available for every type: 9 server types × 5 themes = **45 dedicated themed blueprints**, plus 9 unthemed base layouts. Existing hand-crafted themed layouts were preserved. Newly completed combinations inherit the type's full structure and receive the selected theme's coordinated role-color palette and theme metadata.

## Blueprint features

Blueprint JSON files support:
- Roles, role colors, and selected Discord role permissions.
- Categories and private category visibility using `visible_to_roles`.
- Text and voice channels.
- Text channel topics/descriptions.
- Welcome and rules channels where appropriate.

Blueprint files live in `blueprints/`. To add a type, add `<type>.json`. To add a themed layout, add `<type>-<theme>.json`.

## Build behavior and permissions

Builds are additive: existing roles, categories, and channels are left untouched. The bot only creates missing items. The bot reports created items and individual failures privately to the command runner.

The person running a build or reset needs **Manage Server**. The bot needs **Manage Roles** and **Manage Channels**, plus permission to view and send interaction responses. Move the bot's role above the roles it needs to create or delete.

Private categories use the `visible_to_roles` list in a blueprint. Make sure those role names match roles defined in the same blueprint.

## Run the bot

1. Use Python 3.10 or newer.
2. Install dependencies with `pip install -r requirements.txt`.
3. Set an environment variable named `DISCORD_TOKEN` to the bot token.
4. Start it with `python bot.py`.

Never commit the bot token or paste it into source code. Add it only as a private environment variable/secret in the hosting service.


## Server management features

The bot also includes six command groups:

- **/manage** — rename text channels, edit channel topics, create text channels, delete text channels with confirmation, and create or rename roles.
- **/moderation** — warn members, view saved warnings, timeout, kick, ban, and configure a moderation log channel.
- **/welcome** — configure welcome and goodbye messages and an automatic role for new members. Message placeholders: {user}, {server}, and {member_count}.
- **/stats** — show server member, role, category, text-channel, and voice-channel counts.
- **/tickets** — configure a ticket category and optional staff role, post a ticket panel, and close tickets. Ticket opening and closing buttons remain active after a bot restart.
- **/roles** — post a self-service role menu with up to five roles. The menu expires after 10 minutes.

Settings and warning records are stored in server_settings.json beside the bot code. Keep the hosting service's persistent storage enabled if available, and back up this file. If the file is lost, saved settings and warning history are lost.

### Additional Discord setup

Enable the **Server Members Intent** and **Message Content Intent** in the Discord Developer Portal (Bot settings → Privileged Gateway Intents). Message Content Intent is needed for blocked-phrase automod and XP leveling. The bot also needs the relevant Discord permissions for each feature: Manage Channels, Manage Roles, Moderate Members, Kick Members, Ban Members, and View Channel/Send Messages, and Manage Messages for automod. Its highest role must be above roles it assigns or moderates.

Commands are permission-checked, and destructive channel deletion asks for confirmation. Test new features in a private test server before using them in a live community.


## Personal templates and server swaps

- **/temp copy name** — Save the current server structure to the invoking user's personal template library.
- **/temp paste name** — Add a saved template to the current server without deleting existing items.
- **/temp purge name** — Confirm a full replacement. The bot saves a pre-purge backup, removes manageable channels/categories/roles, then deploys the template.
- **/temp list**, **/temp info**, **/temp rename**, and **/temp delete** — Manage personal templates. **/temp restore-backup** additively restores the latest automatic pre-replacement backup.
- **/swap quickset** — Create a basic server with Owner, Administrator, Moderator and Member roles; INFORMATION, COMMUNITY and VOICE categories; and a starter ruleset in #rules.
- **/swap quickset replace:true** — Confirm, back up and replace the existing manageable server layout with Quickset.
- **/swap template name** — Deploy a personal template without deleting existing items.
- **/swap config server_type theme** — Confirm, back up and replace the server with a selected blueprint type/theme.

Templates store role settings, category/channel structure, topics, selected channel settings and role-based permission overwrites. They do not copy members, messages, message history, or member-specific channel overwrites. When pasting into another server, role permissions are recreated by role name; role hierarchy positions may need manual adjustment. Existing matching roles, categories and channels are reused rather than overwritten.

The bot stores personal templates in `user_templates.json` and pre-replacement backups in `server_backups.json`, beside the bot code. These files must be on persistent host storage. Backups are saved automatically before `/temp purge`, `/swap quickset replace:true`, and `/swap config`; they are not a complete message backup.

### Developer access bypass

Set `OEG_OWNER_IDS` in the hosting environment to a comma-separated list of trusted Discord user IDs. Those accounts bypass the initial three-template free limit. Do not put Discord bot tokens or other secrets in source code.


## Advanced roadmap features (new)

### Server protection
- **/protect audit** — report bot permission gaps, missing basic channels, and duplicate channel names.
- **/protect repair** — safely create missing #rules and #general channels.
- **/protect backup** — save a structural backup (latest five retained).
- **/protect restore** — additively restore the latest structural backup.
- **/protect lockdown action:Enable/Disable** — temporarily deny @everyone message sending in text channels, then restore the saved prior values.

Backups are structural only. They do not contain messages, members, or message history. Keep host storage persistent.

### Advanced architecture
- **/architect save-channel** and **/architect apply-channel** — save/reuse text channel topics and settings.
- **/architect permission** — allow, deny, or reset one permission override for a role in a channel.
- **/architect role-position** — move a manageable role to a chosen position below the bot's highest role.

### Community tools
- **/automod add-word**, **/automod remove-word**, and **/automod status** — basic blocked-phrase moderation. Messages containing configured phrases are deleted when the bot has Manage Messages.
- **/community level** and **/community leaderboard** — XP and levels, with a 60-second per-member earning cooldown.
- **/community suggestions-channel** — configure the suggestions destination.
- **/community suggest** — submit suggestions with 👍/👎 reactions.
- **/community poll** — create a yes/no reaction poll.
- **/community verification-setup** — configure a verified role and post a persistent verification button.
- **/community giveaway** — start a reaction-entry giveaway.
- **/community giveaway-draw** — draw a winner from a giveaway message.

### OEG Ultra dashboard foundation
The `dashboard/` folder documents the planned OAuth2/API/bot-bridge architecture. It is not a live dashboard yet. The bot token and OAuth secrets must remain in private host environment variables. Leveling, advanced automod, channel-template libraries, and a visual automation builder remain future implementation work; they are not represented as shipped features.


### Current implementation boundaries
- Poll and giveaway durations are displayed as suggested windows; they do not automatically close or draw. Staff use **/community giveaway-draw** manually after the entry window.
- Automod currently supports configured blocked words/phrases only. It is not yet a full spam, invite-link, raid, or mention-spam defense suite.
- Channel templates currently preserve text-channel topic, slowmode, and NSFW setting; they do not yet clone channel permission overwrites.
- The OEG Ultra dashboard folder is an architecture foundation only. A working OAuth2 dashboard, live API, and visual automation builder are still separate development work.

## Central menu

Use `/menu` to open the OEG Server Architect control panel. It groups the bot's tools into Server Setup, My Templates, Protection & Moderation, Server Management, Community, and Statistics. The menu is private to the person who opened it.

The first menu release is the navigation/dashboard layer. Existing slash-command groups remain registered temporarily while their actions are migrated into interactive menu forms; `/reset` also remains a separate command because it is destructive and requires its own confirmation. Do not remove the legacy commands until their menu replacements are implemented and tested.

### Menu migration status
- `/menu` now contains working interactive Server Setup and My Templates sections.
- Server Setup supports layout preview, additive layout builds, confirmed layout replacement, Quickset, and confirmed Quickset replacement.
- My Templates supports save, list, inspect, additive load, confirmed replacement, rename, delete, and additive backup restore.
- The old `/config`, `/temp`, and `/swap` slash-command groups are no longer registered. Their actions are accessed through `/menu`.
- Other feature groups are being migrated in later stages; until then, their existing slash commands remain available. `/reset` remains separate with its own confirmation.
- Template data remains private to the Discord account that saved it.
