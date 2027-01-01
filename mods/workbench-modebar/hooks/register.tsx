import { atom, read, update } from 'claude-code'
import type { Register } from 'claude-code'
import type { RemainingItem } from '../types'

// id, English label (TEXT has the other languages), skill that switches to it, glow color, icon shapes (16x16, stroked)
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

// The buttons and the panel in the languages of workbench_lang.py; any other language gets English.
// `modes`: the six button words in the order of MODES, "_" stands for a space.
const TEXT: Record<string, any> = {
  en: {
    modes: 'Default Coding Document Data Research Design',
    title: 'Turn these off yourself', close: 'Close', check: 'Check removal', checking: 'Checking…', still: 'Still there.',
    open: 'Open settings', off: 'Turn off', remove: 'Remove', confirm: 'Confirm', working: 'Working…',
    failed: 'Failed', notRun: 'Could not run /%s. Type it in the input box.', type: 'Type /%s in the input box.',
    kinds: { plugin: 'Plugin', mcp: 'MCP', skill: 'Skill', connector: 'Connector' },
  },
  ko: {
    modes: '기본 코딩 문서 데이터 리서치 디자인',
    title: '직접 해제가 필요한 항목', close: '닫기', check: '제거 확인', checking: '확인 중…', still: '아직 남아 있습니다.',
    open: '직접 끄기', off: '끄기', remove: '제거', confirm: '확인', working: '처리 중…',
    failed: '실패', notRun: '/%s 를 실행하지 못했습니다. 입력창에 직접 입력해 주세요.', type: '/%s 를 입력창에 직접 입력해 주세요.',
    kinds: { plugin: '플러그인', mcp: 'MCP', skill: '스킬', connector: '커넥터' },
  },
  ja: {
    modes: '標準 コード 文書 データ 調査 デザイン',
    title: 'ご自身でオフにする項目', close: '閉じる', check: '削除を確認', checking: '確認中…', still: 'まだ残っています。',
    open: '設定を開く', off: 'オフにする', remove: '削除', confirm: '確認', working: '処理中…',
    failed: '失敗', notRun: '/%s を実行できませんでした。入力欄に直接入力してください。', type: '入力欄に /%s と入力してください。',
    kinds: { plugin: 'プラグイン', mcp: 'MCP', skill: 'スキル', connector: 'コネクタ' },
  },
  zh: {
    modes: '默认 编程 文档 数据 调研 设计',
    title: '需要您自己关闭的项目', close: '关闭', check: '检查是否已移除', checking: '检查中…', still: '仍然存在。',
    open: '打开设置', off: '停用', remove: '移除', confirm: '确认', working: '处理中…',
    failed: '失败', notRun: '无法运行 /%s。请在输入框中直接输入。', type: '请在输入框中输入 /%s。',
    kinds: { plugin: '插件', mcp: 'MCP', skill: '技能', connector: '连接器' },
  },
  'zh-tw': {
    modes: '預設 程式 文件 資料 研究 設計',
    title: '需要您自行關閉的項目', close: '關閉', check: '檢查是否已移除', checking: '檢查中…', still: '仍然存在。',
    open: '開啟設定', off: '停用', remove: '移除', confirm: '確認', working: '處理中…',
    failed: '失敗', notRun: '無法執行 /%s。請在輸入框中直接輸入。', type: '請在輸入框中輸入 /%s。',
    kinds: { plugin: '外掛程式', mcp: 'MCP', skill: '技能', connector: '連接器' },
  },
  es: {
    modes: 'General Código Documentos Datos Investigación Diseño',
    title: 'Desactívalos tú mismo', close: 'Cerrar', check: 'Comprobar', checking: 'Comprobando…', still: 'Sigue ahí.',
    open: 'Abrir ajustes', off: 'Desactivar', remove: 'Quitar', confirm: 'Confirmar', working: 'Procesando…',
    failed: 'Error', notRun: 'No se pudo ejecutar /%s. Escríbelo en el cuadro de texto.', type: 'Escribe /%s en el cuadro de texto.',
    kinds: { plugin: 'Plugin', mcp: 'MCP', skill: 'Skill', connector: 'Conector' },
  },
  fr: {
    modes: 'Standard Code Documents Données Recherche Design',
    title: 'À désactiver vous-même', close: 'Fermer', check: 'Vérifier', checking: 'Vérification…', still: 'Toujours présent.',
    open: 'Ouvrir les réglages', off: 'Désactiver', remove: 'Retirer', confirm: 'Confirmer', working: 'En cours…',
    failed: 'Échec', notRun: 'Impossible de lancer /%s. Saisissez-le dans la zone de texte.', type: 'Saisissez /%s dans la zone de texte.',
    kinds: { plugin: 'Plugin', mcp: 'MCP', skill: 'Skill', connector: 'Connecteur' },
  },
  de: {
    modes: 'Standard Code Dokumente Daten Recherche Design',
    title: 'Bitte selbst ausschalten', close: 'Schließen', check: 'Entfernung prüfen', checking: 'Wird geprüft…', still: 'Noch vorhanden.',
    open: 'Einstellungen öffnen', off: 'Ausschalten', remove: 'Entfernen', confirm: 'Bestätigen', working: 'Läuft…',
    failed: 'Fehlgeschlagen', notRun: '/%s konnte nicht gestartet werden. Bitte ins Eingabefeld tippen.', type: 'Bitte /%s ins Eingabefeld tippen.',
    kinds: { plugin: 'Plugin', mcp: 'MCP', skill: 'Skill', connector: 'Konnektor' },
  },
  pt: {
    modes: 'Padrão Código Documentos Dados Pesquisa Design',
    title: 'Desative estes itens você mesmo', close: 'Fechar', check: 'Verificar remoção', checking: 'Verificando…', still: 'Ainda está lá.',
    open: 'Abrir configurações', off: 'Desativar', remove: 'Remover', confirm: 'Confirmar', working: 'Processando…',
    failed: 'Falhou', notRun: 'Não foi possível executar /%s. Digite na caixa de texto.', type: 'Digite /%s na caixa de texto.',
    kinds: { plugin: 'Plugin', mcp: 'MCP', skill: 'Skill', connector: 'Conector' },
  },
  ru: {
    modes: 'Обычный Код Документы Данные Поиск Дизайн',
    title: 'Отключите это сами', close: 'Закрыть', check: 'Проверить удаление', checking: 'Проверка…', still: 'Всё ещё на месте.',
    open: 'Открыть настройки', off: 'Отключить', remove: 'Удалить', confirm: 'Подтвердить', working: 'Выполняется…',
    failed: 'Ошибка', notRun: 'Не удалось выполнить /%s. Введите команду в поле ввода.', type: 'Введите /%s в поле ввода.',
    kinds: { plugin: 'Плагин', mcp: 'MCP', skill: 'Навык', connector: 'Коннектор' },
  },
  vi: {
    modes: 'Mặc_định Lập_trình Tài_liệu Dữ_liệu Nghiên_cứu Thiết_kế',
    title: 'Các mục bạn cần tự tắt', close: 'Đóng', check: 'Kiểm tra đã gỡ', checking: 'Đang kiểm tra…', still: 'Vẫn còn.',
    open: 'Mở cài đặt', off: 'Tắt', remove: 'Gỡ bỏ', confirm: 'Xác nhận', working: 'Đang xử lý…',
    failed: 'Thất bại', notRun: 'Không chạy được /%s. Hãy gõ vào ô nhập.', type: 'Hãy gõ /%s vào ô nhập.',
    kinds: { plugin: 'Plugin', mcp: 'MCP', skill: 'Kỹ năng', connector: 'Trình kết nối' },
  },
  id: {
    modes: 'Standar Kode Dokumen Data Riset Desain',
    title: 'Matikan sendiri item ini', close: 'Tutup', check: 'Periksa penghapusan', checking: 'Memeriksa…', still: 'Masih ada.',
    open: 'Buka setelan', off: 'Matikan', remove: 'Hapus', confirm: 'Konfirmasi', working: 'Memproses…',
    failed: 'Gagal', notRun: 'Tidak dapat menjalankan /%s. Ketik di kotak input.', type: 'Ketik /%s di kotak input.',
    kinds: { plugin: 'Plugin', mcp: 'MCP', skill: 'Skill', connector: 'Konektor' },
  },
}

