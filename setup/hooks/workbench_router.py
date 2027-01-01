#!/usr/bin/env python3
"""UserPromptSubmit hook: point a prompt at the matching workflow, in one or two short lines.

Silent for normal prompts, slash commands and prompts the scope hook already answers (vague ones).
  idea-to-app -> /idea, error or failing test -> /fix, check before saving -> /check,
  Hugging Face model pick -> /hf-models, payment/login/migration/architecture -> chief-orchestrator first.
  A prompt that belongs to another work mode gets one note to offer a one-word switch, once per session
  and mode. It also resets the orchestrate guard's per-turn file count and turns a short "yes" after
  a deny into approval. Turn off with WORKBENCH_DISABLED_HOOKS=router.
"""
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

I = re.I
IDEA = re.compile(
    r"(?:앱|app|서비스|사이트|웹사이트|웹\s*앱|프로그램|봇|게임|도구|툴|시스템|제품|플랫폼)[을를은는이가]?\s*"
    r"(?:하나\s*)?(?:만들고\s*싶|만들어\s*보고\s*싶|만들까|만들어\s*줘|만들어\s*주세요|개발하고\s*싶)"
    r"|아이디어\s*(?:가|를|좀)?\s*(?:있|하나|생각|떠올)"
    r"|\b(?:build|make|create|develop)\s+(?:me\s+)?(?:an?|the)\s+(?:\w+\s+){0,3}(?:app|application|website|web\s?site|bot|game|tool|saas|service|platform)\b"
    r"|\bi\s+(?:want|wanna|would like)\s+to\s+(?:build|make|create)\b"
    r"|\bidea\s+for\s+(?:an?\s+)?(?:app|website|product)\b", I)
FIX = re.compile(
    r"(?:에러|오류|버그|예외)\s*(?:가\s*|이?\s*)?(?:나|났|남|발생|떠|뜨)"
    r"|테스트\s*(?:가|도|들이)?\s*(?:깨|실패|안\s*돼|안\s*돼요|fail)|안\s*돌아가|작동\s*(?:이\s*)?안\s*(?:해|돼|되)"
    r"|Traceback \(most recent call last\)|\bat\s+\S+\s+\([^)\n]*:\d+:\d+\)|\b\w*(?:Error|Exception):\s*\S"
    r"|\b(?:tests?\s+(?:are\s+|is\s+)?(?:failing|failed|broken)|(?:getting|got|throws?|threw)\s+(?:an?\s+)?(?:error|exception)"
    r"|(?:is|it'?s|are)\s+(?:crashing|broken)|crash(?:es|ed)\b|stack\s?trace)\b"
    r"|\bexit code [1-9]", I)
CHECK = re.compile(
    r"(?:커밋|푸시|배포|저장|올리기?|제출)(?:하기|해도|하기\s*전)?\s*(?:하기\s*)?전에?\s*(?:한\s*번\s*)?(?:확인|점검|검토|체크)"
    r"|(?:저장|커밋|푸시|올려)\s*해도\s*(?:돼|될까|되나|괜찮)"
    r"|\b(?:before\s+(?:i\s+)?(?:commit|push|ship|merge)|(?:ok|safe|ready)\s+to\s+(?:commit|push|merge|ship)|can\s+i\s+(?:commit|push))\b"
    r"|\bcheck\s+(?:it|this|everything)\s+before\s+(?:i\s+)?(?:commit|push)", I)
HF = re.compile(
    r"허깅\s*페이스.{0,12}(?:모델|추천)|(?:모델|추천).{0,12}허깅\s*페이스|hugging\s?face.{0,30}(?:model|recommend)"
    r"|\b(?:recommend|pick|choose|suggest|best)\b.{0,25}\b(?:local\s+llm|open[- ]source\s+(?:llm|model)|hf\s+model)"
    r"|\blocal\s+(?:llm|model)s?\b|로컬\s*(?:llm|모델|엘엘엠)", I)
