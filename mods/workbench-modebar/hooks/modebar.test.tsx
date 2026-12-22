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
