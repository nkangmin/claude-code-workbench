import { atom, read, update } from 'claude-code'
import type { Register } from 'claude-code'
import type { RemainingItem } from '../types'

// id, English label (TEXT has the other languages), skill that switches to it, tile color, pill color, glyph (24x24, white)
// The pill color is the tile color at a lightness that keeps 3:1 on both a light and a dark window.
const MODES = [
  ['default', 'Default', 'mode-default', '#64748b', '#7c8aa0',
    '<circle cx="12" cy="12" r="6.500"/><circle cx="12" cy="12" r="3.400"/><circle cx="12" cy="12" r="0.700" fill="#fff"/>'],
  ['coding', 'Coding', 'coding', '#2563eb', '#3b82f6',
    '<path d="M8 8.500 4.500 12 8 15.500M16 8.500 19.500 12 16 15.500M13.600 6.500 10.400 17.500"/>'],
  ['document', 'Document', 'document', '#c2570c', '#dd6b1a',
    '<path d="M13.500 5.500H8.200A1.400 1.400 0 0 0 6.800 6.900V17.100A1.400 1.400 0 0 0 8.200 18.500H15.800A1.400 1.400 0 0 0 17.200 17.100V9.200zM13.500 5.500V9.200H17.200M9.600 12.700H14.400M9.600 15.400H14.400"/>'],
  ['data', 'Data', 'data', '#15803d', '#1f9d55',
    '<path d="M6 18.300H18"/><path d="M8.100 15V11.800M12 15V6.700M15.900 15V9.400" stroke-width="2.600"/>'],
  ['research', 'Research', 'research', '#7c3aed', '#8b5cf6',
    '<circle cx="11" cy="11" r="5"/><path d="M14.700 14.700 18.300 18.300"/>'],
  // pen nib
  ['design', 'Design', 'design', '#db2777', '#e0448a',
    '<path d="M14.400 5.300 18.700 9.600 17 11.300 12.700 7zM12.700 7 8.200 8.800 5.400 18.600 15.200 15.800 17 11.300M5.400 18.600 10.400 13.600"/><circle cx="11.300" cy="12.700" r="0.900" fill="#fff"/>'],
] as const

// A white glyph on a solid tile looks the same on a light and a dark window.
function icon(glyph: string, tile: string) {
  return `<svg xmlns="http://www.w3.org/2000/svg" width="22" height="22" viewBox="0 0 24 24"><rect width="24" height="24" rx="6" fill="${tile}"/><g fill="none" stroke="#fff" stroke-width="1.700" stroke-linecap="round" stroke-linejoin="round">${glyph}</g></svg>`
}

// system gray with alpha reads on a light and a dark window
const HOVER = '#8e8e9326'
const PANEL_BORDER = '#8e8e9359'
const CLEAR = '#00000000'
// alpha that turns a pill color into its tint
const TINT = '33'

// From 2.1.337 a Button can hold the icon too, so the whole pill content is one click target.
async function holdsIcons($: any): Promise<boolean> {
  try {
    const [major = 0, minor = 0, patch = 0] = String((await $.session.version()).version).split(/[.-]/).map(Number)
    return major > 2 || (major === 2 && (minor > 1 || (minor === 1 && patch >= 337)))
  } catch {
    return false
  }
}

// cells a label takes: a Chinese, Japanese or Korean character takes two
const cells = (label: string) => [...label].reduce((n, c) => n + (/[\u1100-\u11ff\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]/.test(c) ? 2 : 1), 0)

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
const lang = atom({ plugin: 'workbench', key: 'lang' } as const, '')
// the language the descriptions were last rewritten in, so that happens once
const written = atom({ plugin: 'workbench', key: 'written' } as const, '')

const textOf = (tag: string) => TEXT[tag] ?? TEXT.en
const tr = async ($: any) => textOf(await read($, lang))

const compact = atom({ plugin: 'workbench', key: 'compact' } as const, { ask: 0, later: 0 })
const active = atom({ plugin: 'workbench', key: 'mode' } as const, '')