L3 = re.compile(
    r"결제\s*(?:(?:연동|시스템|기능|모듈)\s*)?(?:(?:을|를)\s*)?(?:연동|구현|붙|추가|개발|만들)"
    r"|(?:결제|로그인|회원가입|인증)\s*(?:(?:기능|시스템)\s*)?(?:(?:을|를)\s*)?(?:연동|구현|개발|붙여|추가해)"
    r"|(?:db|디비|데이터베이스)\s*마이그레이션|마이그레이션\s*(?:해|하자|작업|계획|스크립트)|아키텍처\s*(?:설계|다시|재설계|바꿔)|전체\s*(?:리팩토링|리팩터링|재작성)"
    r"|\b(?:implement|add|build|integrate|set\s?up|create)\s+(?:\w+\s+){0,2}(?:payments?|billing|checkout|login|oauth|authentication|auth)\b"
    r"|\b(?:payment|stripe|oauth)\s+integration\b|\b(?:db|database|schema)\s+migration\b|\bmigrate\s+(?:the\s+)?(?:db|database)\b"
    r"|\b(?:design|redesign|rework)\s+(?:the\s+)?architecture\b|\b(?:full|whole|entire|complete)\s+(?:code\s?base\s+)?refactor"
    r"|실거래|자동\s*매매|주문\s*로직|\blive\s+trading\b|동시성|레이스\s*컨디션|\bconcurrency\b|\brace\s+conditions?\b"
    r"|보안\s*(?:취약점|감사|수정|강화)|권한\s*(?:체크|관리|시스템)|\bsecurity\s+(?:audit|fix|hardening)\b|\brbac\b|\bpermission\s+system\b", I)

# mode -> (what a prompt must look like to belong there)
MODES = {
    "document": re.compile(
        r"(?:보고서|제안서|기획서|ppt|파워포인트|슬라이드|발표\s*자료|공문|계획서).{0,12}(?:써|작성|만들|초안)"
        r"|\b(?:write|draft|prepare|create)\s+(?:\w+\s+){0,3}(?:report|proposal|presentation|slide\s?deck|slides|ppt|whitepaper)\b", I),
    "data": re.compile(
        r"(?:\.(?:csv|xlsx|xls)\b|\bsql\b|데이터\s*셋|dataset|엑셀).{0,40}(?:분석|통계|집계|피벗|차트|그래프|analy[sz]|pivot|aggregate|summar)"
        r"|(?:분석|통계|집계|analy[sz]e).{0,40}(?:\.(?:csv|xlsx|xls)\b|데이터\s*셋|dataset|엑셀)", I),
    "research": re.compile(
        r"시장\s*(?:조사|규모|분석)|팩트\s*체크|사실\s*확인|경쟁사\s*(?:조사|분석)|최신\s*동향|논문\s*조사|웹\s*(?:검색|조사)"
        r"|\b(?:market\s+(?:research|size|analysis)|fact[- ]?check|competitor\s+(?:research|analysis)|literature\s+review|deep\s+research)\b", I),
    "design": re.compile(
        r"(?:로고|포스터|배너|썸네일|카드\s*뉴스|목업|와이어\s*프레임|랜딩\s*페이지|아이콘|일러스트)"
        r"(?:\s*(?:시안|디자인))?.{0,12}(?:디자인해|만들|그려|제작)|(?:UI|UX|화면|로고|포스터|배너)\s*(?:시안|디자인)"
        r"|\b(?:design|draw|mock\s?up)\s+(?:\w+\s+){0,3}(?:logo|poster|banner|thumbnail|wireframe|mockup|icons?|illustration|landing\s?page|ui)\b"
        r"|\b(?:create|make)\s+(?:\w+\s+){0,3}(?:logo|poster|banner|thumbnail|wireframe|mockup|illustration)\b", I),
    "coding": re.compile(
        r"(?:함수|버그|리팩토링|디버그|코드\s*(?:수정|짜|작성|리뷰)|테스트\s*코드|엔드포인트)"
        r"|\b(?:function|bug|refactor|debug|unit\s+tests?|endpoint|pull\s+request)\b|\.(?:py|js|ts|tsx|jsx|go|rs|java)\b", I),
}
SWITCH = ("Mode note: looks like {m} work, mode is {c}: offer a one-word (\"응\") switch via the /{m} skill, then continue in their "
          "answer's mode.")
