"""Second brain texts for the languages besides Korean and English (those stay in workbench_brain.py).

Folder and file names are written into the brain when it is made and never renamed afterwards.
"""

_KEYS = ("common", "coding", "document", "research", "data", "design", "style", "flow", "memory", "log", "index", "home", "archive", "folder")
_NAMES = {
    "ja": "標準 コード 文書 調査 データ デザイン スタイル.md 流れ 記憶 記録 一覧.md ホーム.md 保管 ワークベンチ頭脳",
    "zh": "默认 编程 文档 调研 数据 设计 风格.md 流程 记忆 记录 目录.md 首页.md 归档 工作台大脑",
    "zh-tw": "預設 程式 文件 研究 資料 設計 風格.md 流程 記憶 紀錄 目錄.md 首頁.md 封存 工作台大腦",
    "es": "general código documentos investigación datos diseño estilo.md flujos memoria registro índice.md inicio.md archivo Cerebro_Workbench",
    "fr": "standard code documents recherche données design style.md flux mémoire journal index.md accueil.md archives Cerveau_Workbench",
    "de": "standard code dokumente recherche daten design stil.md abläufe gedächtnis protokoll index.md start.md archiv Workbench-Gehirn",
    "pt": "padrão código documentos pesquisa dados design estilo.md fluxos memória registro índice.md início.md arquivo Cérebro_Workbench",
    "ru": "обычный код документы поиск данные дизайн стиль.md порядки память журнал список.md главная.md архив Мозг_Workbench",
    "vi": "mặc_định lập_trình tài_liệu nghiên_cứu dữ_liệu thiết_kế phong_cách.md quy_trình ghi_nhớ nhật_ký mục_lục.md trang_chủ.md lưu_trữ Bộ_não_Workbench",
    "id": "standar kode dokumen riset data desain gaya.md alur memori catatan indeks.md beranda.md arsip Otak_Workbench",
}
NAMES = {tag: dict(zip(_KEYS, (w.replace("_", " ") for w in words.split()))) for tag, words in _NAMES.items()}

