import { atom, read, update } from 'claude-code'
import type { Register } from 'claude-code'

// id, label, skill that switches to it
const MODES = [
  ['default', 'Default', 'mode-default'],
  ['coding', 'Coding', 'coding'],
  ['document', 'Document', 'document'],
  ['data', 'Data', 'data'],
  ['research', 'Research', 'research'],
] as const

const active = atom({ plugin: 'workbench-modebar', key: 'mode' } as const, 'default')

// Reads <config>/mode; a missing file or unknown value is the default mode.
async function refresh($: any) {
  const home = (await $.env.get('HOME')) ?? (await $.env.get('USERPROFILE'))
  const dir = (await $.env.get('CLAUDE_CONFIG_DIR')) ?? `${home}/.claude`
  let mode = 'default'
  try {
    const text = String(await $.fs.read(`${dir}/mode`))
    const first = text.replace(/^\uFEFF/, '').split('\n')[0].trim().toLowerCase()
    if (MODES.some(m => m[0] === first)) mode = first
  } catch {
    // no mode file
  }
  await update($, active, () => mode)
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

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    if (e.props.hasSurvey) return next(e)
    const mode = await read($, active)
    const { Box, Button } = $.ui.resolve(e)

    return (
      <Box gap="sm">
        {MODES.map(([id, label, skill]) => (
          <Button
            key={id}
            label={id === mode ? `● ${label}` : label}
            onPress={async () => {
              try {
                await $.command.run({ command: skill })
              } catch {
                $.ui.toast(`/${skill} 를 실행하지 못했습니다. 입력창에 직접 입력해 주세요.`)
              }
            }}
          />
        ))}
      </Box>
    )
  })
}