L3_NOTE = ("L3 work: invoke chief-orchestrator now; plan first, show it plainly, wait for the user's OK before any "
           "edit.")
ROUTES = (
    (L3, L3_NOTE),
    (IDEA, "New build: follow /idea (clarify, plan, build)."),
    (FIX, "Error or failing test: follow /fix (reproduce, cause, minimal fix, verify)."),
    (CHECK, "Pre-save check: follow /check; report before any commit."),
    (HF, "Model pick: follow /hf-models."),
)
YES_WORDS = frozenset((
    "응 네 예 넵 좋아 좋아요 진행 진행해 진행해줘 진행해주세요 승인 ok okay yes yep yeah proceed approve approved sure 그래 ㅇㅇ"
).split())
YES_REPEAT = {"응": "응", "네": "네", "예": "예"}


CODE_TOKEN = re.compile(r"`|/|\\|\.(?:py|pyw|ts|tsx|js|jsx|mjs|json|md|yml|yaml|toml|sh|go|rs|java|sql|html|css|txt)\b", I)
ACTION = re.compile(r"\b(?:fix|delete|add|remove|write|change|refactor|rename|create)\b|고쳐|삭제|추가|수정|바꿔|만들", I)


HEDGE = re.compile(r"\b(?:but|first|however|instead|wait)\b|근데|그런데|하지만|먼저|대신|잠깐", I)


def is_yes(prompt):
    """A short reply (<= 5 words) whose first word is a whole yes word. Linear: split, count, set lookup."""
    words = prompt[:4000].split()
    if not words or len(words) > 5:
        return False
    if CODE_TOKEN.search(prompt[:4000]) or ACTION.search(prompt[:4000]):
        return False  # "go fix auth.py" is a new request, not an approval
    if "?" in prompt or "？" in prompt or HEDGE.search(prompt[:4000]):
        return False  # a question or a condition is not an approval
    first = words[0].strip(".,!~").lower()
    if first == "go":
        return " ".join(w.strip(".,!~").lower() for w in words) in ("go", "go ahead")
    return first in YES_WORDS or (bool(first) and first[0] in YES_REPEAT and set(first) == {first[0]})


IMPERATIVE = re.compile(
    r"(?:해|만들어|고쳐|구현해|바꿔|추가해|수정해|짜|써|붙여|연동해|개발해)\s*(?:줘|줄래|주라|주세요|주실|줄\s*수)"
    r"|(?:하자|합시다)(?![가-힣])"
    r"|\b(?:please|pls|can\s+you|could\s+you|would\s+you|will\s+you)\b"
    r"|(?:^|[.!?]\s+)(?:implement|add|build|create|fix|set\s?up|integrate|migrate|refactor|rewrite|remove|delete|change)\b", I)
QUESTION = re.compile(r"^\s*(?:what(?:'s|\s+is|\s+are)|why|how|explain)\b"
                      r"|뭐야|뭔가요|뭐예요|설명|알려\s*줘|어떻게|원리|방법|왜|어떤", I)


CLAUSE = re.compile(r"[^.!?？。;,，—–\n]+[.!?？。;,，—–\n]*")
Q_CLAUSE = re.compile(r"^\s*(?:what(?:'s|\s+is|\s+are)|why|how|explain)\b|뭐야|뭔가요|뭐예요|어떻게|알려\s*줘|원리", I)
BARE = re.compile(
    r"(?:^|\s)(?:구현|추가|수정|연동|개발|작성|삭제|변경|적용|구축|설계)?해(?![가-힣])|(?:만들어|고쳐|바꿔|붙여)(?![가-힣])"
    r"|\b(?:implement|add|build|integrate|refactor|migrate|fix|create|rewrite|remove|delete|change|set\s?up"
    r"|need\s+to|we\s+need|i\s+need|please)\b", I)


def asking(text):
    """A pure question about a topic (not a request to change something): it must not arm the guard.
    Any clause (any position) that is an imperative or delegation and is not itself a question makes the
    whole prompt a change request; when unsure the guard arms."""
    text = text[:4000]
    if IMPERATIVE.search(text):
        return False
    question = False
    for clause in CLAUSE.findall(text):
        body = clause.strip()
        asked = body.endswith(("?", "？")) or bool(Q_CLAUSE.search(body))
        if asked:
            question = True
        elif BARE.search(body):
            return False
    return question or text.rstrip().endswith(("?", "？")) or bool(QUESTION.search(text))