const SCRIPTS: [string, RegExp][] = [
  ['ko', /[가-힣]/], ['ja', /[\u3040-\u30ff]/], ['zh', /[\u4e00-\u9fff]/], ['ru', /[\u0400-\u04ff]/],
]

// '' when the text says nothing about the language: a slash command, Latin letters, a number.
export function languageOf(text: string): string {
  const words = text.replace(/<([\w-]+)[^>]*>[\s\S]*?<\/\1>/g, ' ').replace(/```[\s\S]*?```/g, ' ').trim()
  if (!words || words.startsWith('/')) return ''
  return SCRIPTS.find(([, letters]) => letters.test(words))?.[0] ?? ''
}

// ko-KR, ko_KR.UTF-8 -> ko; zh-Hant-TW -> zh-tw; '' when it is no language code
export function tagOf(code: unknown): string {
  const text = String(code ?? '').trim().toLowerCase().replace(/_/g, '-')
  const main = /^([a-z]{2,3})(?=$|[-.@])/.exec(text)?.[1] ?? ''
  return main === 'zh' && /-(tw|hk|mo|hant)\b/.test(text) ? 'zh-tw' : main
}

// the language everything is drawn in; '' until something says (then English)
const lang = atom({ plugin: 'workbench-modebar', key: 'lang' } as const, '')
// the language the descriptions were last rewritten in, so that happens once
const written = atom({ plugin: 'workbench-modebar', key: 'written' } as const, '')

