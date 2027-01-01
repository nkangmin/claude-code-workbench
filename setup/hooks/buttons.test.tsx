import { expect, test } from 'claude-code/testing'

test('six buttons; pressing one runs its mode command', async ($, on) => {
  const ran: string[] = []
  on('command.run', (_, e) => {
    ran.push(e.command)
    return { text: '' }
  })
  const ui = await $.ui.mount({ plugin: 'workbench', surface: 'desktop', component: 'AbovePrompt', props: { hasSurvey: false } })
  for (const key of ['default', 'coding', 'document', 'data', 'research', 'design']) await ui.press({ key })
  expect(ran).toEqual(['mode-default', 'coding', 'document', 'data', 'research', 'design'])
  await ui.unmount()
})

test('at session start the button for <config>/mode is marked', async ($, on) => {
  on('env.get', () => ({ value: '/cfg' }))
  on('fs.read', () => ({ value: 'data\n' }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  await $.session.start({ cwd: '/cfg' } as never)
  const ui = await $.ui.mount({ plugin: 'workbench', surface: 'desktop', component: 'AbovePrompt', props: { hasSurvey: false } })
  expect(lit(await ui.drawn())).toEqual(['Data'])
  await ui.unmount()
})

const DESKTOP = { plugin: 'workbench', surface: 'desktop', component: 'AbovePrompt', props: { hasSurvey: false } } as const
// the labels drawn as the selected segment
const lit = (tree: unknown) => {
  const found: string[] = []
  const walk = (node: any) => {
    if (Array.isArray(node)) return node.forEach(walk)
    if (!node || typeof node !== 'object') return
    // the pill carries a tint (alpha 33) of its mode's color
    if (/^#[0-9a-f]{6}33$/.test(node.props?.backgroundColor ?? '')) found.push(JSON.stringify(node).match(/Default|Coding|Document|Data|Research|Design/)![0])
    Object.values(node).forEach(walk)
  }
  walk(tree)
  return found
}
const icons = (tree: unknown) => JSON.stringify(tree).split('"Svg"').length - 1

test('before any message or session event, six icons draw and Default is selected', async ($, on) => {
  const ui = await $.ui.mount(DESKTOP)
  const tree = await ui.drawn()
  expect(icons(tree)).toBe(6)
  expect(lit(tree)).toEqual(['Default'])
  await ui.unmount()
})

// the icons drawn inside a Button, so that a click on the icon counts too
const pressable = (tree: unknown) => {
  let count = 0
  const walk = (node: any, inside: boolean) => {
    if (Array.isArray(node)) return node.forEach(n => walk(n, inside))
    if (!node || typeof node !== 'object') return
    if (node.type === 'Svg' && inside) count++
    Object.values(node).forEach(n => walk(n, inside || node.type === 'Button'))
  }
  walk(tree, false)
  return count
}

test('before 2.1.337 the icon stands beside its button', async ($, on) => {
  on('session.version', () => ({ value: { version: '2.1.332' } }))
  const ui = await $.ui.mount(DESKTOP as any)
  const tree = await ui.drawn()
  expect(icons(tree)).toBe(6)
  expect(pressable(tree)).toBe(0)
  await ui.unmount()
})

test('from 2.1.337 a click on the icon presses its button', async ($, on) => {
  // tests cannot read the engine's own version; an engine older than 2.1.337 fails here, it refuses an icon in a button
  on('session.version', () => ({ value: { version: '2.1.358' } }))
  const ui = await $.ui.mount(DESKTOP as any)
  const tree = await ui.drawn()
  expect(icons(tree)).toBe(6)
  expect(pressable(tree)).toBe(6)
  await ui.unmount()
})

test('a press moves the selection at once', async ($, on) => {
  on('command.run', () => ({ text: '' }))
  const ui = await $.ui.mount(DESKTOP)
  await ui.press({ key: 'research' })
  expect(lit(await ui.drawn())).toEqual(['Research'])
  await ui.unmount()
})

test('a mode command that fails puts the selection back', async ($, on) => {
  on('command.run', () => {
    throw new Error('no such command')
  })
  on('ui.toast', () => ({ value: undefined }) as never)
  const ui = await $.ui.mount(DESKTOP)
  await ui.press({ key: 'data' })
  expect(lit(await ui.drawn())).toEqual(['Default'])
  await ui.unmount()
})

const ITEMS = [
  { id: 'p@mk', name: 'Plug', kind: 'plugin', action_type: 'cli_remove', action: 'remove', description: '설명 A', icon_svg: '<svg xmlns="http://www.w3.org/2000/svg"/>', icon_badge: 'P', color: '#22d3ee' },
  { id: 'gh', name: 'GitHub', kind: 'connector', action_type: 'open_url', url: 'https://claude.ai/settings/connectors', description: '설명 B', icon_svg: '', icon_badge: 'G' },
  { id: 'syn', name: 'Synced', kind: 'mcp', action_type: 'slash_cmd', command: '/mcp', description: '설명 C', icon_badge: 'S' },
  { id: 'bad', name: 'Evil', kind: 'plugin', action_type: 'open_url', url: 'https://claude.ai.evil.com/', description: '설명 D', icon_badge: 'E' },
]

// Stands for the engine: the file, the CLI and the commands. Loads the panel once.
async function setup($: any, on: any, reply = { exitCode: 0, stdout: '{"ok":true}' }, connected = ['gh'], language = 'ko') {
  on('tool.call', () => {
    const out = JSON.stringify({ servers: connected.map(name => ({ id: 'u1', name, kind: 'connector', status: 'connected' })) })
    return { result: out, text: out } as never
  })
  const world = { items: [...ITEMS], runs: [] as string[][], commands: [] as string[] }
  on('env.get', () => ({ value: '/cfg' }))
  on('fs.read', (_: any, e: any) => {
    if (String(e.path).endsWith('lang.json')) return { value: JSON.stringify({ lang: language }) }
    if (!String(e.path).endsWith('default-remaining.json')) throw new Error('none')
    return { value: JSON.stringify({ version: 1, items: world.items }) }
  })
  on('process.run', (_: any, e: any) => {
    world.runs.push([...e.argv])
    if (e.argv[2] === 'remove-item' && reply.exitCode === 0) world.items = world.items.filter(i => i.id !== e.argv[4])
    return { value: { stderr: '', isStdoutTruncated: false, isStderrTruncated: false, ...reply } }
  })
  on('command.run', (_: any, e: any) => {
    world.commands.push(e.command)
    return { text: '' }
  })
  on('session.start', (_: any, e: any) => ({ cwd: e.cwd }))
  await $.session.start({ cwd: '/cfg' } as never)
  return world
}
const text = async (ui: { drawn: () => Promise<unknown> }) => JSON.stringify(await ui.drawn())

test('the panel lists the items, on desktop and terminal', async ($, on) => {
  await setup($, on)
  for (const surface of ['desktop', 'terminal'] as const) {
    const ui = await $.ui.mount({ ...DESKTOP, surface })
    const drawn = await text(ui)
    for (const s of ['직접 해제', 'Plug', '설명 A', '플러그인', 'GitHub ↗', '직접 끄기', '제거 확인', '닫기']) expect(drawn).toContain(s)
    const links = await ui.findAll({ type: 'Link' })
    expect(links.length).toBe(1)
    expect(drawn.includes('evil.com')).toBe(false)
    expect(drawn.includes('새로고침')).toBe(false)
    await ui.unmount()
  }
})

test('remove needs a second press and passes the id as argv', async ($, on) => {
  const world = await setup($, on)
  const ui = await $.ui.mount(DESKTOP)
  await ui.press({ key: 'act:plugin:p@mk' })
  expect(world.runs.length).toBe(0)
  expect(await text(ui)).toContain('확인: 제거')
  await ui.press({ key: 'act:plugin:p@mk' })
  expect(world.runs[0]?.slice(2)).toEqual(['remove-item', 'plugin', 'p@mk', '--lang', 'ko', '--connectors-json', JSON.stringify([{ id: 'u1', name: 'gh' }])])
  expect(await text(ui)).not.toContain('설명 A')
  await ui.unmount()
})

test('a failed removal keeps the card and shows the problem', async ($, on) => {
  await setup($, on, { exitCode: 1, stdout: '{"ok":false,"problem":"잠김"}' })
  const ui = await $.ui.mount(DESKTOP)
  await ui.press({ key: 'act:plugin:p@mk' })
  await ui.press({ key: 'act:plugin:p@mk' })
  const drawn = await text(ui)
  expect(drawn).toContain('실패: 잠김')
  expect(drawn).toContain('설명 A')
  await ui.unmount()
})

test('a check keeps a row that is still there and drops one that is gone', async ($, on) => {
  const world = await setup($, on)
  const ui = await $.ui.mount(DESKTOP)
  await ui.press({ key: 'open:mcp:syn' })
  expect(world.commands).toEqual(['mcp'])
  await ui.press({ key: 'done:links' })
  expect(await text(ui)).toContain('아직 남아 있습니다')
  world.items = world.items.filter(i => i.id !== 'gh')
  await ui.press({ key: 'done:mcp:syn' })
  expect((await text(ui)).includes('GitHub')).toBe(false)
  expect(await text(ui)).toContain('Synced')
  expect(world.runs.map(r => r[2])).toEqual(['scan-remaining', 'scan-remaining'])
  await ui.unmount()
})

test('stored English gives English text, and a Korean message does not change it', async ($, on) => {
  on('prompt.submit', (_: any, e: any) => ({ text: e.text }) as never)
  const world = await setup($, on, undefined, undefined, 'en')
  await $.prompt.submit({ text: '안녕' } as never)
  const ui = await $.ui.mount(DESKTOP)
  const drawn = await text(ui)
  for (const s of ['Turn these off yourself', 'Check removal', 'Close', 'Plugin']) expect(drawn).toContain(s)
  await ui.press({ key: 'done:links' })
  expect(world.runs[0]).toContain('en')
  await ui.unmount()
})

test('close hides the panel until Default is pressed again', async ($, on) => {
  await setup($, on)
  const ui = await $.ui.mount(DESKTOP)
  await ui.press({ key: 'close' })
  expect((await text(ui)).includes('직접 해제')).toBe(false)
  await ui.press({ key: 'default' })
  expect(await text(ui)).toContain('직접 해제')
  await ui.unmount()
})

test('the file is drawn as it is, whatever the app reports', async ($, on) => {
  await setup($, on, undefined, [])
  const ui = await $.ui.mount(DESKTOP)
  const drawn = await text(ui)
  expect(drawn).toContain('설명 A')
  expect(drawn).toContain('GitHub')
  await ui.unmount()
})

const bar = (bodyColumns: number) => ({ ...DESKTOP, props: { hasSurvey: false, bodyColumns } }) as const

async function state($: any, on: any, files: Record<string, unknown>) {
  on('env.get', () => ({ value: '/cfg' }))
  on('fs.read', (_: any, e: any) => {
    const name = String(e.path).split(/[\\/]/).pop() as string
    if (!(name in files)) throw new Error('none')
    const value = files[name]
    return { value: typeof value === 'string' ? value : JSON.stringify(value) }
  })
  on('session.start', (_: any, e: any) => ({ cwd: e.cwd }))
  await $.session.start({ cwd: '/cfg' } as never)
}

test('nothing is written beside the buttons: no task, sign-in notice or pending count', async ($, on) => {
  const toasts: string[] = []
  on('ui.toast', (_, e) => {
    toasts.push(JSON.stringify(e))
    return { value: undefined } as never
  })
  await state($, on, {
    mode: 'data',
    'active-task.json': { mode: 'data', path: ['Analysis', 'Trends'] },
    'auth.json': { loggedIn: false, daysLeft: 5, checkedAt: Date.now() / 1000 },
    'default-remaining.json': { items: ITEMS },
  })
  const ui = await $.ui.mount(bar(160))
  await ui.press({ key: 'close' })
  const drawn = await text(ui)
  for (const s of ['Analysis', '로그인', '인증', '해제 대기']) expect(drawn.includes(s)).toBe(false)
  expect(toasts.length).toBe(0)
  await ui.unmount()
})

test('the buttons speak the stored language, and English when there is no translation', async ($, on) => {
  await state($, on, { 'lang.json': { lang: 'ja' } })
  const ui = await $.ui.mount(DESKTOP)
  for (const s of ['標準', 'コード', '文書', 'データ', '調査', 'デザイン']) expect(await text(ui)).toContain(s)
  await ui.unmount()
})

test('a language without a translation gets English buttons', async ($, on) => {
  await state($, on, { 'lang.json': { lang: 'sw' } })
  const ui = await $.ui.mount(DESKTOP)
  expect(await text(ui)).toContain('Coding')
  await ui.unmount()
})

test('installed as a plugin, a press falls back to the command with the plugin name', async ($, on) => {
  const ran: string[] = []
  on('command.run', (_, e) => {
    ran.push(e.command)
    if (!e.command.startsWith('workbench:')) throw new Error('unknown command')
    return { text: '' }
  })
  const ui = await $.ui.mount(DESKTOP)
  await ui.press({ key: 'data' })
  expect(ran).toEqual(['data', 'workbench:data'])
  expect(lit(await ui.drawn())).toEqual(['Data'])
  await ui.unmount()
})

test('a large context offers compaction; pressing it compacts', async ($, on) => {
  let compacted = 0
  on('session.usage', () => ({ value: { startedAt: 0, context: { tokens: 120000, window: 200000 } } }) as any)
  on('session.compact', () => {
    compacted++
    return { skip: 'test' } as any
  })
  on('env.get', () => ({ value: '/nowhere' }))
  on('turn.complete', () => ({ text: '' }))
  await $.turn.complete({ answer: '' } as any)
  const ui = await $.ui.mount(DESKTOP as any)
  await ui.press({ key: 'compact' })
  expect(compacted).toBe(1)
})