NO = re.compile(r"아니|안\s*돼|하지\s*마|말아|취소|중지|멈춰|\b(?:no|nope|don'?t|do\s+not|stop|cancel|wait|not)\b", I)


def config_dir():
    return os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")


def current_mode():
    try:
        with open(os.path.join(config_dir(), "mode"), encoding="utf-8", errors="ignore") as f:
            mode = f.read().lstrip("﻿").split("\n")[0].strip().lower()
    except OSError:
        return "default"
    return mode if mode in MODES else "default"


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            state = json.load(f)
        if isinstance(state, dict):
            return state
    except (OSError, ValueError):
        pass
    return {}


def save(path, state):
    from workbench_state import write_json_atomic
    write_json_atomic(path, state)


def arm(folder, key, data, keep_approved=False):
    """A new L3 prompt: forget the old approval and deny, and remember where the transcript is now.
    A prompt that itself approved the pending deny keeps that approval."""
    try:
        size = os.path.getsize(data["transcript_path"])
    except (OSError, KeyError, TypeError):
        size = 0
    state = {"arm_offset": size, "armed_at": time.time(), "turn_files": []}
    from workbench_state import locked
    path = os.path.join(folder, "orch-%s.json" % key)
    with locked(path):
        if keep_approved:
            state.update(approved=True, approved_scopes=load(path).get("approved_scopes") or ["*"])
        save(path, state)


def reset_turn(folder, key, prompt):
    """New turn: clear the file count; a short yes after a deny approves. True when this prompt approved."""
    prompt = prompt[:4000]
    path = os.path.join(folder, "orch-%s.json" % key)
    from workbench_state import locked
    with locked(path):
        state = load(path)  # a missing file starts an empty state: the guard still needs last_user_prompt_at
        yes = bool(state.get("pending")) and is_yes(prompt) and not NO.search(prompt)
        # One "응" answers one question. When the router also offered a mode switch (pending_mode), that
        # "응" belongs to the switch only and must not also approve the orchestrate deny.
        if yes and isinstance(load(os.path.join(folder, "router-%s.json" % key)).get("pending_mode"), str):
            yes = False
        if yes:  # the yes covers what was asked about, not every later risky file
            old = state.get("approved_scopes") if state.get("approved") else []
            asked = state.get("pending_scopes")
            state.update(approved=True, approved_scopes=sorted(set(old or []) | set(asked if isinstance(asked, list) and asked else ["*"])))
        state.pop("pending_scopes", None)
        state.update(turn_files=[], pending=False, last_user_prompt_at=time.time())
        save(path, state)
    return yes


_WM = r"(?:코딩|문서|리서치|조사|데이터|디자인|작업|work)"
_START = r"^\s*(?:방금\s*|아까\s*|지금\s*)?"  # bare "모드" counts only as the whole short command
_RESET_KO = r"(?:초기화|리셋)"
_UNDO_KO = r"(?:취소|되돌|원복)"
RESET_MODE = re.compile(
    r"(?:%(wm)s\s*모드.{0,10}%(r)s|%(r)s.{0,8}%(wm)s\s*모드|%(st)s모드.{0,10}%(r)s|%(st)s%(r)s.{0,8}모드)"
    r"|\breset\s+(?:the\s+|my\s+)?mode(?:\s+(?:switch|change))?\b" % dict(wm=_WM, r=_RESET_KO, st=_START), I)
UNDO_MODE = re.compile(
    r"(?:%(wm)s\s*모드.{0,10}%(u)s|%(u)s.{0,8}%(wm)s\s*모드|%(st)s모드.{0,10}%(u)s|%(st)s(?:취소|되돌려|원복).{0,8}모드)"
    r"|\b(?:undo|revert)\s+(?:the\s+|my\s+)?(?:last\s+)?mode(?:\s+(?:switch|change))?\b" % dict(wm=_WM, u=_UNDO_KO, st=_START), I)
