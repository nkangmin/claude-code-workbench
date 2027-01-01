#!/usr/bin/env python3
"""The language of everything workbench shows: English, unless this computer or its user says otherwise.

Looked up once and stored in workbench-state/lang.json: Claude's own `language` setting, then the system language, then English.
The first message someone types settles it when its script is clear (Korean, Japanese, Chinese, Russian, Arabic, Hindi, Thai ...).
  workbench_lang.py           show it     workbench_lang.py set ja | set auto     change it, or look it up again
Korean and English texts are built in and the buttons come in twelve languages; for the rest Claude translates as it asks.
WORKBENCH_LANG=xx overrides everything. Nothing is sent anywhere."""
import json
import locale
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

NAMES = {"en": "English", "ko": "Korean", "ja": "Japanese", "zh": "Chinese (Simplified)", "zh-tw": "Chinese (Traditional)", "es": "Spanish",
         "fr": "French", "de": "German", "pt": "Portuguese", "ru": "Russian", "vi": "Vietnamese", "id": "Indonesian", "it": "Italian", "tr": "Turkish",
         "pl": "Polish", "nl": "Dutch", "uk": "Ukrainian", "ar": "Arabic", "hi": "Hindi", "th": "Thai", "he": "Hebrew", "el": "Greek"}
OTHER = {"한국어": "ko", "日本語": "ja", "中文": "zh", "简体中文": "zh", "繁體中文": "zh-tw", "chinese": "zh", "español": "es", "français": "fr",
         "deutsch": "de", "português": "pt", "русский": "ru", "tiếng việt": "vi", "bahasa indonesia": "id", "italiano": "it", "türkçe": "tr"}
# the six buttons; register.tsx holds the same words (tests/test_lang.py compares them)
MODES = ("default", "coding", "document", "data", "research", "design")
LABELS = {
    "en": "Default Coding Document Data Research Design",
    "ko": "기본 코딩 문서 데이터 리서치 디자인",
    "ja": "標準 コード 文書 データ 調査 デザイン",
    "zh": "默认 编程 文档 数据 调研 设计",
    "zh-tw": "預設 程式 文件 資料 研究 設計",
    "es": "General Código Documentos Datos Investigación Diseño",
    "fr": "Standard Code Documents Données Recherche Design",
    "de": "Standard Code Dokumente Daten Recherche Design",
    "pt": "Padrão Código Documentos Dados Pesquisa Design",
    "ru": "Обычный Код Документы Данные Поиск Дизайн",
    "vi": "Mặc_định Lập_trình Tài_liệu Dữ_liệu Nghiên_cứu Thiết_kế",
    "id": "Standar Kode Dokumen Data Riset Desain",
}
SCRIPTS = (("ko", "\uac00-\ud7a3\u3131-\u318e"), ("ja", "\u3040-\u30ff"), ("zh", "\u4e00-\u9fff"), ("ru", "\u0400-\u04ff"), ("ar", "\u0600-\u06ff"),
           ("hi", "\u0900-\u097f"), ("th", "\u0e00-\u0e7f"), ("he", "\u0590-\u05ff"), ("el", "\u0370-\u03ff"))


def normal(code):
    """ko-KR, ko_KR.UTF-8, Korean or 한국어 -> ko; "" when it names no language."""
    text = str(code or "").strip().casefold()
    for tag, name in NAMES.items():
        if text == name.casefold():
            return tag
    if text in OTHER:
        return OTHER[text]
    m = re.fullmatch(r"([a-z]{2,3})(?:[-_]([a-z0-9]+))*(?:\.[\w-]+)?(?:@\w+)?", text)
    if not m or text in ("c", "posix") or not (len(m[1]) == 2 or "-" in text or "_" in text):
        return ""
    if m[1] == "zh":
        return "zh-tw" if re.search(r"[-_](?:tw|hk|mo|hant)\b|[-_]hant[-_]", text.split(".")[0]) else "zh"
    return m[1]


