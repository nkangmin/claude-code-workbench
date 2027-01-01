declare module 'claude-code' {
  interface PluginState {
    'workbench': {
      mode: string
      lang: string
      written: string
      compact: { ask: number; later: number }
      panel: {
        items: RemainingItem[]
        closed: boolean
        armed: string
        busy: string
        error: { key: string; text: string } | null
      }
    }
  }
}
export type Mode = string
export type RemainingItem = {
  id: string
  name: string
  kind: 'plugin' | 'mcp' | 'skill' | 'connector'
  action_type: 'cli_remove' | 'open_url' | 'slash_cmd'
  action?: 'remove' | 'disable'
  url?: string
  command?: string
  description?: string
  icon_svg?: string
  icon_badge?: string
  color?: string
}