const textOf = (tag: string) => TEXT[tag] ?? TEXT.en
const tr = async ($: any) => textOf(await read($, lang))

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

// Where workbench's skills are: the config folder after install.py, else the folder of the installed plugin.
async function workbenchDir($: any): Promise<string> {
  const dir = await configDir($)
  try {
    const data = JSON.parse(String(await $.fs.read(`${dir}/plugins/installed_plugins.json`)))
    for (const [id, installs] of Object.entries(data.plugins ?? {}))
      if (id.startsWith('workbench@')) {
        const path = (installs as any[])?.find(i => typeof i?.installPath === 'string')?.installPath
        if (path) return path
      }
  } catch {
    // not installed as a plugin
  }
  return dir
}

// A plugin's commands carry its name; install.py's do not.
async function runCommand($: any, command: string) {
  try {
    await $.command.run({ command })
  } catch {
    await $.command.run({ command: `workbench:${command}` })
  }
}

// Reads <config>/workbench-state/default-remaining.json. The content is data only.
async function loadItems($: any) {
  const dir = await configDir($)
  let items: RemainingItem[] = []
  try {
    const text = String(await $.fs.read(`${dir}/workbench-state/default-remaining.json`))
    const data = JSON.parse(text.replace(/^\uFEFF/, ''))
    items = (data.items as any[]).filter(
      i => i && typeof i.id === 'string' && typeof i.name === 'string' && Object.hasOwn(TEXT.en.kinds, i.kind),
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
    const script = `${await workbenchDir($)}/skills/mode-default/mode_backup.py`
    const result = await $.process.run([python, script, ...args, '--lang', (await read($, lang)) || 'en', ...(await connectorArgs($))], {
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

// The language: what workbench stored (workbench-state/lang.json, written at session start), else the system's, else English.
// Descriptions written in another language are then written again.
async function syncLanguage($: any) {
  let found = ''
  try {
    found = tagOf(JSON.parse(String(await $.fs.read(`${await configDir($)}/workbench-state/lang.json`)).replace(/^\uFEFF/, '')).lang)
  } catch {
    // not stored yet
  }
  if (!found && !(await read($, lang))) {
    try {
      found = tagOf(Intl.DateTimeFormat().resolvedOptions().locale)
    } catch {
      // no locale to ask
    }
  }
  if (found) await update($, lang, () => found)
  const now = (await read($, lang)) || 'en'
  const items = (await read($, panel)).items
  if (!items.length || (await read($, written)) === now) return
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
    // only a fallback: the router stores the language of the first message, turn.complete reads it
    const found = e.command || (await read($, lang)) ? '' : languageOf(String(e.text))
    if (found) await update($, lang, () => found)
    return next(e)
  })

  on('turn.complete', async ($, e, next) => {
    await refresh($)
    return next(e)
  })

  // A typed /mode-default or /기본 brings a closed panel back.
  on('command.run', async ($, e, next) => {
    if (['mode-default', 'workbench:mode-default', '기본'].includes(e.command)) await reopen($)
    return next(e)
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    if (e.props.hasSurvey) return next(e)
    const mode = await read($, active)
    const view = await read($, panel)
    const t = textOf(await read($, lang))
    const names = t.modes.split(' ').map((w: string) => w.replace(/_/g, ' '))
    const columns: number = e.props.bodyColumns ?? 0
    const { Box, Button, Text, Link, Svg } = $.ui.resolve(e) as any

    // Light the pressed button at once; turn.complete re-reads the mode file.
    const press = async (id: string, skill: string) => {
      const before = await read($, active)
      await update($, active, () => id)
      if (id === 'default') await reopen($)
      try {
        await runCommand($, skill)
      } catch {
        await update($, active, () => before)
        $.ui.toast(t.notRun.replace('%s', skill))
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
                  $.ui.toast(t.type.replace('%s', command))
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
          {MODES.map(([id, english, skill, color, shapes], n) => {
            const lit = id === mode
            const label = names[n] ?? english
            // the terminal draws its own buttons
            if (e.surface === 'terminal')
              return <Button key={id} label={label} variant={lit ? 'primary' : undefined} onPress={() => press(id, skill)} />
            // The icon stands beside the button: some versions refuse anything but text inside one.
            return (
              <Box
                key={`cell:${id}`}
                flexDirection="row"
                alignItems="center"
                justifyContent="center"
                gap="xs"
                flexGrow={1}
                flexShrink={1}
                minWidth={11}
                paddingX={1}
                borderStyle="round"
                borderColor={CLEAR}
                backgroundColor={lit ? SELECTED : undefined}
              >
                <Svg source={icon(shapes, color, lit)} alt={lit ? `${label} ✓` : label} width={16} height={16} />
                <Button key={id} plain label={label} onPress={() => press(id, skill)}>
                  <Text weight={lit ? 'semibold' : 'regular'} dimColor={!lit} wrap="truncate-end">{label}</Text>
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