DEFAULT_MODE = re.compile(  # the whole prompt only: "바꿔" is also a code verb, so no looser match
    r"^\s*(?:(?:이제|다시|지금)\s*)?기본\s*모드\s*(?:로|를|으로)?\s*(?:(?:바꿔|전환|변경|돌아가|돌려)(?:\s*(?:줘|주세요))?|해\s*(?:줘|주세요))[\s.!]*$"
    r"|^\s*(?:switch|change|go)\s+(?:back\s+)?to\s+(?:the\s+)?default\s+mode[\s.!]*$", I)
MODE_WORDS = {"코딩": "coding", "문서": "document", "리서치": "research", "조사": "research", "데이터": "data", "디자인": "design",
              "coding": "coding", "document": "document", "research": "research", "data": "data", "design": "design"}
SWITCH_MODE = re.compile(
    r"(코딩|문서|리서치|조사|데이터|디자인)\s*모드\s*(?:로|를|으로)?\s*(?:바꿔|바꾸|바꿀|전환|변경|넘어|옮겨|해\s*줘|해\s*주세요)"
    r"|\b(?:switch|change|go|move)\s+(?:me\s+)?(?:to|into)\s+(coding|document|research|data|design)\s+mode\b", I)
CATALOG = re.compile(
    r"(?:스킬|플러그인|에이전트|skills?|plugins?).{0,12}(?:목록|리스트|뭐가|뭐\s*있|켜져|보여|list)"
    r"|카탈로그|\bcatalog\b|\bshow\s+(?:me\s+)?(?:my\s+|the\s+)?(?:skills|plugins)\b", I)
VISUAL = re.compile(r"열어|열기|화면|브라우저|눈으로|html|\bopen\b|visual", I)
HANDOFF = re.compile(
    r"작업\s*메모.{0,8}(?:남겨|저장|써|적어)|인수\s*인계|핸드\s*오프|\bhand-?off\b"
    r"|\b(?:save|write|leave)\s+(?:my\s+|the\s+)?(?:session|work)\s+notes\b|session\s+notes\s+for\s+tomorrow", I)
USAGE = re.compile(
    r"토큰\s*(?:사용량|소비량|얼마)|토큰.{0,8}(?:얼마나|어디에?)\s*(?:썼|쓰|사용)|사용량\s*(?:보여|알려|확인|얼마|리포트|보고)"
    r"|\btoken\s+(?:usage|use|report)\b|\bhow\s+many\s+tokens\b", I)
LIMIT = re.compile(r"토큰.{0,12}(?:한도|예산|상한|제한)|(?:한도|예산|상한).{0,12}토큰|\btoken\s+(?:budget|limit)\b", I)
OLD_NOTES = re.compile(
    r"(?:지난|이전|예전|옛날?|과거)\s*(?:세션\s*|작업\s*)?(?:노트|메모|기록).{0,16}(?:보여|찾아|목록|꺼내|읽어|봐)|\b(?:old|past|previous)\s+(?:session\s+)?notes\b", I)
BRAIN = re.compile(
    r"(?:제?\s*2의?\s*)?(?:두뇌|브레인).{0,14}(?:만들|보여|열어|어디|위치|옮겨|바꿔|상태|설정|정리|찾아|연결)|\b(?:second|my)\s+brain\b", I)
REMEMBER = re.compile(r"(?:기억해|외워)\s*(?:줘|둬|두|놔|주세요)|기억(?:에|으로)\s*(?:저장|남겨)|(?:앞으로(?:는|도)?|다음부터(?:는)?|항상|늘)\s.{2,80}(?:줘|주세요|해라|하지\s*마)[\s.!]*$"
                      r"|^\s*(?:please\s+)?remember\s+(?:that|this|to)\b|\bfrom\s+now\s+on\b", I)
LANGUAGE = re.compile(r"(?:워크벤치|버튼|모드\s*바).{0,10}(?:언어|(?:영어|한국어|일본어|중국어)로)|\b(?:workbench|buttons?|mode\s*bar)\b.{0,20}\blanguage\b|\blanguage\s+of\s+(?:the\s+)?(?:workbench|buttons?|mode\s*bar)\b", I)
HANGUL = re.compile(r"[가-힣]")