def written_in(text):
    """The language a text shows by its letters, "" for Latin letters or too little text."""
    text = re.sub(r"```[\s\S]*?```|`[^`]*`|<[^>]{1,80}>|https?://\S+", " ", str(text))
    letters = len(re.findall(r"[^\W\d_]", text))
    for tag, span in SCRIPTS:
        found = len(re.findall("[%s]" % span, text))
        if (found >= 2 or 0 < found == letters) and found * 10 >= letters * (1 if tag == "ja" else 2):  # Japanese mixes kana with Chinese characters
            return tag
    return ""


def config_dir():
    return os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")


def load(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            value = json.load(f)
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError, RecursionError):
        return {}


def store():
    from workbench_state import state_dir
    return os.path.join(state_dir(), "lang.json")


def system():
    """The language the computer is set to, or ""."""
    if sys.platform == "darwin":  # apps started from the Dock have no LANG
        try:
            out = subprocess.run(["/usr/bin/defaults", "read", "-g", "AppleLanguages"], capture_output=True, timeout=3).stdout.decode("utf-8", "ignore")
            m = re.search(r"[A-Za-z]{2,3}(?:-[A-Za-z0-9]+)*", out)
            if m and normal(m[0]):
                return normal(m[0])
        except (OSError, subprocess.SubprocessError):
            pass
    if os.name == "nt":
        try:
            import ctypes
            return normal(locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage(), ""))
        except (AttributeError, OSError):
            pass
    return next((t for t in (normal(os.environ.get(k)) for k in ("LC_ALL", "LC_MESSAGES", "LANG")) if t), "")


def save(tag, source):
    from workbench_state import write_json_atomic
    try:
        write_json_atomic(store(), {"lang": tag, "from": source})
    except OSError:
        pass
    return tag


def current():
    """The stored language; looked up and stored the first time."""
    forced = normal(os.environ.get("WORKBENCH_LANG"))
    if forced:
        return forced
    known = normal(load(store()).get("lang"))
    if known:
        return known
    setting = normal(load(os.path.join(config_dir(), "settings.json")).get("language"))
    return save(setting, "claude setting") if setting else save(system() or "en", "system")


def learn(prompt):
    """The first typed message settles a language that was only guessed from the system."""
    text = str(prompt or "").strip()
    if not text or text.startswith(("/", "<")) or os.environ.get("WORKBENCH_LANG"):
        return
    tag = current()
    if load(store()).get("from") == "system":  # once; from here on everything stays in this language
        seen = written_in(text)
        save(tag if not seen or seen == tag or (seen == "zh" and tag == "zh-tw") or (seen == "ru" and tag == "uk") else seen, "first message")


def of(text):
    """The language to answer in. Once the user settled it (first message, Claude setting or `set`), always that one.
    While it is only a guess from the system: the message's script, else a Latin-letter guess, else English."""
    tag = current()
    if os.environ.get("WORKBENCH_LANG") or load(store()).get("from") in ("first message", "user", "claude setting"):
        return tag
    seen = written_in(text)
    if seen:
        return tag if (seen, tag) in (("zh", "zh-tw"), ("ru", "uk")) else seen
    return "en" if tag in [s[0] for s in SCRIPTS] + ["zh-tw", "uk"] else tag


def table(tag):
    """Which built-in text a language uses."""
    return "ko" if tag == "ko" else "en"


def name(tag):
    return NAMES.get(tag, tag)


def labels(tag=None):
    words = LABELS.get(tag or current(), LABELS["en"]).split()
    return dict(zip(MODES, (w.replace("_", " ") for w in words)))


def main(argv):
    if argv[:1] == ["set"] and len(argv) == 2:
        if argv[1] == "auto":
            try:
                os.remove(store())
            except OSError:
                pass
        elif normal(argv[1]):
            save(normal(argv[1]), "user")
        else:
            print("name a language, such as ja, Spanish or auto", file=sys.stderr)
            return 2
    elif argv:
        print(__doc__)
        return 2
    print("%s (%s)" % (current(), name(current())))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
