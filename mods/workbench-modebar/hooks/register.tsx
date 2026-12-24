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
  return `<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="-3 -3 22 22">${glow}<g fill="none" stroke="${lit ? color : DIM}" stroke-width="1.600" stroke-linecap="round" stroke-linejoin="round"${lit ? ' filter="url(#g)"' : ''}>${shapes}</g></svg>`
}

// system gray with alpha reads on a light and a dark window
const TRACK = '#8e8e931f'
const SELECTED = '#8e8e9359'
const CLEAR = '#00000000'

type Lang = 'ko' | 'en'

const TEXT = {
  ko: {
    title: '직접 해제가 필요한 항목', close: '닫기', check: '제거 확인', checking: '확인 중…',
    still: '아직 남아 있습니다.', open: '직접 끄기', off: '끄기', remove: '제거', confirm: '확인', working: '처리 중…',
    failed: '실패',
    notRun: (s: string) => `/${s} 를 실행하지 못했습니다. 입력창에 직접 입력해 주세요.`,
    type: (c: string) => `/${c} 를 입력창에 직접 입력해 주세요.`,
    kinds: { plugin: '플러그인', mcp: 'MCP', skill: '스킬', connector: '커넥터' },
  },
  en: {
    title: 'Turn these off yourself', close: 'Close', check: 'Check removal', checking: 'Checking…',
    still: 'Still there.', open: 'Open settings', off: 'Turn off', remove: 'Remove', confirm: 'Confirm', working: 'Working…',
    failed: 'Failed',
    notRun: (s: string) => `Could not run /${s}. Type it in the input box.`,
    type: (c: string) => `Type /${c} in the input box.`,
    kinds: { plugin: 'Plugin', mcp: 'MCP', skill: 'Skill', connector: 'Connector' },
  },
}

// '' when the text says nothing about the language: a slash command, a tag, a number.
function languageOf(text: string): Lang | '' {
  const words = text.replace(/<([\w-]+)[^>]*>[\s\S]*?<\/\1>/g, ' ').replace(/```[\s\S]*?```/g, ' ').trim()
  if (!words || words.startsWith('/')) return ''
  if (/[가-힣]/.test(words)) return 'ko'
  return /[A-Za-z]{2}/.test(words) ? 'en' : ''
}

// the language of the first message of the session; '' until one says
const lang = atom({ plugin: 'workbench-modebar', key: 'lang' } as const, '')
// the language the descriptions were last rewritten in, so that happens once
const written = atom({ plugin: 'workbench-modebar', key: 'written' } as const, '')

const tr = async ($: any) => TEXT[((await read($, lang)) || 'ko') as Lang]

const active = atom({ plugin: 'workbench-modebar', key: 'mode' } as const, 'default')

const panel = atom({ plugin: 'workbench-modebar', key: 'panel' } as const, {
  items: [] as RemainingItem[],
  closed: false,
  armed: '',
  busy: '',
  error: null as { key: string; text: string } | null,
})