const panel = atom({ plugin: 'workbench', key: 'panel' } as const, {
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
  return (await $.env.get('CLAUDE_CONFIG_DIR')) || `${home}/.claude`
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

// Reads <config>/mode; no file or an unknown value means no mode is chosen yet, so no button is lit.
async function refresh($: any) {
  const dir = await configDir($)
  let mode = ''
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

// Offer compaction from COMPACT_AT tokens; after "later", again once it grew by COMPACT_STEP.
const COMPACT_AT = 100_000
const COMPACT_STEP = 50_000

async function measure($: any) {
  let tokens = 0
  try {
    tokens = (await $.session.usage()).context.tokens ?? 0
  } catch {
    return // an older Claude Code: no offer
  }
  await update($, compact, c => {
    const later = tokens < COMPACT_AT ? 0 : c.later
    return { later, ask: tokens >= Math.max(COMPACT_AT, later && later + COMPACT_STEP) ? tokens : 0 }
  })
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
    await measure($)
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
    const whole = e.surface === 'desktop' && (await holdsIcons($))
    // icon, gaps and padding of one pill, in cells
    const AROUND = 7
    const labels = MODES.map(([, english], n) => names[n] ?? english)
    const widest = Math.max(...labels.map(cells)) + AROUND
    const total = labels.reduce((n, l) => n + cells(l) + AROUND, 0)
    // equal pills where they fit, two rows of three where one row is too narrow
    const equal = columns === 0 || columns >= widest * 6 ? { minWidth: widest } : {}
    const perRow = columns > 0 && columns < total && e.surface !== 'terminal' ? 3 : 6

    const pill = ([id, , skill, tile, color, glyph]: (typeof MODES)[number], n: number) => {
      const lit = id === mode
      const label = labels[n]
      // the terminal draws its own buttons
      if (e.surface === 'terminal')
        return <Button key={id} label={label} variant={lit ? 'primary' : undefined} onPress={() => press(id, skill)} />
      const image = <Svg source={icon(glyph, tile)} alt={lit ? `${label} ✓` : label} width={22} height={22} />
      const word = <Text size="heading" weight={lit ? 'semibold' : 'regular'} wrap="truncate-end">{label}</Text>
      return (
        <Box
          key={`cell:${id}`}
          flexDirection="row"
          alignItems="center"
          justifyContent="center"
          gap={whole ? undefined : 'xs'}
          flexGrow={1}
          flexShrink={1}
          {...equal}
          borderStyle="round"
          borderColor={lit ? color : CLEAR}
          backgroundColor={lit ? color + TINT : undefined}
          {...(whole && !lit ? { hover: { backgroundColor: HOVER } } : {})}
        >
          {whole ? null : image}
          <Button key={id} plain label={label} onPress={() => press(id, skill)}>
            {whole ? (
              <Box flexDirection="row" alignItems="center" justifyContent="center" gap="sm" paddingX={1}>
                {image}
                {word}
              </Box>
            ) : word}
          </Button>
        </Box>
      )
    }
    const line = (from: number) => (
      <Box key={`row:${from}`} flexDirection="row" alignItems="center" gap="xs" {...groupSize}>
        {MODES.slice(from, from + perRow).map((m, i) => pill(m, from + i))}
      </Box>
    )
    const offer = await read($, compact)
    const korean = (await read($, lang)) === 'ko'
    const bar = (
      <Box flexDirection="column" gap="xs" width="100%">
        {offer.ask ? (
          <Box flexDirection="row" alignItems="center" gap="sm">
            <Text>{korean ? `대화가 약 ${Math.round(offer.ask / 1000)}k 토큰입니다. 압축할까요?` : `Context is about ${Math.round(offer.ask / 1000)}k tokens. Compact it?`}</Text>
            <Button
              key="compact"
              label={korean ? '압축 실행' : 'Compact'}
              variant="primary"
              onPress={async () => {
                await update($, compact, c => ({ ...c, ask: 0 }))
                try {
                  await $.session.compact()
                } catch {
                  $.ui.toast(t.type.replace('%s', 'compact'))
                }
              }}
            />
            <Button key="later" label={korean ? '나중에' : 'Later'} onPress={() => update($, compact, c => ({ later: c.ask, ask: 0 }))} />
          </Box>
        ) : null}
        {perRow === 6 ? line(0) : [line(0), line(3)]}
      </Box>
    )
    if (view.closed || view.items.length === 0) return bar

    return (
      <Box flexDirection="column" gap="sm">
        {bar}
        <Box flexDirection="column" borderStyle="round" borderColor={PANEL_BORDER} paddingX={2} paddingY={1} gap="md">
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
