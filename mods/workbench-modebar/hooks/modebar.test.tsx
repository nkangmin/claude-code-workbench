import { expect, test } from 'claude-code/testing'

test('six buttons; pressing one runs its mode command', async ($, on) => {
  const ran: string[] = []
  on('command.run', (_, e) => {
    ran.push(e.command)
    return { text: '' }
  })
  const ui = await $.ui.mount({ plugin: 'workbench-modebar', surface: 'desktop', component: 'AbovePrompt', props: { hasSurvey: false } })
  for (const key of ['default', 'coding', 'document', 'data', 'research', 'design']) await ui.press({ key })
  expect(ran).toEqual(['mode-default', 'coding', 'document', 'data', 'research', 'design'])
  await ui.unmount()
})

test('at session start the button for <config>/mode is marked', async ($, on) => {
  on('env.get', () => ({ value: '/cfg' }))
  on('fs.read', () => ({ value: 'data\n' }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  await $.session.start({ cwd: '/cfg' } as never)
  const ui = await $.ui.mount({ plugin: 'workbench-modebar', surface: 'desktop', component: 'AbovePrompt', props: { hasSurvey: false } })
  expect(glows(await ui.drawn())).toEqual(['#34d399'])
  await ui.unmount()
})

const DESKTOP = { plugin: 'workbench-modebar', surface: 'desktop', component: 'AbovePrompt', props: { hasSurvey: false } } as const
const svgs = (tree: unknown) => [...JSON.stringify(tree).matchAll(/<svg/g)].length
const glows = (tree: unknown) => [...JSON.stringify(tree).matchAll(/flood-color=\\?"(#[0-9a-f]{6})/g)].map(m => m[1])

test('before any message or session event, six icons draw with Default lit', async ($, on) => {
  const ui = await $.ui.mount(DESKTOP)
  const tree = await ui.drawn()
  expect(svgs(tree)).toBe(6)
  expect(glows(tree)).toEqual(['#cbd5e1'])
  await ui.unmount()
})

test('a press moves the glow at once', async ($, on) => {
  on('command.run', () => ({ text: '' }))
  const ui = await $.ui.mount(DESKTOP)
  await ui.press({ key: 'research' })
  expect(glows(await ui.drawn())).toEqual(['#a78bfa'])
  await ui.unmount()
})

test('Design lights in rose pink, and goes back if /design fails', async ($, on) => {
  let fail = false
  on('command.run', () => {
    if (fail) throw new Error('no such command')
    return { text: '' }
  })
  on('ui.toast', () => ({ value: undefined }) as never)
  const ui = await $.ui.mount(DESKTOP)
  await ui.press({ key: 'design' })
  expect(glows(await ui.drawn())).toEqual(['#ec4899'])
  await ui.press({ key: 'default' })
  fail = true
  await ui.press({ key: 'design' })
  expect(glows(await ui.drawn())).toEqual(['#cbd5e1'])
  await ui.unmount()
})

test('a mode command that fails puts the glow back', async ($, on) => {
  on('command.run', () => {
    throw new Error('no such command')
  })
  on('ui.toast', () => ({ value: undefined }) as never)
  const ui = await $.ui.mount(DESKTOP)
  await ui.press({ key: 'data' })
  expect(glows(await ui.drawn())).toEqual(['#cbd5e1'])
  await ui.unmount()
})

const ITEMS = [
  { id: 'p@mk', name: 'Plug', kind: 'plugin', action_type: 'cli_remove', action: 'remove', description: '설명 A', icon_svg: '<svg xmlns="http://www.w3.org/2000/svg"/>', icon_badge: 'P', color: '#22d3ee' },
  { id: 'gh', name: 'GitHub', kind: 'connector', action_type: 'open_url', url: 'https://claude.ai/settings/connectors', description: '설명 B', icon_svg: '', icon_badge: 'G' },
  { id: 'syn', name: 'Synced', kind: 'mcp', action_type: 'slash_cmd', command: '/mcp', description: '설명 C', icon_badge: 'S' },
  { id: 'bad', name: 'Evil', kind: 'plugin', action_type: 'open_url', url: 'https://claude.ai.evil.com/', description: '설명 D', icon_badge: 'E' },
]

// Stands for the engine: the file, the CLI and the commands. Loads the panel once.
async function setup($: any, on: any, reply = { exitCode: 0, stdout: '{"ok":true}' }, connected = ['gh']) {
  on('tool.call', () => {
    const out = JSON.stringify({ servers: connected.map(name => ({ id: 'u1', name, kind: 'connector', status: 'connected' })) })
    return { result: out, text: out } as never
  })
  const world = { items: [...ITEMS], runs: [] as string[][], commands: [] as string[] }
  on('env.get', () => ({ value: '/cfg' }))
  on('fs.read', (_: any, e: any) => {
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
    for (const s of ['(4개)', 'Plug', '설명 A', '플러그인', '커넥터', '직접 끄기 ↗', '완료 확인 ✓', '제거', '닫기 ✕']) expect(drawn).toContain(s)
    const links = await ui.findAll({ type: 'Link' })
    expect(links.length).toBe(1)
    expect(drawn.includes('evil.com')).toBe(false)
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
  expect(await text(ui)).toContain('(3개)')
  await ui.unmount()
})

test('a failed removal keeps the card and shows the problem', async ($, on) => {
  await setup($, on, { exitCode: 1, stdout: '{"ok":false,"problem":"잠김"}' })
  const ui = await $.ui.mount(DESKTOP)
  await ui.press({ key: 'act:plugin:p@mk' })
  await ui.press({ key: 'act:plugin:p@mk' })
  const drawn = await text(ui)
  expect(drawn).toContain('실패: 잠김')
  expect(drawn).toContain('(4개)')
  await ui.unmount()
})

test('done and refresh scan again; slash_cmd runs /mcp; no items hides the panel', async ($, on) => {
  const world = await setup($, on)
  const ui = await $.ui.mount(DESKTOP)
  await ui.press({ key: 'open:mcp:syn' })
  expect(world.commands).toEqual(['mcp'])
  await ui.press({ key: 'done:connector:gh' })
  world.items = []
  await ui.press({ key: 'refresh' })
  expect(world.runs.map(r => r[2])).toEqual(['scan-remaining', 'scan-remaining'])
  expect((await text(ui)).includes('직접 해제')).toBe(false)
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
  expect(drawn).toContain('(4개)')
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

test('a wide bar shows the task; a narrower one hides it first', async ($, on) => {
  await state($, on, { mode: 'data', 'active-task.json': { mode: 'data', path: ['Analysis', 'Trends'] } })
  const wide = await $.ui.mount(bar(160))
  expect(await text(wide)).toContain('Analysis > Trends')
  expect((await text(wide)).includes('인증')).toBe(false)
  expect(svgs(await wide.drawn())).toBe(6)
  await wide.unmount()
  const narrow = await $.ui.mount(bar(100))
  expect((await text(narrow)).includes('Analysis > Trends')).toBe(false)
  expect((await text(narrow)).includes('↻')).toBe(true)
  await narrow.unmount()
})

test('a sign-in that ends soon is shown; an old result is not', async ($, on) => {
  const files: Record<string, unknown> = { 'auth.json': { loggedIn: true, daysLeft: 5, checkedAt: Date.now() / 1000 } }
  await state($, on, files)
  const ui = await $.ui.mount(bar(160))
  expect(await text(ui)).toContain('인증 D-5')
  files['auth.json'] = { loggedIn: false, daysLeft: null, checkedAt: 0 }
  await ui.press({ key: 'reload' })
  const drawn = await text(ui)
  expect(drawn.includes('인증 D-5') || drawn.includes('로그인 필요')).toBe(false)
  await ui.unmount()
})

test('the badge reopens a closed panel', async ($, on) => {
  await setup($, on)
  const ui = await $.ui.mount(bar(160))
  await ui.press({ key: 'close' })
  expect((await text(ui)).includes('직접 해제')).toBe(false)
  expect(await text(ui)).toContain('해제 대기 4')
  await ui.press({ key: 'remaining' })
  expect(await text(ui)).toContain('직접 해제')
  await ui.unmount()
})
