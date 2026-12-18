# OEG Server Architect

A Discord server layout builder by Overengineered Games.

## Commands

### `/config`

- **Action** — List server types and themes, preview a layout, or build a server.
- **Type** — Choose a server type from the dropdown.
- **Theme** — Optional dropdown. If that type/theme combination is not available, the bot uses the type's default layout and says so.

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

Not every theme is available for every type. Unsupported combinations fall back to that type's default blueprint.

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