// on very wide bands the button group stops stretching
const GROUP_COLUMNS = 132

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
      i => i && typeof i.id === 'string' && typeof i.name === 'string' && Object.hasOwn(TEXT.ko.kinds, i.kind),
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
    const result = await $.process.run([python, script, ...args, '--lang', (await read($, lang)) || 'ko', ...(await connectorArgs($))], {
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
  const t = await tr($)
  await update($, panel, p => ({
    ...p,
    busy: '',
    // a check that leaves its row says so
    error: problem
      ? { key, text: `${t.failed}: ${problem.slice(0, 200)}` }
      : args[0] === 'scan-remaining' && p.items.some(i => `${i.kind}:${i.id}` === key || (key === 'links' && i.action_type === 'open_url'))
        ? { key, text: t.still }
        : null,
  }))
}

// Sets the language from the session's first message, then has descriptions in the other one rewritten.
async function syncLanguage($: any) {
  if (!(await read($, lang))) {
    try {
      const rows = await $.session.messages()
      const found = Array.isArray(rows)
        ? rows.filter((m: any) => m.role === 'user').map((m: any) => languageOf(String(m.text))).find(Boolean)
        : undefined
      if (found) await update($, lang, () => found)
    } catch {
      // no transcript to read yet
    }
  }
  const now = await read($, lang)
  const items = (await read($, panel)).items
  if (!now || !items.length || (await read($, written)) === now) return
  const korean = items.some(i => /[가-힣]/.test(i.description ?? ''))
  await update($, written, () => now)
  if (korean !== (now === 'ko')) await runCli($, '', ['scan-remaining'])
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
  await loadItems($)
  await syncLanguage($)
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    await refresh($)
    return next(e)
  })

  on('prompt.submit', async ($, e, next) => {
    const found = e.command ? '' : languageOf(String(e.text))
    if (found && !(await read($, lang))) await update($, lang, () => found)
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
    const t = TEXT[((await read($, lang)) || 'ko') as Lang]
    const columns: number = e.props.bodyColumns ?? 0
    const { Box, Button, Text, Link, Svg } = $.ui.resolve(e) as any

    // Light the pressed button at once; turn.complete re-reads the mode file.
    const press = async (id: string, skill: string) => {
      const before = await read($, active)
      await update($, active, () => id)
      if (id === 'default') await reopen($)
      try {
        await $.command.run({ command: skill })
      } catch {
        await update($, active, () => before)
        $.ui.toast(t.notRun(skill))
      }
    }

    const action = (item: RemainingItem, key: string) => {
      if (item.action_type === 'cli_remove') {
        const verb = item.action === 'disable' ? t.off : t.remove
        const armed = view.armed === key
        return (
          <Button
            key={`act:${key}`}
            label={view.busy === key ? t.working : armed ? `${t.confirm}: ${verb}` : verb}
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
      return (
        <Box flexDirection="row" gap="sm">
          {item.action_type === 'slash_cmd' && command ? (
            <Button
              key={`open:${key}`}
              label={t.open}
              onPress={async () => {
                try {
                  await $.command.run({ command })
                } catch {
                  $.ui.toast(t.type(command))
                }
              }}
            />
          ) : null}
          <Button
            key={`done:${key}`}
            label={view.busy === key ? t.checking : t.check}
            onPress={() => runCli($, key, ['scan-remaining'])}
          />
        </Box>
      )
    }

    const row = (item: RemainingItem) => {
      const key = `${item.kind}:${item.id}`
      return (
        <Box key={key} flexDirection="row" alignItems="center" gap="md" paddingY={0}>
          <Box flexDirection="column" flexGrow={1} flexShrink={1} minWidth={0}>
            <Box flexDirection="row" alignItems="center" gap="sm">
              <Text weight="semibold">{item.name}</Text>
              <Text size="caption" dimColor>{t.kinds[item.kind]}</Text>
            </Box>
            <Text size="footnote" dimColor wrap="truncate-end">{String(item.description ?? '').replace(/\s+/g, ' ')}</Text>
            {view.error?.key === key ? <Text size="footnote" color="error">{view.error.text}</Text> : null}
          </Box>
          {action(item, key)}
        </Box>
      )
    }

    const pageUrl = (item: RemainingItem) =>
      item.action_type === 'open_url' && typeof item.url === 'string' && /^https:\/\/claude\.ai\/\S*$/.test(item.url) ? item.url : ''
    const linked = view.items.filter(i => pageUrl(i))
    // no maxWidth here: on very wide bands the group gets a fixed width instead of stretching
    const groupSize = columns > GROUP_COLUMNS + 50 ? { width: GROUP_COLUMNS } : { flexGrow: 1 }
    const bar = (
      <Box flexDirection="row" alignItems="center" gap="sm" width="100%">
        <Box flexDirection="row" alignItems="center" flexShrink={0} borderStyle="round" borderColor={CLEAR} backgroundColor={TRACK} {...groupSize}>
          {MODES.map(([id, label, skill, color, shapes]) => {
            const lit = id === mode
            // the terminal draws its own buttons
            if (e.surface === 'terminal')
              return <Button key={id} label={label} variant={lit ? 'primary' : undefined} onPress={() => press(id, skill)} />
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
                    borderStyle="round"
                    borderColor={CLEAR}
                    backgroundColor={lit ? SELECTED : undefined}
                  >
                    <Svg source={icon(shapes, color, lit)} alt={lit ? `${label} (current)` : label} width={16} height={16} />
                    <Text weight={lit ? 'semibold' : 'regular'} dimColor={!lit} wrap="truncate-end">{label}</Text>
                  </Box>
                </Button>
              </Box>
            )
          })}
        </Box>
      </Box>
    )
    if (view.closed || view.items.length === 0) return bar

    return (
      <Box flexDirection="column" gap="sm">
        {bar}
        <Box flexDirection="column" borderStyle="round" borderColor={SELECTED} paddingX={2} paddingY={1} gap="md">
          <Box flexDirection="row" alignItems="center" gap="sm">
            <Text weight="semibold">{t.title}</Text>
            <Text dimColor tabular>{String(view.items.length)}</Text>
            <Box flexGrow={1} />
            <Button key="close" label={t.close} onPress={() => update($, panel, p => ({ ...p, closed: true, armed: '' }))} />
          </Box>
          {view.error?.key === '' ? <Text color="error">{view.error.text}</Text> : null}
          {linked.length > 0 ? (
            <Box flexDirection="row" flexWrap="wrap" alignItems="center" gap="md">
              {linked.map(item => (
                <Link key={`link:${item.kind}:${item.id}`} href={pageUrl(item)} label={`${item.name} ↗`} />
              ))}
              <Button key="done:links" label={view.busy === 'links' ? t.checking : t.check} onPress={() => runCli($, 'links', ['scan-remaining'])} />
            </Box>
          ) : null}
          {view.error?.key === 'links' ? <Text size="footnote" color="error">{view.error.text}</Text> : null}
          {view.items.filter(i => !pageUrl(i)).map(row)}
        </Box>
      </Box>
    )
  })
}