def tool_path(name):
    """skills/mode-default/<name> next to the hooks dir, else in the config dir, else in the plugin root; None if absent."""
    here = os.path.dirname(os.path.abspath(__file__))
    roots = [os.path.join(os.path.dirname(here), "skills", "mode-default"),
             os.path.join(config_dir(), "skills", "mode-default")]
    if os.environ.get("CLAUDE_PLUGIN_ROOT"):
        roots.append(os.path.join(os.environ["CLAUDE_PLUGIN_ROOT"], "skills", "mode-default"))
    for root in roots:
        if os.path.isfile(os.path.join(root, name)):
            return os.path.join(root, name)
    return None


def q(path):
    import shlex
    return shlex.quote(path.replace("\\", "/"))  # Git Bash eats backslashes; one POSIX quoting on every OS


def lang_of(text):
    from workbench_lang import of
    return of(text)


def py_cmd():
    return "python" if os.name == "nt" else "python3"


def switch_note(mode, lang):
    mb = tool_path("mode_backup.py")
    if not mb or mode not in MODES:
        return ""
    mb, py = q(mb), py_cmd()
    plan = q(os.path.join(config_dir(), "workbench-state", "mode-plan.json"))
    return ("Router: mode switch to %s. 1) Run `%s %s plan-mode %s --lang %s --save-plan`. 2) Run `%s %s render-cards "
            "--plan %s --lang %s`. 3) Show the cards and ask the user once before `%s %s apply-plan --plan %s`."
            % (mode, py, mb, mode, lang, py, mb, plan, lang, py, mb, plan))


def command_note(text):
    """One-line directive for a natural-language mode, catalog or handoff request; "" if none (or its tool is missing)."""
    lang = lang_of(text)
    code_task = bool(CODE_TOKEN.search(text) or ACTION.search(text))
    reset, undo = RESET_MODE.search(text), UNDO_MODE.search(text)
    # A Korean "모드 ..." phrase in a code request ("다크 모드 초기화 버그 고쳐줘") is a task, not a directive.
    reset = reset if reset and not (code_task and HANGUL.search(reset.group(0))) else None
    undo = undo if undo and not (code_task and HANGUL.search(undo.group(0))) else None
    if reset or undo or DEFAULT_MODE.search(text):  # all mean the Default mode: back to the baseline
        mb = tool_path("mode_backup.py")
        if not mb:
            return ""
        return ("Router: back to the Default mode (/mode-default). Preview with `%s %s reset-to-default --dry-run`, "
                "confirm once with the user, then run it without --dry-run." % (py_cmd(), q(mb)))
    m = SWITCH_MODE.search(text)
    if m:
        return switch_note(MODE_WORDS.get((m.group(1) or m.group(2)).lower(), ""), lang)
    if CATALOG.search(text):
        mb = tool_path("mode_backup.py")
        cr = tool_path("catalog_render.py")
        if not mb or not cr:
            return ""
        extra = " --html --open" if VISUAL.search(text) else ""
        return "Router: catalog request. Run `%s %s --live --lang %s%s` and show the result." % (py_cmd(), q(cr), lang, extra)
    here = os.path.dirname(os.path.abspath(__file__))
    if (LIMIT.search(text) or USAGE.search(text)) and not code_task:
        tool = "%s %s" % (py_cmd(), q(os.path.join(here, "workbench_usage.py")))
        if LIMIT.search(text):
            return ("Router: token limit. `%s budget AMOUNT --per day|session --lang %s` sets it (500k, 50만, off; no AMOUNT shows it). "
                    "It warns at 80%% and 100%%, it does not stop work." % (tool, lang))
        return "Router: token usage. Run `%s report --days 7 --lang %s` and show the tables as they are, then the largest item in one line." % (tool, lang)
    if OLD_NOTES.search(text) and not code_task:
        return ("Router: earlier session notes. Use `%s %s list`, `search WORD` or `show NAME`; answer with what they say and the date."
                % (py_cmd(), q(os.path.join(here, "workbench_notes.py"))))
    if BRAIN.search(text) and not CODE_TOKEN.search(text):
        return ("Router: second brain. BRAIN = `%s %s`. None yet: `BRAIN ask --lang %s`, pass `question` to AskUserQuestion, then `BRAIN init FOLDER --lang %s` with the "
                "folder behind the chosen label or the typed path. Else `status`, `find WORDS`, `show ID`, `move FOLDER`, `forget ID`; the user decides what is forgotten."
                % (py_cmd(), q(os.path.join(here, "workbench_brain.py")), lang, lang))
    if LANGUAGE.search(text) and not CODE_TOKEN.search(text):
        return ("Router: language of the buttons and questions. `%s %s set CODE` (ja, es ...; `auto` looks it up again); the buttons follow after this answer."
                % (py_cmd(), q(os.path.join(here, "workbench_lang.py"))))
    if HANDOFF.search(text):
        return "Router: session notes request. Follow the /handoff skill workflow."
    return ""


