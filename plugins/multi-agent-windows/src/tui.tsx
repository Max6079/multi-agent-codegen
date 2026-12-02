import { Plugin } from "@opencode/plugin/tui"
import { createSignal } from "solid-js"

/**
 * Multi-Agent Windows
 *
 * Renders a live dashboard of every agent window that belongs to the current
 * session. Each agent launched through the `subagent` tool owns a child
 * session, and this plugin lists those child sessions as windows:
 *
 *   role      the agent id that produced the window (planner, worker, ...)
 *   status    running | idle
 *   model     provider/model of the agent run
 *   output    the latest text the agent produced
 *
 * Open it with `/agent-windows`, move with the arrow keys, press Enter to jump
 * into the selected agent window (its own session transcript).
 */

const PANEL_NAME = "multi-agent.windows"
const VERSION = "1.0.0"

type Row = {
  id: string
  role: string
  title: string
  running: boolean
  model: string
  tokens: number
  preview: string
}

function color(context: any, path: string, fallback?: any) {
  let node: any = context?.theme
  for (const key of path.split(".")) {
    if (node === undefined || node === null) return fallback
    node = node[key]
  }
  return node ?? fallback
}

function partsText(list: any): string {
  if (!Array.isArray(list)) return ""
  return list
    .filter((part: any) => part && part.type === "text" && typeof part.text === "string")
    .map((part: any) => part.text)
    .join(" ")
    .replace(/\s+/g, " ")
    .trim()
}

function messageText(message: any): string {
  if (!message) return ""
  // Assistant messages keep their parts in `content`; older shapes used
  // `parts`, and user messages carry a plain `text`.
  const text = partsText(message.content) || partsText(message.parts)
  if (text) return text
  return typeof message.text === "string" ? message.text.replace(/\s+/g, " ").trim() : ""
}

function preview(context: any, sessionID: string): string {
  let messages: any[] = []
  try {
    messages = context.data.session.message.list(sessionID) ?? []
  } catch {
    return ""
  }
  // Prefer the newest assistant output; fall back to any message with text.
  for (const message of messages) {
    if (message?.type !== "assistant") continue
    const text = messageText(message)
    if (text) return text
  }
  for (let index = messages.length - 1; index >= 0; index--) {
    const text = messageText(messages[index])
    if (text) return text
  }
  return ""
}

function rootID(context: any, sessionID: string): string | undefined {
  if (!sessionID) return undefined
  try {
    return context.data.session.root(sessionID)
  } catch {
    return sessionID
  }
}

function agentRows(context: any, sessionID: string): Row[] {
  const root = rootID(context, sessionID)
  if (!root) return []
  let sessions: any[] = []
  try {
    sessions = context.data.session.list() ?? []
  } catch {
    return []
  }
  return sessions
    .filter((session: any) => session.parentID === root)
    .map((session: any) => ({
      id: session.id,
      role: session.agent ?? "agent",
      title: session.title ?? "",
      running: context.data.session.status(session.id) === "running",
      model: session.model ? `${session.model.providerID}/${session.model.id}` : "",
      tokens: session.tokens ? (session.tokens.input ?? 0) + (session.tokens.output ?? 0) : 0,
      preview: preview(context, session.id),
    }))
}

function currentSession(context: any): string | undefined {
  try {
    const route = context.ui.router.current()
    return route?.type === "session" ? route.sessionID : undefined
  } catch {
    return undefined
  }
}

function truncate(value: string, limit: number): string {
  if (!value) return ""
  return value.length > limit ? `${value.slice(0, limit - 1)}…` : value
}

function AgentWindows(props: {
  context: any
  panel: any
  selected: () => number
  setSelected: (value: number) => void
  tick: () => number
}) {
  const context = props.context
  const panel = props.panel
  const sessionID = currentSession(context) ?? panel.sessionID

  context.keymap.layer(() => ({
    mode: "global",
    priority: 20,
    commands: [
      {
        id: "multi-agent-windows.previous",
        title: "Previous agent window",
        bind: "up",
        enabled: () => context.ui.panel.current()?.name === PANEL_NAME,
        run: () => props.setSelected(Math.max(0, props.selected() - 1)),
      },
      {
        id: "multi-agent-windows.next",
        title: "Next agent window",
        bind: "down",
        enabled: () => context.ui.panel.current()?.name === PANEL_NAME,
        run: () => props.setSelected(props.selected() + 1),
      },
      {
        id: "multi-agent-windows.focus",
        title: "Open agent window",
        bind: "return",
        enabled: () => context.ui.panel.current()?.name === PANEL_NAME,
        run: () => {
          const rows = agentRows(context, sessionID)
          if (rows.length === 0) return
          const index = Math.min(props.selected(), rows.length - 1)
          context.ui.router.navigate({ type: "session", sessionID: rows[index].id })
        },
      },
      {
        id: "multi-agent-windows.fullscreen",
        title: "Toggle fullscreen dashboard",
        bind: "f",
        enabled: () => context.ui.panel.current()?.name === PANEL_NAME,
        run: () => panel.toggleFullscreen(),
      },
    ],
  }))

  const base = color(context, "text.base")
  const muted = color(context, "text.muted")
  const faint = color(context, "text.faint")
  const success = color(context, "text.feedback.success.base")
  const warning = color(context, "text.feedback.warning.base")

  return (
    <box flexDirection="column" gap={1} paddingLeft={1} paddingRight={1}>
      <box flexDirection="row" justifyContent="space-between">
        <text fg={base} bold>
          Multi-Agent Windows
        </text>
        <text fg={muted}>
          {(() => {
            props.tick()
            const rows = agentRows(context, sessionID)
            const running = rows.filter((row: Row) => row.running).length
            return `${running} running · ${rows.length} total`
          })()}
        </text>
      </box>

      {(() => {
        props.tick()
        const rows = agentRows(context, sessionID)
        if (rows.length === 0) {
          return (
            <text fg={muted}>
              No agent windows yet. Run /multi_agent_codegen/generate "…" to start the pipeline.
            </text>
          )
        }
        const selected = Math.min(props.selected(), rows.length - 1)
        return rows.map((row: Row, index: number) => (
          <box flexDirection="column">
            <box flexDirection="row" gap={1}>
              <text fg={index === selected ? base : muted}>{index === selected ? "▶" : " "}</text>
              <text fg={row.running ? success : muted} bold>
                {row.role}
              </text>
              <text fg={row.running ? success : faint}>{row.running ? "running" : "idle"}</text>
              <text fg={faint}>{row.model}</text>
              <text fg={faint}>{row.tokens > 0 ? `${row.tokens} tok` : ""}</text>
            </box>
            <text fg={faint} marginLeft={2}>
              {truncate(row.preview || row.title || "waiting for output…", 200)}
            </text>
          </box>
        ))
      })()}

      <text fg={warning}>↑↓ select · enter open window · f fullscreen · esc close</text>
    </box>
  )
}

