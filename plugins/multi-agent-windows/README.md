# Multi-Agent Windows (TUI plugin)

A TUI-only OpenCode plugin that renders a live dashboard of every **agent
window** in the current session. Each specialist launched through the
`subagent` tool owns a child session; this plugin lists those child sessions in
one panel.

## What it shows

| Column | Meaning |
| ------ | ------- |
| role | the agent id that produced the window (`planner`, `worker`, …) |
| status | `running` or `idle`, from `session.status` |
| model | `provider/model` used by that child session |
| tokens | input + output tokens spent so far |
| output | the newest assistant text the agent produced |

## Use

| Action | How |
| ------ | --- |
| Open the dashboard | `/agent-windows` (or the command palette → "Open multi-agent windows") |
| Move the selection | `up` / `down` |
| Jump into the selected window | `enter` |
| Toggle fullscreen | `f` |
| Close | `esc` |

The footer also shows `agents <running>/<total>` while a session has children.
The dashboard refreshes once per second while it is open.

## Files

- `src/tui.tsx` — the plugin (slot, keymap layer, panel, footer status)
- `test/smoke.tsx` — Bun smoke test with a mock TUI context
- `package.json` — exports `./tui`, peers `@opentui/core`, `@opentui/solid`, `solid-js`
- `tsconfig.json` — JSX configured for `@opentui/solid`

## Development

```bash
# from this directory
bun install        # or npm install
bun test/smoke.tsx
```

The test mounts the panel with `testRender`, asserts the rendered frame contains
the agent roles, the `running` state and the latest output, then checks that
`enter` navigates to the selected child session and that the panel claim is
re-registered exactly once per refresh.

## Registration

Register the plugin in OpenCode's CLI config (`~/.config/opencode/cli.json`):

```json
{
  "plugins": [{ "package": "/absolute/path/to/multi-agent-codegen/plugins/multi-agent-windows" }]
}
```

`cli.json` is CLI-only configuration; TUI plugins live here so they keep working
against a remote server. Reload the TUI (`/reload`) or restart it after editing.
