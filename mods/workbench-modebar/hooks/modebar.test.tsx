import { expect, test } from 'claude-code/testing'

test('five buttons; pressing one runs its mode command', async ($, on) => {
  const ran: string[] = []
  on('command.run', (_, e) => {
    ran.push(e.command)
    return { text: '' }
  })
  const ui = await $.ui.mount({ plugin: 'workbench-modebar', surface: 'desktop', component: 'AbovePrompt', props: { hasSurvey: false } })
  for (const key of ['default', 'coding', 'document', 'data', 'research']) await ui.press({ key })
  expect(ran).toEqual(['mode-default', 'coding', 'document', 'data', 'research'])
  await ui.unmount()
})

test('at session start the button for <config>/mode is marked', async ($, on) => {
  on('env.get', () => ({ value: '/cfg' }))
  on('fs.read', () => ({ value: 'data\n' }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  await $.session.start({ cwd: '/cfg' } as never)
  const ui = await $.ui.mount({ plugin: 'workbench-modebar', surface: 'desktop', component: 'AbovePrompt', props: { hasSurvey: false } })
  expect(JSON.stringify(await ui.drawn())).toContain('● Data')
  await ui.unmount()
})