# question, header, (my brain, goes on), (documents, local), cloud, (vault, opens), (later, why), home title, home text,
# style heading, (project, changed, result)
_TEXT = {
    "ja": ("作業の記憶とスタイルをためる頭脳フォルダーをどこに置きますか。別の場所は「その他」にフォルダーのパスを入力してください。", "頭脳の場所",
           ("自分の頭脳: %s", "既にある頭脳を続けて使います: %s"), ("書類フォルダー", "このコンピューターだけに保存します"), "他の端末でも見られます。内容はそのクラウドに送られます",
           ("Obsidian保管庫", "Obsidianですぐ開けます: %s"), ("あとで", "頭脳なしで始めます。「頭脳を作って」と言うと再び聞きます"),
           "ワークベンチ頭脳", "モードごとにスタイル、流れ、記憶がたまります。自由に編集できます。", "作業スタイル", ("プロジェクト", "変更ファイル", "結果")),
    "zh": ("用于积累工作记忆和风格的大脑文件夹放在哪里？其他位置请在“其他”中输入文件夹路径。", "大脑位置",
           ("我的大脑: %s", "继续使用已有的大脑: %s"), ("文档文件夹", "只保存在这台电脑上"), "其他设备也能看到，笔记会上传到该云端",
           ("Obsidian 仓库", "可直接在 Obsidian 中打开: %s"), ("以后再说", "先不使用大脑；说“创建大脑”会再次询问"),
           "工作台大脑", "每种模式分别积累风格、流程和记忆。可以直接编辑任何文件。", "工作风格", ("项目", "修改的文件", "结果")),
    "zh-tw": ("用來累積工作記憶和風格的大腦資料夾要放在哪裡？其他位置請在「其他」輸入資料夾路徑。", "大腦位置",
              ("我的大腦: %s", "繼續使用已有的大腦: %s"), ("文件資料夾", "只儲存在這台電腦"), "其他裝置也看得到，筆記會上傳到該雲端",
              ("Obsidian 儲存庫", "可直接在 Obsidian 開啟: %s"), ("以後再說", "先不使用大腦；說「建立大腦」會再詢問"),
              "工作台大腦", "每種模式分別累積風格、流程和記憶。可以直接編輯任何檔案。", "工作風格", ("專案", "修改的檔案", "結果")),
    "es": ("¿Dónde quieres la carpeta con tu memoria de trabajo y tu estilo? Para otro lugar, escribe la ruta en Otro.", "Carpeta",
           ("Mi cerebro: %s", "Continúa con el cerebro que ya existe: %s"), ("Carpeta Documentos", "Se queda en este equipo"), "Visible en tus otros dispositivos; las notas se suben a esa nube",
           ("Bóveda de Obsidian", "Se abre directamente en Obsidian: %s"), ("Más tarde", "Empezar sin él; di \"crea mi cerebro\" para volver a preguntar"),
           "Cerebro Workbench", "Estilo, flujos y memoria se acumulan por modo. Puedes editar cualquier archivo.", "Estilo de trabajo", ("Proyecto", "Cambiado", "Resultado")),
    "fr": ("Où placer le dossier de votre mémoire de travail et de votre style ? Pour un autre endroit, saisissez le chemin sous Autre.", "Dossier",
           ("Mon cerveau : %s", "Continue avec le cerveau existant : %s"), ("Dossier Documents", "Reste sur cet ordinateur"), "Visible sur vos autres appareils ; les notes sont envoyées dans ce cloud",
           ("Coffre Obsidian", "S'ouvre directement dans Obsidian : %s"), ("Plus tard", "Commencer sans ; dites « crée mon cerveau » pour être redemandé"),
           "Cerveau Workbench", "Style, flux et mémoire s'accumulent par mode. Vous pouvez modifier chaque fichier.", "Style de travail", ("Projet", "Modifié", "Résultat")),
    "de": ("Wo soll der Ordner mit Arbeitsgedächtnis und Stil liegen? Für einen anderen Ort den Pfad unter Sonstiges eingeben.", "Ordner",
           ("Mein Gehirn: %s", "Macht mit dem vorhandenen Gehirn weiter: %s"), ("Dokumente-Ordner", "Bleibt auf diesem Computer"), "Auch auf anderen Geräten sichtbar; die Notizen werden in diese Cloud geladen",
           ("Obsidian-Vault", "Öffnet direkt in Obsidian: %s"), ("Später", "Ohne starten; mit \"erstelle mein Gehirn\" wird erneut gefragt"),
           "Workbench-Gehirn", "Stil, Abläufe und Gedächtnis sammeln sich pro Modus. Jede Datei ist bearbeitbar.", "Arbeitsstil", ("Projekt", "Geändert", "Ergebnis")),
    "pt": ("Onde deve ficar a pasta com sua memória de trabalho e estilo? Para outro lugar, digite o caminho em Outro.", "Pasta",
           ("Meu cérebro: %s", "Continua com o cérebro que já existe: %s"), ("Pasta Documentos", "Fica neste computador"), "Visível nos seus outros dispositivos; as notas são enviadas para essa nuvem",
           ("Cofre do Obsidian", "Abre direto no Obsidian: %s"), ("Mais tarde", "Começar sem; diga \"crie meu cérebro\" para perguntar de novo"),
           "Cérebro Workbench", "Estilo, fluxos e memória se acumulam por modo. Você pode editar qualquer arquivo.", "Estilo de trabalho", ("Projeto", "Alterado", "Resultado")),
    "ru": ("Где разместить папку с рабочей памятью и стилем? Для другого места введите путь в поле «Другое».", "Папка",
           ("Мой мозг: %s", "Продолжить с уже существующим: %s"), ("Папка «Документы»", "Остаётся на этом компьютере"), "Видно на других устройствах; заметки загружаются в это облако",
           ("Хранилище Obsidian", "Открывается прямо в Obsidian: %s"), ("Позже", "Начать без него; скажите «создай мозг», чтобы спросить снова"),
           "Мозг Workbench", "Стиль, порядки и память копятся по режимам. Любой файл можно редактировать.", "Стиль работы", ("Проект", "Изменено", "Результат")),
    "vi": ("Đặt thư mục lưu trí nhớ công việc và phong cách ở đâu? Nơi khác thì nhập đường dẫn vào mục Khác.", "Vị trí",
           ("Bộ não của tôi: %s", "Tiếp tục dùng bộ não đã có: %s"), ("Thư mục Tài liệu", "Chỉ lưu trên máy này"), "Xem được trên thiết bị khác; ghi chú được tải lên đám mây đó",
           ("Kho Obsidian", "Mở ngay trong Obsidian: %s"), ("Để sau", "Bắt đầu mà không cần; nói \"tạo bộ não\" để được hỏi lại"),
           "Bộ não Workbench", "Phong cách, quy trình và ghi nhớ tích lũy theo từng chế độ. Bạn có thể sửa mọi tệp.", "Phong cách làm việc", ("Dự án", "Đã đổi", "Kết quả")),
    "id": ("Di mana folder memori kerja dan gaya Anda disimpan? Untuk tempat lain, ketik path folder di Lainnya.", "Folder",
           ("Otak saya: %s", "Melanjutkan otak yang sudah ada: %s"), ("Folder Dokumen", "Hanya di komputer ini"), "Terlihat di perangkat lain; catatan diunggah ke cloud itu",
           ("Vault Obsidian", "Langsung terbuka di Obsidian: %s"), ("Nanti", "Mulai tanpa otak; katakan \"buat otak saya\" untuk ditanya lagi"),
           "Otak Workbench", "Gaya, alur, dan memori terkumpul per mode. Semua file bisa diedit.", "Gaya kerja", ("Proyek", "Diubah", "Hasil")),
}
ASK, HOME, STYLE_HEAD, LOG_WORDS = {}, {}, {}, {}
for _tag, (_q, _h, _here, _docs, _cloud, _vault, _later, _title, _intro, _style, _log) in _TEXT.items():
    ASK[_tag] = {"q": _q, "h": _h, "here": _here, "docs": _docs, "cloud": _cloud, "vault": _vault, "later": _later}
    HOME[_tag] = "# %s\n\n%s\n\n%%s\n" % (_title, _intro)
    STYLE_HEAD[_tag] = "# %s: %%s\n\n" % _style
    LOG_WORDS[_tag] = _log
