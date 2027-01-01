---
name: toggle
description: Turn skills, plugins or connectors on or off by name
argument-hint: "[off|on|list|undo] [names]"
---
`T` is `toggle.py` in this skill's folder (`python3`; Windows `py`). Answer in the user's language, in plain words.

- SERVERS: every X of the `mcp__X__` tools in this session, comma-separated, deferred ones too. BUILTIN: names of the listed skills that come with Claude. Pass what you have; never make up a name.
- See or choose: `T list --servers SERVERS --builtin BUILTIN`. Show what is on, what is off and who turned it off, and `unused`: not used in the last 30 days on this computer.
- Off or on: `T off NAME... --servers SERVERS` or `T on NAME...`. Run it when the user named the items. For "turn off what I don't need", show at most 8 from `unused` and ask which.
- Exit 2 changed nothing: `choices` means ask which one is meant; then pass `skill:NAME`, `plugin:NAME` or `connector:NAME`.
- Back: `T undo` reverses the last change.

Report what changed, then `user_steps` word for word. Be exact about connectors: the tools are hidden from Claude on this computer, while the account stays connected until the user disconnects it in the app. Never say it was disconnected. Skills and connectors change from the next request on; plugins need a new session or `/reload-plugins`.
