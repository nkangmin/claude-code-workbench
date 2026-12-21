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