def pending_note(folder, key, prompt):
    """The "응" promise: a short yes right after the mode-switch offer runs the switch; any other prompt drops it."""
    path = os.path.join(folder, "router-%s.json" % key)
    if not key or not os.path.isfile(path):
        return ""
    from workbench_state import locked
    with locked(path):
        state = load(path)
        target = state.pop("pending_mode", None)
        if target is None:
            return ""
        save(path, state)
    if isinstance(target, str) and is_yes(prompt) and not NO.search(prompt):
        return switch_note(target, lang_of(prompt))
    return ""



def mode_note(folder, key, prompt):
    current = current_mode()
    target = next((m for m in ("document", "data", "research", "design", "coding") if m != current and MODES[m].search(prompt)), None)
    if target == "coding" and current == "default" and not ACTION.search(prompt):
        target = None  # without a mode, only a change request is offered coding: plain prompts stay free
    if not target or not key:
        return None
    path = os.path.join(folder, "router-%s.json" % key)
    from workbench_state import locked
    with locked(path):
        state = load(path)
        seen = state.get("nudged") if isinstance(state.get("nudged"), list) else []
        if target in seen:
            return None
        state.update(nudged=seen + [target], pending_mode=target)
        save(path, state)
    return SWITCH.format(m=target, c=current)


FILE_REF = re.compile(r"[\w./\\-]*[\w-]\.(?:py|pyw|ts|tsx|js|jsx|mjs|go|rs|java|kt|cs|rb|php|c|h|cpp|swift|sh|ps1|sql|html|css|vue)\b", I)
ITEMS = re.compile(r"(?m)^\s*(?:\d+[.)]|[-*])\s+\S")


# mode -> (what the scout does, what decides the result); other modes use the coding pair
TEAMS = {"data": ("profiles", "reviewer checks the method"), "document": ("gets facts", "reviewer checks sources"),
         "design": ("locates", "design_lint.py decides")}


def size_note(prompt, mode="default"):
    """A dispatch spec for an explicit multi-file or multi-part change request, else "" (a plain prompt costs 0 bytes).

    L2 signal: an action word plus 2+ named code files or 3+ list items. k comes from the Amdahl-style
    optimal_parallel_agents (p grows with the parts, coordination cost fixed). The team follows the mode:
    an agent that workbench_modes.AGENTS parks there is never suggested. At most 200 bytes."""
    if not ACTION.search(prompt) or asking(prompt):
        return ""
    files = {m.group(0).replace("\\", "/").lower() for m in FILE_REF.finditer(prompt)}
    parts = max(len(files), len(ITEMS.findall(prompt)) if len(ITEMS.findall(prompt)) >= 3 else 0)
    if parts < 2:
        return ""
    from workbench_math import escalation_model, optimal_parallel_agents
    from workbench_modes import AGENTS
    k = optimal_parallel_agents(min(0.9, 0.25 * parts), 0.12, 4)
    if "implementer" in AGENTS.get(mode, {}).get("off", ()):
        return ("L2 (%d parts): %s, cited, 10 lines each; you synthesize. Thin result: one %s retry, else ask."
                % (parts, "%d parallel web-readers (haiku)" % k if k > 1 else "one web-reader (haiku)",
                   escalation_model("web-reader", "haiku")))
    does, decides = TEAMS.get(mode, ("locates", "tests decide, no LLM review"))
    who = "%d implementers (sonnet), one file set each" % k if k > 1 else "one implementer"
    return ("L2 (%d parts): scout(haiku) %s, short plan, then %s; %s. Fails twice: %s reviewer diagnoses."
            % (parts, does, who, decides, escalation_model("reviewer")))


