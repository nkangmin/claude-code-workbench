import { atom, read, update } from 'claude-code'
import type { Register } from 'claude-code'
import type { RemainingItem } from '../types'

// id, label, skill that switches to it, glow color, icon shapes (16x16, stroked)
const MODES = [
  ['default', 'Default', 'mode-default', '#cbd5e1',
    '<circle cx="8" cy="8" r="6"/><circle cx="8" cy="8" r="2"/>'],
  ['coding', 'Coding', 'coding', '#22d3ee',
    '<path d="M5 4 1.5 8 5 12M11 4l3.500 4-3.500 4M9.200 3 6.800 13"/>'],
  ['document', 'Document', 'document', '#fbbf24',
    '<path d="M3.500 1.500h6l3 3v10h-9zM9.500 1.500v3h3M5.500 8h5M5.500 11h5"/>'],
  ['data', 'Data', 'data', '#34d399',
    '<path d="M1.500 14.500h13M4 12V8M8 12V2.500M12 12V5.500"/>'],
  ['research', 'Research', 'research', '#a78bfa',
    '<circle cx="6.800" cy="6.800" r="4.800"/><path d="m10.400 10.400 4 4"/>'],
  // pen nib
  ['design', 'Design', 'design', '#ec4899',
    '<path d="M8 1.500 12.500 8 10.500 12h-5l-2-4zM8 1.500v5M5.500 14.500h5"/><circle cx="8" cy="8" r="1.500"/>'],
] as const

const DIM = '#8b8f98'

// The viewBox is wider than the icon so the glow is not clipped.
function icon(shapes: string, color: string, lit: boolean) {
  const glow = lit
    ? `<filter id="g" x="-100%" y="-100%" width="300%" height="300%"><feDropShadow dx="0" dy="0" stdDeviation="1.600" flood-color="${color}"/></filter>`
    : ''
  return `<svg xmlns="http://www.w3.org/2000/svg" width="22" height="22" viewBox="-3 -3 22 22">${glow}<g fill="none" stroke="${lit ? color : DIM}" stroke-width="1.600" stroke-linecap="round" stroke-linejoin="round"${lit ? ' filter="url(#g)"' : ''}>${shapes}</g></svg>`
}

const active = atom({ plugin: 'workbench-modebar', key: 'mode' } as const, 'default')

const panel = atom({ plugin: 'workbench-modebar', key: 'panel' } as const, {
  items: [] as RemainingItem[],
  closed: false,
  armed: '',
  busy: '',
  error: null as { key: string; text: string } | null,
})

// live indicators beside the buttons, read from state files other parts of the kit write
const util = atom({ plugin: 'workbench-modebar', key: 'util' } as const, { task: '', auth: '' })

// bodyColumns below these hide the breadcrumb first, then the other indicators
const GROUP_COLUMNS = 132
const TASK_COLUMNS = 130
const SLOT_COLUMNS = 96
const DAY = 86400000

const KINDS = { plugin: '플러그인', mcp: 'MCP', skill: '스킬', connector: '커넥터' } as const

async function configDir($: any) {
  const home = (await $.env.get('HOME')) ?? (await $.env.get('USERPROFILE'))
  return (await $.env.get('CLAUDE_CONFIG_DIR')) ?? `${home}/.claude`
}

// Reads <config>/workbench-state/default-remaining.json. The content is data only.
async function loadItems($: any) {
  const dir = await configDir($)
  let items: RemainingItem[] = []
  try {
    const text = String(await $.fs.read(`${dir}/workbench-state/default-remaining.json`))
    const data = JSON.parse(text.replace(/^\uFEFF/, ''))
    items = (data.items as any[]).filter(
      i => i && typeof i.id === 'string' && typeof i.name === 'string' && Object.hasOwn(KINDS, i.kind),
    )
  } catch {
    // no file, or not the expected JSON
  }
  await update($, panel, p => ({ ...p, items }))
}

const reopen = ($: any) => update($, panel, p => ({ ...p, closed: false }))

// A rescan writes only the connectors it is given: the ones the app has connected now.
async function connectorArgs($: any): Promise<string[]> {
  try {
    const result = await $.tool.call({ tool: 'mcp__ccd_connectors__session_connectors_status' })
    const on = (JSON.parse(String(result?.text)).servers as any[])
      .filter(s => s?.kind === 'connector' && s.status === 'connected')
      .map(s => ({ id: s.id, name: s.name }))
    return ['--connectors-json', JSON.stringify(on)]
  } catch {
    return [] // no app to ask
  }
}

