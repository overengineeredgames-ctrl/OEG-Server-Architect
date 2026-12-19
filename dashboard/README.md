# OEG Ultra dashboard foundation

This folder is the planned web-dashboard home for OEG Ultra.

## Current status
This is architecture/documentation groundwork, not a live dashboard. The Discord bot remains the active product.

## Planned architecture
- Web client: responsive dashboard for server owners.
- Authentication: Discord OAuth2 authorization-code flow.
- API: authenticated server/configuration endpoints.
- Bot bridge: bot checks guild membership and permissions before any change.
- Storage: persistent database for user preferences, automation definitions, audit events, and plan entitlements.
- Security: never expose the bot token in browser code; validate guild permissions server-side; require confirmation for destructive actions.

## First dashboard milestones
1. Discord OAuth2 sign-in and guild selection.
2. Read-only server overview and audit.
3. Preview configuration changes.
4. Explicitly confirmed channel/role/permission actions.
5. Automation builder with event, condition, and action blocks.

No OAuth client secret, bot token, or other credentials belong in this repository.
