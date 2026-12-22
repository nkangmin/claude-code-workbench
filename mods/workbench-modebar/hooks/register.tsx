import { atom, read, update } from 'claude-code'
import type { Register } from 'claude-code'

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
    const { Box, Button, Text, Svg } = $.ui.resolve(e) as any

    // Light the pressed button at once; turn.complete re-reads the mode file.
    const press = async (id: string, skill: string) => {
      const before = await read($, active)
      await update($, active, () => id)
      try {
        await $.command.run({ command: skill })
      } catch {
        await update($, active, () => before)
        $.ui.toast(`/${skill} 를 실행하지 못했습니다. 입력창에 직접 입력해 주세요.`)
      }
    }

    return (
      <Box gap="sm">
        {MODES.map(([id, label, skill, color, shapes]) => {
          const lit = id === mode
          // the terminal has no Svg: a text button with a mark
          if (e.surface === 'terminal')
            return <Button key={id} label={lit ? `● ${label}` : label} onPress={() => press(id, skill)} />
          return (
            <Button key={id} plain label={label} onPress={() => press(id, skill)}>
              <Box
                flexDirection="row"
                alignItems="center"
                gap="xs"
                paddingX={1}
                borderStyle="round"
                borderColor={lit ? color : DIM}
                borderDimColor={!lit}
                backgroundColor={lit ? `${color}26` : undefined}
              >
                <Svg source={icon(shapes, color, lit)} alt={lit ? `${label} (current)` : label} width={22} height={22} />
                <Text bold={lit} dimColor={!lit}>{label}</Text>
              </Box>
            </Button>
          )
        })}
      </Box>
    )
  })
}
