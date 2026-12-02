// Smoke test for the multi-agent-windows TUI plugin.
// Run with: bun test/smoke.tsx
import { testRender } from "@opentui/solid"
import plugin from "../src/tui.tsx"

const sessions = [
  {
    id: "ses_root",
    agent: "multi-agent-orchestrator",
    title: "Build a REST API",
    model: { id: "nvidia/nemotron-3.5-bolt-e4b", providerID: "nvidia" },
    tokens: { input: 100, output: 50 },
  },
  {
    id: "ses_plan",
    parentID: "ses_root",
    agent: "planner",
    title: "Decompose task",
    model: { id: "nvidia/nemotron-3-ultra-550b-a55b", providerID: "nvidia" },
    tokens: { input: 1200, output: 340 },
  },
  {
    id: "ses_worker",
    parentID: "ses_root",
    agent: "worker",
    title: "Implement models",
    model: { id: "nvidia/nemotron-3.5-bolt-e4b", providerID: "nvidia" },
    tokens: { input: 900, output: 120 },
  },
]

const messages: Record<string, any[]> = {
  ses_plan: [
    {
      id: "msg_plan",
      type: "assistant",
      agent: "planner",
      content: [{ type: "text", text: "Plan ready with 4 subtasks" }],
    },
  ],
  ses_worker: [
    {
      id: "msg_worker",
      type: "assistant",
      agent: "worker",
      content: [
        { type: "reasoning", text: "Thinking about the models module" },
        { type: "text", text: "Created src/models.py and src/services.py" },
      ],
    },
  ],
}

let claims: any[] = []
let layers: any[] = []
let opened: string | undefined
let navigated: any
let toasts: any[] = []

const context: any = {
  options: {},
  location: { directory: "C:\\Users\\Gaurav" },
  app: { version: "2.2.1", channel: "dev" },
  renderer: {},
  client: {},
  theme: {
    text: {
      base: "#ffffff",
      muted: "#888888",
      faint: "#555555",
      feedback: { success: { base: "#00ff00" }, warning: { base: "#ffaa00" } },
    },
    background: { base: "#000000" },
    border: { base: "#333333" },
  },
  themeMode: "dark",
  markdown: { registerCodeBlockRenderer: () => () => {} },
  attention: { notify: async () => ({ ok: false }) },
  data: {
    on: () => () => {},
    listen: () => () => {},
    session: {
      list: () => sessions,
      get: (id: string) => sessions.find((session) => session.id === id),
      root: (id: string) => (id === "ses_root" ? id : "ses_root"),
      family: () => sessions.map((session) => session.id),
      cost: () => 0,
      status: (id: string) => (id === "ses_worker" ? "running" : "idle"),
      sync: async () => {},
      invalidate: () => {},
      pending: { list: () => [], sync: async () => {}, invalidate: () => {} },
      message: {
        list: (id: string) => messages[id] ?? [],
        get: () => undefined,
        sync: async () => {},
        invalidate: () => {},
      },
      permission: { list: () => [], sync: async () => {}, invalidate: () => {} },
    },
  },
  ui: {
    slot: (claim: any) => {
      claims.push(claim)
      return () => {
        claims = claims.filter((entry) => entry !== claim)
      }
    },
    panel: {
      open: (name: string) => {
        opened = name
        return true
      },
      close: () => {
        opened = undefined
      },
      current: () => (opened ? { name: opened, sessionID: "ses_root" } : undefined),
    },
    router: {
      register: () => () => {},
      navigate: (destination: any) => {
        navigated = destination
      },
      current: () => ({ type: "session", sessionID: "ses_root" }),
    },
    tabs: {
      enabled: () => true,
      list: () => [],
      open: () => true,
      focus: () => true,
      move: () => true,
      close: () => true,
    },
    model: { current: () => undefined, variant: { list: () => [], set: () => false } },
    toast: {
      show: (options: any) => {
        toasts.push(options)
      },
    },
    dialog: {
      show: () => {},
      set: () => {},
      clear: () => {},
      alert: async () => {},
      confirm: async () => undefined,
      prompt: async () => undefined,
      select: async () => undefined,
    },
    format: { path: (value: string) => value },
  },
  keymap: {
    layer: (factory: any) => {
      layers.push(factory())
    },
    dispatch: () => {},
    shortcuts: () => [],
    commands: () => [],
    pending: () => [],
    active: () => [],
    mode: { current: () => "base", push: () => () => {} },
  },
  storage: {
    store: () => [{}, async () => {}],
    memory: () => [{}, () => {}],
  },
}

const cleanup = await plugin.setup(context)

const panelClaim = claims.find((claim) => claim.append === "session.panel")
if (!panelClaim) throw new Error("panel claim missing")

const panelInput = {
  name: "multi-agent.windows",
  sessionID: "ses_root",
  width: 80,
  presentation: "fullscreen",
  focused: true,
  focus: () => {},
  close: () => {},
  toggleFullscreen: () => {},
}

const setup = await testRender(() => panelClaim.render(panelInput), { width: 120, height: 40 })
await setup.renderOnce()
const frame = setup.captureCharFrame()
console.log("panel render ok")
for (const expected of ["planner", "worker", "running", "Created src/models.py"]) {
  if (!frame.includes(expected)) {
    console.error(frame)
    throw new Error(`dashboard frame is missing ${JSON.stringify(expected)}`)
  }
}
console.log("dashboard frame ok")

const wrongName = await testRender(
  () => panelClaim.render({ ...panelInput, name: "other.panel", presentation: "panel", focused: false }),
  { width: 120, height: 40 },
)
console.log("non matching panel render ok")

const footerClaim = claims.find((claim) => claim.append === "prompt.footer.status")
const footerSetup = await testRender(
  () => footerClaim.render({ sessionID: "ses_root", mode: "normal", showDetails: false }),
  { width: 120, height: 10 },
)
console.log("footer render ok")

const commands = layers.flatMap((layer) => layer.commands ?? [])
let failed = false

try {
  const openCommand = commands.find((command: any) => command.id === "multi-agent-windows.open")
  if (!openCommand) throw new Error("open command missing")
  openCommand.run()
  console.log("panel opened:", opened)
  if (opened !== "multi-agent.windows") throw new Error("panel did not open")

  const next = commands.find((command: any) => command.id === "multi-agent-windows.next")
  next?.run()
  const focusRow = commands.find((command: any) => command.id === "multi-agent-windows.focus")
  focusRow?.run()
  console.log("navigated to:", JSON.stringify(navigated))
  // Rows are [planner, worker]; `next` moves the selection to the second row.
  if (!navigated || navigated.type !== "session" || navigated.sessionID !== "ses_worker")
    throw new Error("agent window navigation failed")

  await new Promise((resolve) => setTimeout(resolve, 1200))
  console.log("claims after refresh:", claims.length)
  if (claims.length !== 2) throw new Error("panel/footer claims were not re-registered exactly once")
  console.log("smoke test passed")
} catch (error) {
  failed = true
  console.error(error)
} finally {
  await setup.dispose()
  await wrongName.dispose()
  await footerSetup.dispose()
  await cleanup?.()
  process.exit(failed ? 1 : 0)
}
