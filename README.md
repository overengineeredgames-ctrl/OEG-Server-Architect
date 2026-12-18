# OEG Server Architect

A Discord server layout builder by Overengineered Games.

## Commands

Use the slash command `/config`:

- `action:list` — list available server types and themed layouts.
- `action:preview name:faction` — preview the default faction layout.
- `action:preview name:faction theme:gaming` — preview the gaming faction layout.
- `action:preview name:news theme:politics` — preview the political news layout.
- `action:print name:rp` — build the default roleplay layout.
- `action:print name:faction theme:gaming` — build the gaming faction layout.

The theme is optional. If a requested theme does not exist for a server type, the bot uses that type's default blueprint and tells you.

## Included layouts

- `faction` — general faction server
- `faction-gaming` — gaming faction server
- `news` — general news server
- `news-politics` — political news server
- `rp` — general roleplay server
- `starter` — simple community server

Blueprints are JSON files in `blueprints/`. Add another file to add a layout; for example, `militaryrp-modern.json` is selected with `name:militaryrp theme:modern`.

## Run the bot

1. Use Python 3.10 or newer.
2. Install dependencies with `pip install -r requirements.txt`.
3. Set an environment variable named `DISCORD_TOKEN` to the bot token.
4. Start it with `python bot.py`.

Never commit the bot token or paste it into source code. Add it only as a private environment variable/secret in the hosting service.

## Discord permissions

Invite the bot with the `bot` and `applications.commands` OAuth scopes. It needs Manage Roles, Manage Channels, View Channels, Send Messages, and Read Message History. Move the bot's role above the roles it needs to create.

The person running a build command must have Manage Server. Builds are additive: existing roles and channels are not deleted or edited. Private categories can use `visible_to_roles` in a blueprint.

## Status

The command system and starter blueprints are committed. The bot still needs to be started on a host with the private `DISCORD_TOKEN` environment variable before it will appear online.