// Runs mode_backup.py with an argv array (no shell), then re-reads the file.
// `key` names the card an error belongs to; '' is the panel itself.
async function runCli($: any, key: string, args: string[]) {
  if ((await read($, panel)).busy) return
  await update($, panel, p => ({ ...p, busy: key || '*', armed: '', error: null }))
  let problem = ''
  try {
    const python = (await $.env.get('OS')) === 'Windows_NT' ? 'python' : 'python3'
    const script = `${await configDir($)}/skills/mode-default/mode_backup.py`
    const result = await $.process.run([python, script, ...args, '--lang', 'ko', ...(await connectorArgs($))], {
      timeoutMs: 180000,
      env: { PYTHONUTF8: '1' },
    })
    let out: any
    try {
      out = JSON.parse(result.stdout)
    } catch {
      // scan-remaining need not print JSON
    }
    if (result.exitCode !== 0 || out?.ok === false)
      problem = String(out?.problem || out?.error || result.stderr.trim().split('\n').pop() || `exit ${result.exitCode}`)
  } catch (error) {
    problem = String((error as Error)?.message ?? error)
  }
  await loadItems($)
  await update($, panel, p => ({
    ...p,
    busy: '',
    error: problem ? { key, text: `실패: ${problem.slice(0, 200)}` } : null,
  }))
}

async function readState($: any, name: string): Promise<any> {
  try {
    const text = String(await $.fs.read(`${await configDir($)}/workbench-state/${name}`))
    return JSON.parse(text.replace(/^\uFEFF/, ''))
  } catch {
    return undefined
  }
}

// Empty while the sign-in is healthy or unknown. A result older than a day is not trusted.
async function authBadge($: any) {
  const auth = await readState($, 'auth.json')
  if (!auth || !(Date.now() - auth.checkedAt * 1000 < DAY)) return ''
  if (auth.loggedIn === false) return '로그인 필요'
  return typeof auth.daysLeft === 'number' && auth.daysLeft <= 7 ? `인증 D-${Math.max(0, auth.daysLeft)}` : ''
}

async function loadUtil($: any, mode: string) {
  const active = mode === 'default' ? undefined : await readState($, 'active-task.json')
  const path = active?.mode === mode && Array.isArray(active.path) ? active.path : []
  const task = path.filter((s: unknown) => typeof s === 'string').slice(0, 2).join(' > ').replace(/\s+/g, ' ').slice(0, 60)
  const auth = await authBadge($)
  await update($, util, () => ({ task, auth }))
}

