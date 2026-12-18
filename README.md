# OEG Server Architect

A Discord server blueprint builder by Overengineered Games.

## Commands

- `/config action:list` — list available blueprints.
- `/config action:preview name:starter` — preview a blueprint.
- `/config action:info name:starter` — show blueprint details.
- `/config action:print name:starter` — create missing roles, categories, and channels.

Blueprints are JSON files stored in `blueprints/`. Add another JSON file there to add another reusable server layout; the bot code does not need to change.

## Run locally

1. Install Python 3.10 or newer.
2. Run `pip install -r requirements.txt`.
3. Set the `DISCORD_TOKEN` environment variable to your bot token.
4. Run `python bot.py`.

Never commit your bot token or put it in source code.

## Discord permissions

Invite the bot with the `bot` and `applications.commands` OAuth scopes. It needs Manage Roles, Manage Channels, View Channels, Send Messages, and Read Message History. Put the bot's role above roles it needs to create/manage.

The build command requires the person running it to have Manage Server. Builds are additive: existing items are not deleted or modified. Categories can optionally use `visible_to_roles` to restrict visibility.

## Current status

Initial bot scaffold and starter community blueprint. Hosting and additional blueprint features are next.