def flow_note(prompt, folder, key):
    """The team and the playbook for this kind of work (workbench_flow), once per kind, level and context window.

    Silent for questions, unknown work and one-step code changes outside the coding mode: those cost 0 bytes."""
    from workbench_flow import follow_up, library, note, plan
    book = library()
    if not key or not book:
        return ""
    command = "%s %s" % (py_cmd(), q(book))
    path = os.path.join(folder, "router-%s.json" % key)
    mode = current_mode()
    from workbench_state import locked
    with locked(path):
        state = load(path)
        seen = state.get("flow") if isinstance(state.get("flow"), list) else []
        last = state.get("domain") if state.get("domain") in MODES else ""
        result = plan(prompt, mode)
        after = follow_up(prompt) if not result or prompt.strip().endswith(("?", "？")) or len(prompt) < 25 else ""
        if after and (last or mode in MODES):
            ident = "%s:%s" % (last or mode, after)
            text = "Flow: %s on the last result. Steps: `%s show %s`." % (ident, command, ident)
        elif result:
            if result["level"] == "L1" and result["domain"] == "coding" and mode != "coding":
                return ""
            ident, text = "%s/%s" % (result["playbooks"][0], result["level"]), note(result, command)
            state["domain"] = result["domain"]
        else:
            return ""
        known = ident in seen
        state["flow"] = seen if known else (seen + [ident])[-40:]
        save(path, state)
    return "" if known else text


def route(prompt, folder, key):
    notes = []
    for pattern, note in ROUTES:
        if pattern is L3 and asking(prompt):
            continue
        if pattern.search(prompt):
            notes.append(note)
            break
    if not notes:
        sized = size_note(prompt, current_mode())
        try:
            flow = flow_note(prompt, folder, key)
        except Exception:  # without the library or the engine the plain size note still works
            flow = ""
        if flow or sized:
            notes.append(flow or sized)
    if REMEMBER.search(prompt) and current_mode() != "default":
        here = os.path.dirname(os.path.abspath(__file__))
        notes.append("This will hold later too: also store it with `%s %s save --mode %s --kind style|memory --text '...'` (`--mode common` when it is for all work)."
                     % (py_cmd(), q(os.path.join(here, "workbench_brain.py")), current_mode()))
    extra = None if asking(prompt) else mode_note(folder, key, prompt)  # a question needs no other mode
    if extra:
        notes.append(extra)
    return "\n".join(notes)


def main():
    off = {"router", "all"} & set(os.environ.get("WORKBENCH_DISABLED_HOOKS", "").replace(",", " ").split())
    try:
        from workbench_state import state_dir, state_key
        data = json.loads(sys.stdin.buffer.read())
        prompt = str(data["prompt"])[:4000]
        folder, key = state_dir(), state_key(data.get("session_id"))
        approved = reset_turn(folder, key, prompt) if key else False
        text = prompt.strip()
        if off or not text:
            return 0
        text = text[:4000]
        pend = pending_note(folder, key, text)  # also drops pending_mode on slash commands
        if text.startswith(("/", "<")):
            return 0
        from workbench_lang import learn
        learn(text)
        l3 = bool(L3.search(text)) and not asking(text)
        if key and l3:
            arm(folder, key, data, approved)
        direct = pend or command_note(text)
        if direct:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": direct}}))
            return 0
        from workbench_session import chosen_default
        if chosen_default():  # like a fresh install: no routing advice (the orchestrate guard is armed all the same)
            return 0
        try:
            from workbench_scope import vague
            if not {"scope", "all"} & set(os.environ.get("WORKBENCH_DISABLED_HOOKS", "").replace(",", " ").split()) and vague(text):  # the scope hook answers; only a large-work phrase also reaches the orchestrator
                note = L3_NOTE if l3 else ""
                if note:
                    print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": note}}))
                return 0
        except Exception:
            pass
        note = route(text, folder, key)
    except Exception:
        return 0
    if note:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": note}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