export default Plugin.define({
  id: "multi-agent-windows.cli",
  setup(context) {
    const [tick, setTick] = createSignal(0)
    const [selected, setSelected] = createSignal(0)
    let timer: any
    let refreshing = false
    let signature = ""

    const registerPanel = () =>
      context.ui.slot({
        append: "session.panel",
        render: (panel: any) =>
          panel.name === PANEL_NAME ? (
            <AgentWindows
              context={context}
              panel={panel}
              selected={selected}
              setSelected={setSelected}
              tick={tick}
            />
          ) : null,
      })

    let unregisterPanel = registerPanel()

    const refresh = async () => {
      if (refreshing) return
      refreshing = true
      try {
        const route = context.ui.router.current()
        const sessionID = route.type === "session" ? route.sessionID : undefined
        if (!sessionID) return
        const root = rootID(context, sessionID)
        if (!root) return
        await context.data.session.sync(root)
        const children = (context.data.session.list() ?? []).filter((session: any) => session.parentID === root)
        for (const child of children) {
          await context.data.session.sync(child.id)
          await context.data.session.message.sync(child.id)
        }
        const rows = agentRows(context, sessionID)
        if (selected() > rows.length - 1) setSelected(Math.max(0, rows.length - 1))
        setTick((value) => value + 1)

        // Re-mount the contribution when the data changed. This keeps the
        // dashboard live even when the host compiles the plugin without
        // fine-grained JSX reactivity.
        const next = rows
          .map((row: Row) => `${row.id}:${row.running ? "run" : "idle"}:${row.tokens}:${row.preview.length}`)
          .join("|")
        if (next !== signature) {
          signature = next
          unregisterPanel()
          unregisterPanel = registerPanel()
        }
      } catch {
        // transient sync failures are ignored, the next tick retries
      } finally {
        refreshing = false
      }
    }

    timer = setInterval(() => {
      const panel = context.ui.panel.current()
      if (!panel || panel.name !== PANEL_NAME) return
      void refresh()
    }, 1000)

    const unregisterFooter = context.ui.slot({
      append: "prompt.footer.status",
      render: (input: any) => {
        const rows = input?.sessionID ? agentRows(context, input.sessionID) : []
        if (rows.length === 0) return <text fg={color(context, "text.faint")} />
        const running = rows.filter((row: Row) => row.running).length
        return <text fg={color(context, "text.faint")}>{`agents ${running}/${rows.length}`}</text>
      },
    })

    context.keymap.layer(() => ({
      mode: "global",
      commands: [
        {
          id: "multi-agent-windows.open",
          title: "Open multi-agent windows",
          description: "Show a live dashboard of every agent window in this session",
          group: "Multi-agent",
          palette: true,
          slash: { name: "agent-windows" },
          run: () => {
            const opened = context.ui.panel.open(PANEL_NAME, { presentation: "fullscreen" })
            if (!opened) {
              context.ui.toast.show({
                message: "Open a session to see its agent windows",
                variant: "warning",
              })
              return
            }
            void refresh()
          },
        },
      ],
    }))

    // One-time confirmation that the dashboard is installed, so a broken
    // registration is visible immediately instead of silently missing.
    try {
      const [notice, updateNotice] = context.storage.store("multi-agent-windows.notice", {
        initial: { version: "" },
      })
      if (notice.version !== VERSION) {
        context.ui.toast.show({
          title: "Multi-agent windows",
          message: "Dashboard ready - run /agent-windows to watch every agent",
          variant: "success",
          duration: 6000,
        })
        void updateNotice((draft: any) => {
          draft.version = VERSION
        })
      }
    } catch {
      // storage is optional; the dashboard works without the notice
    }

    return () => {
      clearInterval(timer)
      unregisterPanel()
      unregisterFooter()
    }
  },
})