// Reads <config>/mode; a missing file or unknown value is the default mode.
async function refresh($: any) {
  const dir = await configDir($)
  let mode = 'default'
  try {
    const text = String(await $.fs.read(`${dir}/mode`))
    const first = text.replace(/^\uFEFF/, '').split('\n')[0].trim().toLowerCase()
    if (MODES.some(m => m[0] === first)) mode = first
  } catch {
    // no mode file
  }
  await update($, active, () => mode)
  await loadUtil($, mode)
  await loadItems($)
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    await refresh($)
    return next(e)
  })

  on('turn.complete', async ($, e, next) => {
    await refresh($)
    return next(e)
  })

  // A typed /mode-default or /기본 brings a closed panel back.
  on('command.run', async ($, e, next) => {
    if (e.command === 'mode-default' || e.command === '기본') await reopen($)
    return next(e)
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    if (e.props.hasSurvey) return next(e)
    const mode = await read($, active)
    const view = await read($, panel)
    const state = await read($, util)
    const columns: number = e.props.bodyColumns ?? 0
    const { Box, Button, Text, Svg, Link } = $.ui.resolve(e) as any

    // Light the pressed button at once; turn.complete re-reads the mode file.
    const press = async (id: string, skill: string) => {
      const before = await read($, active)
      await update($, active, () => id)
      if (id === 'default') await reopen($)
      try {
        await $.command.run({ command: skill })
      } catch {
        await update($, active, () => before)
        $.ui.toast(`/${skill} 를 실행하지 못했습니다. 입력창에 직접 입력해 주세요.`)
      }
    }

    const action = (item: RemainingItem, key: string) => {
      if (item.action_type === 'cli_remove') {
        const verb = item.action === 'disable' ? '끄기' : '제거'
        const armed = view.armed === key
        return (
          <Button
            key={`act:${key}`}
            label={view.busy === key ? '처리 중…' : armed ? `확인: ${verb}` : verb}
            onPress={async () => {
              // an id that looks like an option is never passed to the CLI
              if (item.id.startsWith('-')) return
              if ((await read($, panel)).armed !== key)
                return void (await update($, panel, p => ({ ...p, armed: key })))
              await runCli($, key, ['remove-item', item.kind, item.id])
            }}
          />
        )
      }
      const command = item.command === '/mcp' || item.command === '/plugin' ? item.command.slice(1) : ''
      const url = typeof item.url === 'string' && /^https:\/\/claude\.ai\/\S*$/.test(item.url) ? item.url : ''
      return (
        <Box flexDirection="row" gap="sm">
          {item.action_type === 'open_url' && url ? <Link href={url} label="직접 끄기 ↗" /> : null}
          {item.action_type === 'slash_cmd' && command ? (
            <Button
              key={`open:${key}`}
              label="직접 끄기 ↗"
              onPress={async () => {
                try {
                  await $.command.run({ command })
                } catch {
                  $.ui.toast(`/${command} 를 입력창에 직접 입력해 주세요.`)
                }
              }}
            />
          ) : null}
          <Button
            key={`done:${key}`}
            label={view.busy === key ? '확인 중…' : '완료 확인 ✓'}
            onPress={() => runCli($, key, ['scan-remaining'])}
          />
        </Box>
      )
    }

    const card = (item: RemainingItem) => {
      const key = `${item.kind}:${item.id}`
      const svg = item.icon_svg
      const drawable = e.surface !== 'terminal' && typeof svg === 'string' && svg.startsWith('<svg') && svg.length <= 131072
      const color = /^#[0-9a-fA-F]{6}$/.test(item.color ?? '') ? item.color : undefined
      return (
        <Box key={key} flexDirection="column">
          <Box flexDirection="row" alignItems="center" gap="sm">
            {drawable ? (
              <Svg source={svg} alt={String(item.icon_badge ?? item.kind)} width={18} height={18} />
            ) : (
              <Text>{String(item.icon_badge ?? '•')}</Text>
            )}
            <Text color={color}>{`[${KINDS[item.kind]}]`}</Text>
            <Text bold>{item.name}</Text>
            <Box flexGrow={1} />
            {action(item, key)}
          </Box>
          <Text dimColor wrap="truncate-end">{String(item.description ?? '').replace(/\s+/g, ' ')}</Text>
          {view.error?.key === key ? <Text color="error">{view.error.text}</Text> : null}
        </Box>
      )
    }

    const wide = columns >= SLOT_COLUMNS
    const task = columns >= TASK_COLUMNS ? state.task : ''
    // no maxWidth here: on very wide bands the group gets a fixed width instead of stretching
    const groupSize = columns > GROUP_COLUMNS + 50 ? { width: GROUP_COLUMNS } : { flexGrow: 1 }
    const bar = (
      <Box flexDirection="row" alignItems="center" gap="sm" width="100%">
        <Box flexDirection="row" alignItems="center" gap="sm" flexShrink={0} {...groupSize}>
          {MODES.map(([id, label, skill, color, shapes]) => {
            const lit = id === mode
            // the terminal has no Svg: a text button with a mark
            if (e.surface === 'terminal')
              return <Button key={id} label={lit ? `● ${label}` : label} onPress={() => press(id, skill)} />
            return (
              <Box key={`cell:${id}`} flexDirection="column" alignItems="stretch" flexGrow={1} flexShrink={1} minWidth={11}>
                <Button key={id} plain label={label} onPress={() => press(id, skill)}>
                  <Box
                    flexDirection="row"
                    alignItems="center"
                    justifyContent="center"
                    gap="xs"
                    width="100%"
                    paddingX={1}
                    paddingY={0.25}
                    borderStyle="round"
                    borderColor={lit ? color : DIM}
                    borderDimColor={!lit}
                    backgroundColor={lit ? `${color}33` : undefined}
                  >
                    <Svg source={icon(shapes, color, lit)} alt={lit ? `${label} (current)` : label} width={24} height={24} />
                    <Text size="heading" bold={lit} dimColor={!lit} wrap="truncate-end">{label}</Text>
                  </Box>
                </Button>
              </Box>
            )
          })}
        </Box>
        <Box flexDirection="row" alignItems="center" justifyContent="flex-end" gap="sm" flexGrow={1} flexShrink={1} minWidth={0} overflow="hidden">
          {wide ? <Text dimColor>│</Text> : null}
          {task ? (
            <Box flexShrink={1} minWidth={0}>
              <Text dimColor wrap="truncate-end">{task}</Text>
            </Box>
          ) : null}
          {view.items.length > 0 ? (
            <Button key="remaining" label={`해제 대기 ${view.items.length}`} onPress={() => reopen($)} />
          ) : null}
          {state.auth ? <Text color="warning">{state.auth}</Text> : null}
          {wide ? <Button key="reload" plain label="↻" onPress={() => refresh($)} /> : null}
        </Box>
      </Box>
    )
    if (view.closed || view.items.length === 0) return bar

    return (
      <Box flexDirection="column" gap="sm">
        {bar}
        <Box flexDirection="column" borderStyle="round" borderDimColor paddingX={1} gap="sm">
          <Box flexDirection="row" gap="sm">
            <Text bold>{`직접 해제/삭제가 필요한 항목 (${view.items.length}개)`}</Text>
            <Box flexGrow={1} />
            <Button key="refresh" label="모두 새로고침 ↻" onPress={() => runCli($, '', ['scan-remaining'])} />
            <Button key="close" label="닫기 ✕" onPress={() => update($, panel, p => ({ ...p, closed: true, armed: '' }))} />
          </Box>
          {view.error?.key === '' ? <Text color="error">{view.error.text}</Text> : null}
          {view.items.map(card)}
        </Box>
      </Box>
    )
  })
}
