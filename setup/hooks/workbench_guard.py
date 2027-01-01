#!/usr/bin/env python3
"""PreToolUse(Bash) hook: ask the user before commands that are hard to undo.

It only asks; it never approves anything. It is a guard against mistakes, not a
security boundary: a rewritten command can get past a pattern.
"""
import json
import os
import re
import sys

ASK = [
    (r"\brm\s+(-[a-zA-Z]*[rR][a-zA-Z]*|--recursive)\b", "recursive delete"),
    (r"\bgit\b[^;&|]*\spush\b[^;&|]*\s(--force(-with-lease)?(=\S*)?|--mirror|-[a-zA-Z]*f[a-zA-Z]*|\+\S+)(?=[\s;&|)]|$)", "force push"),
    (r"\bgit\b[^;&|]*\spush\b[^;&|]*\s(--delete|--prune|-d|:\S+)(?=[\s;&|)]|$)", "deleting a remote branch"),
    (r"\bgit\b[^;&|]*\sreset\b[^;&|]*--hard\b", "git reset --hard"),
    (r"\bgit\b[^;&|]*\s(stash\s+(drop|clear)|branch\s+(-D|--delete\s+--force|-d\s+-f))\b", "discarding work"),
    (r"\bgit\b[^;&|]*\sbranch\b(?=[^;&|]*\s(-[a-zA-Z]*f|--force\b))(?=[^;&|]*\s(-[a-zA-Z]*d|--delete\b))", "discarding work"),
    (r"\bgit\b[^;&|]*\sbranch\b[^;&|]*\s-[a-zA-Z]*D", "discarding work"),
    (r"\bgit\b[^;&|]*\s(reflog\s+(expire|delete)|filter-branch|filter-repo|update-ref\s+-d)\b", "discarding work"),
    (r"\bgit\b[^;&|]*\sworktree\s+remove\b[^;&|]*\s(-f|--force)\b", "discarding work"),
    (r"\bgit\s+clean\b[^;&|]*\s(-[a-zA-Z]*f|--force\b)", "git clean -f"),
    (r"\bfind\b[^;&|]*\s-delete\b", "find -delete"),
    (r"\bfind\b[^;&|]*\s-exec(dir)?\s+rm\b", "find -exec rm"),
    (r"\bfind\b[^;&]*\|\s*xargs(\s+-\S+(\s+(\d+|\{\}|%))?)*\s+(rm|unlink|shred)\b", "find -exec rm"),
    (r"\bcrontab\b[^;&|]*\s-[a-z]*r\b", "removing scheduled jobs"),
    (r"\bgit\s+checkout\b[^;&|]*\s(--|\.)(\s|$)", "discarding uncommitted changes"),
    (r"\bgit\s+checkout\s+(HEAD|[\w./-]*[~^])[\w~^]*\s+[^\s;&|-]", "discarding uncommitted changes"),
    (r"\bgit\s+restore\b(?![^;&|]*--staged)", "discarding uncommitted changes"),
    (r"\bgit\s+restore\b[^;&|]*\s(--worktree\b|-[a-zA-Z]*W)", "discarding uncommitted changes"),
    (r"\bgit\s+checkout\b[^;&|]*\s(-f|--force)(?=[\s;&|)]|$)", "discarding uncommitted changes"),
    (r"\bgit\s+switch\b[^;&|]*\s(-f|--force|--discard-changes)(?=[\s;&|)]|$)", "discarding uncommitted changes"),
    (r"\b(curl|wget)\b[^;&]*\|\s*(sudo\s+)?(ba|z)?sh\b", "running a downloaded script"),
    # an interpreter reading the download as its program (not `python3 -c "..."` parsing it)
    (r"\b(curl|wget)\b[^;&]*\|\s*(sudo\s+)?(python[\d.]*|perl|ruby|node)(\s+-)?\s*($|[;&|)])", "running a downloaded script"),
    (r"\b((ba|z)?sh|python[\d.]*|perl|ruby|node)\b[^;&|]*(<\(|\$\()\s*(curl|wget)\b", "running a downloaded script"),
    (r"\bdd\b[^;&|]*\bof=/dev/|\bmkfs(\.\w+)?\b|\bdiskutil\s+(erase|partition)", "overwriting a disk"),
    (r"\bshred\b|\bshutil\.rmtree\b", "recursive delete"),
    (r"\brsync\b[^;&|]*\s--delete", "sync that deletes files"),
    (r"\bsudo\s", "sudo"),
    # shell reads of secrets (permissions.deny Read(...) does not cover Bash)
    (r"(?<![\w.])\.env(?![\w.-]*example)(?!(\.[\w-]+)*\.(sample|template)(?![\w.-]))\b", "reading a secret file"),
    (r"(~|\$HOME|\$\{HOME\}|\$env:USERPROFILE|%USERPROFILE%|/(Users|home)/[\w.-]+|/root)[\\/]\.(ssh|aws|gnupg|netrc|git-credentials|npmrc|pypirc|kube[\\/]config|docker[\\/]config\.json|config[\\/]gh[\\/]hosts\.yml)\b", "reading a secret file"),
    # PowerShell and cmd (matched without regard to case)
    (r"(?i)\b(Remove-Item|ri|rm|del|erase|rd|rmdir)\b[^;&|]*\s-r(e(c(u(r(se?)?)?)?)?)?\b", "recursive delete"),
    (r"(?i)\b(del|erase|rd|rmdir)\b[^;&|]*\s/s\b", "recursive delete"),
    (r"(?i)\b(irm|iwr|Invoke-RestMethod|Invoke-WebRequest)\b[^;&]*\|\s*(iex|Invoke-Expression)\b", "running a downloaded script"),
    (r"(?i)\b(iex|Invoke-Expression)\b\s*\([^;&|]*\b(irm|iwr|Invoke-RestMethod|Invoke-WebRequest|DownloadString)\b",
     "running a downloaded script"),
    (r"(?i)\b(Get-ChildItem|gci|ls|dir)\b[^;&|]*\s-r(e(c(u(r(se?)?)?)?)?)?\b[^;&]*\|\s*(Remove-Item|ri|rm|del)\b",
     "recursive delete"),
    (r"(?i)\b(Format-Volume|Clear-Disk)\b|(?<![\w-])format(\.com)?\s+[a-z]:(?=[\s\\]|$)", "overwriting a disk"),
]


# reason: (why it is risky / what can be lost, the same in Korean, what to ask, the same in Korean)
WHY = {
    "recursive delete": (
        "Deletes a folder and everything in it, without the trash.", "폴더와 안의 모든 파일이 휴지통 없이 지워집니다.",
        "List what would be deleted first.", "무엇이 지워지는지 목록을 먼저 보여 줘"),
    "force push": (
        "Overwrites the remote history; commits others pushed can be lost.",
        "원격 저장소 기록을 덮어써서 다른 사람의 커밋이 사라질 수 있습니다.",
        "Which remote commits would be overwritten?", "원격에서 어떤 커밋이 덮어써지는지 알려 줘"),
    "deleting a remote branch": (
        "Removes a branch on the server; unmerged work on it can be lost.",
        "서버의 브랜치를 지워 합치지 않은 작업이 사라질 수 있습니다.",
        "Is this branch merged, and who uses it?", "이 브랜치가 합쳐졌는지, 누가 쓰는지 확인해 줘"),
    "git reset --hard": (
        "Throws away every uncommitted change and can drop commits.",
        "커밋하지 않은 수정이 모두 버려지고 커밋이 빠질 수 있습니다.",
        "What would I lose? Can we stash or commit first?", "무엇이 사라지는지, 먼저 stash나 커밋을 할 수 있는지 알려 줘"),
    "discarding work": (
        "Deletes stashes, branches, worktrees or history that may hold unfinished work.",
        "보관해 둔(stash) 수정, 작업 중인 브랜치나 작업 폴더, 기록이 지워집니다.",
        "Show what is inside before removing it.", "지우기 전에 안에 무엇이 있는지 보여 줘"),
    "git clean -f": (
        "Deletes files git does not track, such as new files or local settings.",
        "git이 관리하지 않는 새 파일과 로컬 설정이 지워집니다.",
        "Run a dry run (git clean -n) first.", "git clean -n 으로 지워질 파일을 먼저 보여 줘"),
    "find -delete": (
        "Deletes every file the search matches; a wrong condition removes too much.",
        "검색에 걸린 파일이 모두 지워져, 조건이 틀리면 너무 많이 지워집니다.",
        "Run it without -delete and show the matches.", "-delete 없이 실행해 대상 목록을 보여 줘"),
    "find -exec rm": (
        "Runs rm on every file the search matches; a wrong condition removes too much.",
        "검색에 걸린 파일마다 rm을 실행해, 조건이 틀리면 너무 많이 지워집니다.",
        "Show the matching files first.", "대상 파일 목록을 먼저 보여 줘"),
    "discarding uncommitted changes": (
        "Replaces your edited files with the saved version; the edits are lost.",
        "수정한 파일이 이전 버전으로 바뀌어 커밋하지 않은 내용이 사라집니다.",
        "Show the diff of what would be lost.", "사라질 변경 내용(diff)을 먼저 보여 줘"),
    "running a downloaded script": (
        "Runs code from the internet unread; it can change or steal anything you can access.",
        "인터넷에서 받은 코드를 읽지 않고 실행해, 파일 손상이나 정보 유출이 생길 수 있습니다.",
        "Download it only and explain what it does.", "먼저 내려받기만 하고 무슨 일을 하는지 설명해 줘"),
    "overwriting a disk": (
        "Writes over or erases a whole disk; all data on it can be lost.",
        "디스크 전체를 덮어쓰거나 지워 모든 데이터가 사라질 수 있습니다.",
        "Which disk exactly, and is there a backup?", "정확히 어느 디스크인지, 백업이 있는지 확인해 줘"),
    "sync that deletes files": (
        "Deletes files at the destination that the source does not have.",
        "원본에 없는 파일이 대상 폴더에서 지워집니다.",
        "Run it with --dry-run first.", "--dry-run 으로 먼저 결과를 보여 줘"),
    "sudo": (
        "Runs with administrator rights; a mistake can break the whole computer.",
        "관리자 권한으로 실행되어, 실수하면 컴퓨터 전체에 영향을 줍니다.",
        "Why is sudo needed? Is there a way without it?", "sudo가 왜 필요한지, 없이 할 방법이 있는지 알려 줘"),
    "reading a secret file": (
        "Passwords or keys would be shown to the AI and saved in the chat record.",
        "비밀번호나 키가 AI에게 전달되고 대화 기록에 남을 수 있습니다.",
        "Can you check it without printing the values?", "값을 출력하지 않고 확인할 수 있는지 알려 줘"),
    "destructive SQL": (
        "Drops or empties tables or columns, or changes or deletes every row; the data may not come back.",
        "DB의 테이블이나 열이 삭제되거나, 모든 행이 지워지거나 바뀌어 복구가 어려울 수 있습니다.",
        "Which database is this, and is there a backup?", "어느 DB인지, 백업이 있는지 확인해 줘"),
    "resetting the database": (
        "Drops or empties the database (often to rebuild it); the data in it is lost.",
        "DB를 지우거나 비워(다시 만들기 포함) 안의 데이터가 사라집니다.",
        "Which database does this point to?", "어느 DB를 가리키는지 알려 줘"),
    "database downgrade": (
        "Reverts migrations; dropped columns and tables lose their data.",
        "마이그레이션을 되돌려, 삭제되는 열과 테이블의 데이터가 사라집니다.",
        "Show what the downgrade removes (--sql).", "--sql 로 무엇이 지워지는지 보여 줘"),
    "terraform destroy": (
        "Deletes the real cloud resources, including databases and their data.",
        "DB와 데이터를 포함한 실제 클라우드 자원이 삭제됩니다.",
        "Show terraform plan -destroy first.", "terraform plan -destroy 결과를 먼저 보여 줘"),
    "kubectl delete": (
        "Removes resources from the cluster; a running service can stop or lose data.",
        "클러스터의 자원이 삭제되어 서비스가 멈추거나 데이터가 사라질 수 있습니다.",
        "Run it with --dry-run=server first. Which cluster is this?", "--dry-run=server 로 먼저, 어느 클러스터인지 알려 줘"),
    "docker system prune -a": (
        "Removes every unused image, container and network on this computer.",
        "이 컴퓨터에서 쓰지 않는 이미지, 컨테이너, 네트워크가 모두 지워집니다.",
        "Show docker system df first.", "docker system df 로 먼저 보여 줘"),
    "deleting docker volumes": (
        "Deletes docker volumes; a database kept in one is lost.",
        "도커 볼륨이 지워져, 그 안에 있던 DB 데이터가 사라집니다.",
        "Show docker volume ls and what each volume holds first.", "docker volume ls 로 무엇이 들어 있는지 먼저 보여 줘"),
    "removing scheduled jobs": (
        "Deletes every scheduled job of this user, without a copy.",
        "이 사용자의 예약 작업(cron)이 사본 없이 모두 지워집니다.",
        "Save crontab -l to a file first.", "crontab -l 결과를 먼저 파일로 저장해 줘"),
    "deleting cloud resources": (
        "Deletes real cloud resources or repositories; their data may not come back.",
        "실제 클라우드 자원이나 저장소가 삭제되어 데이터를 되살리지 못할 수 있습니다.",
        "Which account is this, and what exactly would be deleted?", "어느 계정인지, 정확히 무엇이 지워지는지 알려 줘"),
    "publishing a package": (
        "Makes the package public; a published version cannot be replaced.",
        "패키지가 공개되며, 한 번 올린 버전은 바꿀 수 없습니다.",
        "Do a dry run and list the files it includes.", "dry run으로 올라갈 파일 목록을 보여 줘"),
    "deploying": (
        "Changes or removes what is running live; users are affected at once.",
        "실제 서비스가 바뀌거나 삭제되어 사용자에게 바로 영향이 갑니다.",
        "Which environment is this? Show a diff or preview first.", "어느 환경인지 알려 주고 diff나 preview를 먼저 보여 줘"),
    "printing environment variables": (
        "Tokens and passwords in the environment would be shown to the AI and saved in the chat record.",
        "환경 변수의 토큰과 비밀번호가 AI에게 전달되고 대화 기록에 남을 수 있습니다.",
        "Can you check only the one variable, without its value?", "값 없이 필요한 변수 하나만 확인해 줘"),
    "printing a secret variable": (
        "The value of a token or password would be shown to the AI and saved in the chat record.",
        "토큰이나 비밀번호 값이 AI에게 전달되고 대화 기록에 남을 수 있습니다.",
        "Can you check only that it is set, without printing it?", "값을 출력하지 말고 설정됐는지만 확인해 줘"),
    "draining a node": (
        "Stops new work on a cluster node, and drain also evicts its pods; services can be disrupted.",
        "클러스터 노드에 새 작업이 배치되지 않고, drain은 실행 중인 pod도 내보내 서비스가 끊길 수 있습니다.",
        "Which cluster and node is this, and where will the pods go?", "어느 클러스터의 어느 노드인지, pod가 어디로 옮겨지는지 알려 줘"),
}


def explain(reason):
    en, ko, ask, ask_ko = WHY.get(reason, ("This can be hard to undo.", "되돌리기 어려울 수 있습니다.",
                                           "Explain this command first.", "이 명령을 먼저 설명해 줘"))
    try:
        from workbench_lang import current
        korean = current() == "ko"
    except Exception:  # a warning must come out in any case
        korean = False
    if korean:
        return 'Workbench guard: %s. %s 잘 모르면 No를 누르고 "%s"라고 물어보세요.' % (reason, ko, ask_ko)
    return 'Workbench guard: %s. %s If unsure, choose No and ask Claude: "%s"' % (reason, en, ask)


# Commands that run text as code. If one appears anywhere, quoted text and
# heredocs may be executed, so the whole command is checked as written.
EXECUTES_TEXT = re.compile(
    r"(?i)\b(bash|sh|zsh|eval|ssh|trap|xargs|source|pwsh|powershell|cmd|iex|Invoke-Expression)\b|\s-c\b")

# rm -r on a path inside these temp folders does not ask.
# $TMPDIR may be unset (then $TMPDIR/home is /home), so only the form that stops in that case counts.
TEMP = re.compile(r"""^["']?(/tmp/|/private/tmp/|/var/folders/|\$\{TMPDIR:\?\}/)[^*'"\s]""")

QUOTED = r"'[^']*'|\"(?:[^\"\\]|\\.)*\""
# text before a word that is run as a program (or is a git subcommand)
RUNS_NEXT = re.compile(
    r"""(?:(?:^|[;&|({\n`])[ \t]*(?:(?:(?:sudo|doas|env|nohup|command|exec|builtin|time|nice|setsid|xargs|then|do|else)"""
    r"""(?:[ \t]+-[\w-]+)*|[A-Za-z_]\w*=[^\s;&|'"]*)["']?[ \t]+)*|\bgit(?:\.exe)?["']?[ \t]+)$""")


def _unquote(m):
    """"rm" -> rm where the word is run; quoted arguments and messages stay quoted."""
    quoted = m.group(0)
    if (re.fullmatch(r"""["'][\w.\\/:-]+["']""", quoted)
            and RUNS_NEXT.search(m.string[max(m.start() - 200, 0):m.start()])):
        return quoted[1:-1]
    return quoted


def _blank(m):
    """A double-quoted string holding $( or ` runs code, and one holding $HOME
    expands to a real path, so those are kept; other quoted text is blanked."""
    quoted = m.group(0)
    if _unquote(m) != quoted:
        return _unquote(m)
    if re.fullmatch(r"""["'][+:-][\w=+./:-]*["']""", quoted):
        return quoted[1:-1]  # git push "--force" is still a flag
    if re.fullmatch(r"""["'][^"'$`]*[\\/]git(\.exe)?["']""", quoted):
        return "git"  # & "C:\\Program Files\\Git\\bin\\git.exe" push
    if quoted[0] == '"' and re.search(r"\$\(|`|\$\{?HOME\b", quoted):
        return quoted
    return quoted[0] * 2


# Quoted strings, escapes, comments and here-strings are matched first, so a << inside them opens nothing.
SHELL_TOKEN = re.compile(
    r"""'[^']*'|"(?:[^"\\]|\\.)*"|\\.|(?<![^\s;&|()])#[^\n]*|<<<|<<-?[ \t]*\\?(['"]?)(\w+)\1|\n""")
# A heredoc on a line naming one of these is a program, not data.
INTERPRETER = re.compile(r"(?<![^\s;&|(/])(python[\d.]*|(ba|z)?sh|node|ruby|perl)(?![^\s;&|()<>])")


def split_heredocs(command):
    """(the command without heredoc bodies, the bodies an interpreter runs as code)."""
    out, code, tags, pos, start = [], [], [], 0, 0
    while True:
        m = SHELL_TOKEN.search(command, pos)
        if not m:
            break
        pos = m.end()
        if m.group(2):
            tags.append(m.group(2))
        elif m.group(0) == "\n" and tags:
            end = command.find("\n", pos)
            opener = command[command.rfind("\n", 0, m.start()) + 1:m.start()]
            runs = INTERPRETER.search(opener)
            out.append(command[start:pos])
            while tags and pos <= len(command):
                end = command.find("\n", pos)
                end = len(command) if end < 0 else end
                line = command[pos:end]
                if line.strip() == tags[0]:
                    tags.pop(0)
                    out.append(line + "\n")
                elif runs:
                    code.append(line)
                pos = end + 1
            start = pos
    out.append(command[start:])
    return "".join(out), "\n".join(code)


def strip_data(command):
    """Blank out text that is data, not commands: heredoc bodies, quoted strings, # comments."""
    text = split_heredocs(command)[0]
    # one left-to-right pass, so a kept string never shifts which quotes pair up
    text = re.sub(QUOTED, _blank, text)
    return re.sub(r"(^|\s)#[^\n]*", r"\1", text)


def temp_only(command):
    """True if every recursive rm in the command targets only temp-folder paths."""
    checked = 0
    for segment in re.split(r"[;&|\n]+", command):
        words = segment.split()
        if "rm" not in words or not re.search(ASK[0][0], segment):
            continue
        targets = [w for w in words[words.index("rm") + 1:] if not w.startswith("-")]
        if not targets or not all(TEMP.match(w) and ".." not in w for w in targets):
            return False
        checked += 1
    # every rm -r must be a plain one checked above (not one hidden in $(...) etc.)
    return checked > 0 and checked == len(re.findall(ASK[0][0], command))


# --- checks that need the program name and its arguments, not just a pattern ---
# Quoted text stays one word, so `echo "kubectl delete"` is only an echo.

HEREDOC = re.compile(r"""<<-?[ \t]*\\?(['"]?)([A-Za-z_][\w.-]*)\1""")


# A live (not single-quoted, not escaped) expansion of a variable whose value is secret.
# ${#X} (length) and ${X:+set} (presence) do not show the value.
SHELL_VAR = re.compile(r"\$(\{)?((?i:env):)?([A-Za-z_]\w*)(?!\w)(?!\.Length\b)(?(1)(?!:?\+))")
PERCENT_VAR = re.compile(r"%([A-Za-z_]\w*)%")
SECRET_PART = re.compile(r"(API|APP|ACCESS|SECRET|PRIVATE)?KEYS?|\w*TOKENS?|\w*SECRETS?(KEY)?|\w*PASSW\w*"
                         r"|\w*CREDENTIALS?|O?AUTH(TOKEN|KEY)?|DSN")
BARE_ENV = re.compile(r"(?i)\$\{?env:\w+\}?")
# MAX_TOKENS, TOKEN_LIMIT or CONTEXT_TOKENS count tokens. Every other word of the name has to be
# listed here, so API_TOKENS or SECRET_TOKEN_LIMIT is still a secret.
COUNT_WORDS = {"MAX", "MIN", "NUM", "LIMIT", "COUNT", "BUDGET", "TOTAL"}
KIND_WORDS = {"CONTEXT", "INPUT", "OUTPUT", "THINKING", "PROMPT", "COMPLETION"}
OTHER_WORDS = {"MCP", "CLAUDE", "CODE", "ANTHROPIC", "OPENAI", "LLM", "MODEL", "TOOL", "NEW", "CHUNK",
               "RESERVED", "WINDOW"}
# A lower-case $key or $token is usually a script's own variable; these names are not.
LOWER_SECRET = re.compile(r"passw|secret|credential|apikey|(api|app|access|auth|private|refresh)(key|token)")
LOWER_OWNERS = {"api", "app", "access", "auth", "private", "client", "refresh", "bearer", "session",
                "hf", "gh", "github", "gitlab", "npm", "pypi", "openai", "anthropic", "aws", "azure", "slack"}

GETENV = re.compile(r"(?i)\[(system\.)?environment\]::getenvironmentvariable")
GETENV_ARG = re.compile(r"""\(\s*(['"])(\w+)\1\s*(?:,[^()]*)?\)""")
# what may stand before the call for its value to reach the screen (not `$x =` or `if (`)
GETENV_SHOWN = re.compile(r"(?i)\s*(?:(?:write(?:-(?:output|host|information|warning|error))?|echo)\b.*)?"
                          r"[\s(]*(?:\[string\])?\s*")
GETENV_TESTED = re.compile(r"(?i)[\s)]*(\.(Length|StartsWith|Contains)\b|-(eq|ne|match|like|not\w+)\b)")
# a backtick body, up to the first backtick that is not escaped
BACKTICKED = re.compile(r"((?:\\.|[^\\`])*)`", re.S)


def token_count(name):
    parts = set(name.upper().split("_"))
    words = parts - {"TOKEN", "TOKENS"}
    return (words != parts and words <= COUNT_WORDS | KIND_WORDS | OTHER_WORDS
            and bool(words & COUNT_WORDS or ("TOKENS" in parts and words & KIND_WORDS)))


def lower_secret(name):
    parts = set(name.lower().split("_"))
    return bool(any(LOWER_SECRET.search(p) for p in parts)
                or (parts & LOWER_OWNERS and parts & {"key", "keys", "token", "tokens"}))


def secret_name(name):
    if token_count(name):
        return False
    parts = name.upper().split("_")
    return parts[-1] not in ("SOCK", "PATH", "FILE", "DIR") and any(SECRET_PART.fullmatch(p) for p in parts)


def secret_mark(s, i):
    """"$" or "%" if a secret variable is expanded at s[i], else ""."""
    if s[i] == "$":
        m = SHELL_VAR.match(s, i)
        # lower-case $key or $token is a script's own variable, not an environment secret
        found = (m and secret_name(m.group(3))
                 and (m.group(2) or m.group(3) == m.group(3).upper() or lower_secret(m.group(3))))
    else:
        m = PERCENT_VAR.match(s, i)
        found = m and secret_name(m.group(1))
    return s[i] if found else ""


class Word(str):
    live = ""  # the kinds of secret expansion in this word


class Words(list):
    quiet = False  # stdout goes to a file
    level = 0  # how many $( ) deep; its output is captured, not shown
    grouped = False  # inside parentheses
    getenv = False  # reads a secret through [Environment]::GetEnvironmentVariable


def parse(s, pipelines, i=0, closer="", depth=0):
    """Reads shell text into pipelines of (words, stdin texts); returns where it stopped."""
    pipeline, words, stdin, buf, heredocs = [], Words(), [], None, []
    redirect, parens, n = None, 0, len(s)
    live = set()

    def add(text):
        nonlocal buf
        buf = [] if buf is None else buf
        buf.append(text)

    def end_word():
        nonlocal buf, redirect
        if buf is not None:
            text = "".join(buf)
            if live:
                text = Word(text)
                text.live = "".join(live)
                live.clear()
            if redirect == "<<<":
                stdin.append(text)
            elif redirect == ">":
                words.quiet = words.quiet or not re.fullmatch(r"\d+|-|/dev/(stdout|stderr|tty|fd/[12])|/proc/self/fd/[12]", text)
            elif redirect != "2>":
                words.append(text)
            buf, redirect = None, None

    def end_command(piped=False):
        nonlocal words, stdin, pipeline, redirect
        end_word()
        if words or stdin:
            words.level = depth
            words.grouped = parens > 0
            pipeline.append((words, stdin))
            words, stdin = Words(), []
        redirect = None
        if not piped and pipeline:
            pipelines.append(pipeline)
            pipeline = []

    def substitute(start, end_mark, mark="$"):
        add("$()")
        end, shown = captured(s, pipelines, start, end_mark, depth)
        if shown and mark:  # the secret becomes part of this word
            live.add(mark)
        return end

    while i < n:
        c, pair = s[i], s[i:i + 2]
        if c == closer and (c != ")" or not parens):
            i += 1
            break
        if c == "\\":
            nxt = s[i + 1:i + 2]
            if nxt != "\n":  # a backslash before a letter or dot is kept: Windows paths
                add(pair if nxt.isalnum() or nxt == "." else nxt or c)
            i += 2
        elif c == "'":
            end = s.find("'", i + 1)
            end = n if end < 0 else end
            add(s[i + 1:end])
            i = end + 1
        elif c == '"':
            add("")
            i += 1
            while i < n and s[i] != '"':
                if s[i] == "\\" and i + 1 < n:
                    add(s[i + 1] if s[i + 1] in '"\\$`' else s[i:i + 2])
                    i += 2
                elif s[i:i + 2] == "$(":
                    i = substitute(i + 2, ")")
                elif s[i] == "`" and s.find("`", i + 1) >= 0:
                    i = substitute(i + 1, "`")
                else:
                    if s[i] in "$%":
                        live.update(secret_mark(s, i))
                    add(s[i])
                    i += 1
            i += 1
        elif pair in ("$(", "<(", ">("):
            if pair == ">(" and redirect == ">" and buf is None:
                redirect = None  # > >(cat) still ends on the screen
            i = substitute(i + 2, ")", {"$(": "$", "<(": "<", ">(": ""}[pair])
        elif c == "`":
            if s[i + 1:i + 2].isspace() or s.find("`", i + 1) < 0:  # PowerShell line continuation
                i += 2
            else:
                i = substitute(i + 1, "`")
        elif c == "#" and buf is None:
            end = s.find("\n", i)
            i = n if end < 0 else end
        elif c in " \t\r":
            end_word()
            i += 1
        elif c == "<":
            end_word()
            m = HEREDOC.match(s, i)
            if s.startswith("<<<", i):
                redirect, i = "<<<", i + 3
            elif m:
                expands = not m.group(1) and "\\" not in m.group(0)  # <<'EOF' and <<\EOF do not
                heredocs.append((m.group(2), stdin, expands))
                i = m.end()
            else:
                i += 1  # `< file` is read, so the file stays an argument
        elif c == ">" or pair == "&>":
            fd = None
            if buf is not None and "".join(buf).isdigit():
                fd, buf = "".join(buf), None
            end_word()
            i += 1
            while i < n and s[i] in ">&|":
                i += 1
            redirect = ">" if fd in (None, "1") else "2>"
        elif c == "\n":
            end_word()
            i += 1
            for tag, target, expands in heredocs:
                body = []
                while i < n:
                    end = s.find("\n", i)
                    end = n if end < 0 else end
                    line, i = s[i:end], end + 1
                    if line.strip() == tag:
                        break
                    body.append(line)
                text = "\n".join(body)
                target.append(expanded(text, pipelines, depth) if expands else text)
            heredocs = []
            if words or stdin:  # otherwise the line ended with a pipe
                end_command()
        elif c == "|" and pair != "||":
            end_command(piped=True)
            i += 2 if pair == "|&" else 1
        elif c == "(" and buf is not None and GETENV.fullmatch("".join(buf)) and GETENV_ARG.match(s, i):
            m = GETENV_ARG.match(s, i)
            start = i - len("".join(buf))
            prefix = re.split(r"[;\n{}|&]|\$\(", s[max(start - 200, 0):start])[-1]
            if (secret_name(m.group(2)) and GETENV_SHOWN.fullmatch(prefix)
                    and not GETENV_TESTED.match(s, m.end())):
                words.getenv = True
            add(m.group(0))
            i = m.end()
        elif c in ";&|()":
            end_command()
            parens += {"(": 1, ")": -1}.get(c, 0)
            i += 1
        else:
            if c in "$%":
                live.update(secret_mark(s, i))
            add(c)
            i += 1
    end_command()
    return i


def captured(s, pipelines, start, end_mark, depth):
    """Parses the substitution at s[start]: (where it ends, whether it outputs a secret)."""
    if depth >= 20:
        return start, False
    before = len(pipelines)
    m = BACKTICKED.match(s, start) if end_mark == "`" else None
    if m:  # unescaping first lets \`nested\` backticks be read at any depth
        parse(re.sub(r"\\([`$\\])", r"\1", m.group(1)), pipelines, 0, "", depth + 1)
        end = m.end()
    else:
        end = parse(s, pipelines, start, end_mark, depth + 1)
    shown = any(prints_secret(p, k) for p in pipelines[before:] if p[0][0].level == depth + 1
                for k in range(len(p)))
    return end, shown


def expanded(body, pipelines, depth):
    """An unquoted heredoc body, marked if the shell puts a secret into it."""
    i, found = 0, False
    while i < len(body):
        if body[i] == "\\":
            i += 2
        elif body[i:i + 2] == "$(" or (body[i] == "`" and body.find("`", i + 1) >= 0):
            tick = body[i] == "`"
            i, shown = captured(body, pipelines, i + (1 if tick else 2), "`" if tick else ")", depth)
            found = found or shown
        else:
            found = found or (body[i] == "$" and bool(secret_mark(body, i)))
            i += 1
    if not found:
        return body
    text = Word(body)
    text.live = "$"
    return text


ASSIGNMENT = re.compile(r"^[A-Za-z_]\w*\+?=")
KEYWORDS = {"if", "then", "else", "elif", "do", "while", "until", "!", "{", "}", "time", "coproc"}
# commands that run the command after them: {name: options that take a value}
WRAPPERS = {"sudo": "-u -g -h -p -C -U -r -t", "doas": "-u -C", "env": "-u -C --unset --chdir", "command": "",
            "builtin": "", "exec": "", "nohup": "", "nice": "-n", "ionice": "-c -n", "timeout": "-s -k",
            "stdbuf": "-i -o -e", "setsid": "", "winpty": "", "npx": "-p --package", "bunx": "",
            "uvx": "--from --with -p --python",
            "xargs": "-I -n -P -d -L -s -E"}
SHELLS = {"bash", "sh", "zsh", "dash", "ksh", "pwsh", "powershell", "cmd", "su"}
DB_CLIENTS = {"psql", "mysql", "mariadb", "sqlite3", "sqlite", "sqlcmd", "invoke-sqlcmd", "mysqlsh", "clickhouse",
              "clickhouse-client", "cockroach", "duckdb", "usql", "snowsql", "redis-cli", "mongosh", "mongo"}
# Double-quoted, $$ and backtick text is matched so that a quote or -- inside it opens nothing; it is kept.
SQL_NOISE = re.compile(
    r"""("(?:\\.|""|[^"\\])*"|`[^`]*`|\$\$.*?\$\$)|'(?:\\.|''|[^'\\])*'|--[^\n]*|/\*.*?\*/""", re.S)
SQL_DROP = re.compile(r"(?i)\bdrop\s+((temporary|temp)\s+)?(table|database|schema)\b|\bdrop\s+(column|owned)\b|\btruncate\b(?!\s*\()")
SQL_DELETE = re.compile(r"(?i)\bdelete\s+((low_priority|quick|ignore)\s+)*((?!on\b)[\w.*]+\s+)?from\b")
# anchored to the start of a statement: ON UPDATE SET and ON CONFLICT DO UPDATE SET are not this
SQL_UPDATE = re.compile(r"""(?i)^\s*update\s+(only\s+)?[\w."`\[\]]+(\s+(as\s+)?\w+)?\s+set\b""")
READERS = {"cat", "head", "tail", "less", "more", "bat", "batcat", "tac", "nl", "strings", "xxd", "od", "hexdump",
           "base64", "cut", "sort", "uniq", "grep", "egrep", "fgrep", "rg", "sed", "awk", "gawk", "jq", "yq",
           "get-content", "gc", "type", "select-string", "sls", "findstr", "format-hex", "openssl", "tr"}
# package runners that may be followed directly by a tool name
RUNNABLE = {"prisma", "vercel", "firebase", "cdk", "supabase"}
PROC_ENV = re.compile(r"^/proc/[^/]+/environ$")
PATTERN_FIRST = {"grep", "egrep", "fgrep", "rg", "sed", "awk", "gawk", "jq", "yq", "select-string", "sls", "findstr"}
SECRET_FILE = re.compile(r"(?i)^(.*\.pem\*?|.*\.(key|pfx|p12|jks|kdbx)|id_(rsa|dsa|ecdsa|ed25519)|credentials\.json"
                         r"|\.envrc|service-account[\w.*-]*\.json)$")
PRINTERS = {"echo", "printf", "print", "write-output", "write-host", "write", "write-information",
            "write-warning", "write-error"}
# programs that show (part of) what is piped into them
SHOWS_INPUT = (READERS - {"openssl"}) | {"tee", "rev", "column", "fold", "out-host", "out-string", "out-default",
                                         "select-object", "format-list", "format-table"}
# translation files can be named *.key; these folders or prefixes are not treated as secrets
# .env read through quotes or in another letter case, which the pattern above does not see
ENV_FILE = re.compile(r"(?i)^\.env(?![\w.-]*(example|sample|template))(\.[\w.-]+)?\*?$")
I18N_KEY = re.compile(r"(?i)(^|[\\/])(i18n|locales?|lang|translations|messages)([\\/.].*)?\.key$")
ENV_DRIVE = re.compile(r"(?i)^env:([\\/]*$|.*\*)")


def program(word):
    """'/usr/bin/Terraform.exe' -> 'terraform', 'prisma@5' -> 'prisma'."""
    name = re.split(r"[\\/]", word)[-1].lower()
    name = re.sub(r"\.(exe|cmd|bat)$", "", name)
    return name.split("@")[0] or name


def resolve(words):
    """(program, arguments), looking past assignments and wrappers such as sudo, env or npx."""
    i = 0
    while i < len(words):
        if words[i] in KEYWORDS or ASSIGNMENT.match(words[i]):
            i += 1
            continue
        name, after = program(words[i]), words[i + 1:i + 2]
        if name == "command" and after in (["-v"], ["-V"]):
            break  # only looks the command up
        if name in WRAPPERS:
            j = i + 1
            while j < len(words) and (words[j].startswith("-") or ASSIGNMENT.match(words[j])):
                j += 2 if words[j] in WRAPPERS[name].split() else 1
            j += name == "timeout"  # the duration
            if j >= len(words):
                return name, words[i + 1:]
            i = j
        elif ((name in ("poetry", "uv", "pipenv", "pdm", "pipx") and after == ["run"])
              or (name == "uv" and words[i + 1:i + 3] == ["tool", "run"])
              or (name in ("npm", "pnpm", "yarn", "bun", "bundle") and after and after[0] in ("exec", "dlx", "x"))):
            j = i + (3 if after == ["tool"] else 2)
            while j < len(words) and words[j].startswith("-"):
                if words[j] in ("-c", "--call") and name == "npm":
                    return "sh", ["-c", "".join(words[j + 1:j + 2])]
                j += 2 if words[j] in ("-p", "--package", "-w", "--workspace", "--filter", "--from", "--with",
                                       "--spec", "--python") else 1
            if j >= len(words):
                return name, words[i + 1:]
            i = j
        elif name in ("pnpm", "yarn", "bun") and after and after[0] in RUNNABLE:
            i += 1
        elif re.match(r"(python[\d.]*|py)$", name) and "-m" in words[i + 1:]:
            i = words.index("-m", i + 1) + 1
        else:
            return name, words[i + 1:]
    return "", []


def positionals(args, valued=""):
    """Arguments that are not options or the value of a listed option."""
    out, skip, valued = [], False, valued.split()
    for a in args:
        if skip or a.startswith("-"):
            skip = not skip and a in valued
        else:
            out.append(a)
    return out


def dry_run(args):
    return any(a == "--dry-run" or (a.startswith("--dry-run=") and a[10:] not in ("false", "none")) for a in args)


def destructive_sql(chunks):
    for chunk in chunks:
        sql = SQL_NOISE.sub(lambda m: m.group(1) or " ", re.sub(r"^(-[ceqQ]|--\w+=)", "", chunk))
        for statement in sql.split(";"):
            if SQL_DROP.search(statement):
                return True
            if (SQL_DELETE.search(statement) or SQL_UPDATE.search(statement)) and not re.search(r"(?i)\bwhere\b", statement):
                return True
    return False


def secret_read(name, args):
    if name == "openssl":  # certificates are public; only commands that print private keys
        if args[:1] and args[0] in ("rsa", "pkey", "ec", "dsa", "pkcs8", "pkcs12") and "-in" in args[:-1]:
            files = [args[args.index("-in") + 1]]
        else:
            return False
    elif name in PATTERN_FIRST:
        files = positionals(args, "-e -f -A -B -C -m -d -g -t --glob --type --include --exclude -Pattern -pattern")
        if name == "findstr":
            files = [f for f in files if not re.match(r"/[A-Za-z](:.*)?$", f)]
        if not any(a in ("-e", "-f") or a.lower() == "-pattern" or a.startswith("--regexp") for a in args):
            files = files[1:]  # the first one is the search pattern or script
    else:
        files = positionals(args)
    named = [(f, re.split(r"[\\/]", f)[-1]) for f in files]
    return any(ENV_FILE.match(base) or (SECRET_FILE.match(base) and not I18N_KEY.search(f)) for f, base in named)


# {program: (options that take a value, subcommands that change what is live)}

def verbs_run(args):
    """True for `npm run NAME`, not for `npm publish` (which has its own reason)."""
    return bool({"run", "run-script"} & set(args[:3]))


DEPLOYS = {
    "fly": ("-a --app -c --config", "deploy"),
    "flyctl": ("-a --app -c --config", "deploy"),
    "firebase": ("-P --project --only --except --config --token", "deploy"),
    "helm": ("-n --namespace --kube-context --kubeconfig", "upgrade install uninstall delete rollback"),
    "wrangler": ("-c --config -e --env", "deploy publish delete"),
    "serverless": ("-s --stage -r --region -c --config", "deploy remove"),
    "kubectl": ("-n --namespace --context --kubeconfig --cluster --user -s --server --token", "apply"),
    "oc": ("-n --namespace --context --kubeconfig --cluster --user -s --server --token", "apply"),
    "pulumi": ("-s --stack -C --cwd", "up update destroy"),
    "cdk": ("--profile --app -a -c --context", "deploy destroy"),
}


def deploys(name, args):
    if dry_run(args):
        return False
    if name == "vercel":
        return bool({"--prod", "--production", "--target=production"} & set(args)) or (
            "--target" in args[:-1] and args[args.index("--target") + 1] == "production")
    if name == "netlify":
        return "deploy" in args and bool({"--prod", "-p", "--prodIfUnlocked", "--prod-if-unlocked"} & set(args))
    if name == "gcloud":
        return "deploy" in positionals(args, "--project --region --zone --account")
    valued, verbs = DEPLOYS.get(name, ("", ""))
    return bool(set(positionals(args, valued)[:1]) & set(verbs.split()))


def tool_reason(name, args):
    """The reason to ask for one program call other than a database client."""
    if name in READERS and not any(a.lower().startswith("env:") for a in args):
        if any(PROC_ENV.match(a) for a in args):
            return "printing environment variables"
        return "reading a secret file" if secret_read(name, args) else None
    if name == "printenv":
        asked = positionals(args)
        if not {"--help", "--version"} & set(args) and (
                not asked or any(re.search(r"(?i)key|token|secret|passw|credential|url|dsn|pwd", a)
                                 and a not in ("PWD", "OLDPWD") and not token_count(a) for a in asked)):
            return "printing environment variables"
    if name == "env" and not {"--help", "--version"} & set(args):
        return "printing environment variables"  # resolve() only returns env when it runs no command
    if name == "set" and not args:
        return "printing environment variables"  # `set -e` and `set X=1` have arguments
    if name in ("export", "declare", "typeset") and all(a.startswith("-") for a in args):
        flags = "".join(args)
        if not args or "p" in flags or (name != "export" and "x" in flags):
            return "printing environment variables"
    if name in ("get-childitem", "gci", "ls", "dir", "get-item", "gi") and any(ENV_DRIVE.match(a) for a in args):
        return "printing environment variables"
    if name in ("get-childitem", "gci", "get-item", "gi", "get-content", "gc", "cat", "type") and any(
            re.match(r"(?i)env:[\\/]?\w*(key|token|secret|passw|credential)\w*$", a)
            and not token_count(re.split(r"[:\\/]", a)[-1]) for a in args):
        return "printing environment variables"
    if re.match(r"\[(system\.)?environment\]::getenvironmentvariables$", name):
        return "printing environment variables"
    if {"--help", "-h"} & set(args):
        return None
    verbs = positionals(args)
    if name in ("rails", "rake"):
        if any(re.match(r"db:(drop|reset|migrate:reset|schema:load)(:\w+)?$", v) for v in verbs):
            return "resetting the database"
        if any(re.match(r"db:rollback(:\w+)?$", v) for v in verbs):
            return "database downgrade"
    if re.match(r"(php[\d.]*|artisan)$", name) and {"migrate:fresh", "migrate:refresh", "migrate:reset",
                                                   "db:wipe"} & set(verbs):
        return "resetting the database"
    if (name, verbs[:1]) in (("flyway", ["clean"]), ("liquibase", ["drop-all"]), ("liquibase", ["dropAll"]),
                             ("typeorm", ["schema:drop"]), ("sequelize", ["db:drop"]), ("sequelize-cli", ["db:drop"])):
        return "resetting the database"
    if name in ("sequelize", "sequelize-cli") and "db:migrate:undo:all" in verbs:
        return "database downgrade"
    if name == "dotnet" and verbs[:3] == ["ef", "database", "drop"] and "--dry-run" not in args:
        return "resetting the database"
    if re.match(r"(python[\d.]*|py|manage\.py|django-admin)$", name) and "migrate" in args and "zero" in args:
        return "database downgrade"
    django = [name, *args]
    if re.match(r"(python[\d.]*|py|manage\.py|django-admin)$", name) and any(
            program(a) in ("manage.py", "django-admin") and django[k + 1:k + 2] == ["flush"]
            for k, a in enumerate(django)):
        return "resetting the database"
    if name == "supabase" and positionals(args, "--workdir --profile")[:2] == ["db", "reset"]:
        return "resetting the database"
    if deploys(name, args):
        return "deploying"
    if name == "prisma":
        verbs = positionals(args, "--schema")[:2]
        if verbs == ["migrate", "reset"] or (verbs == ["db", "push"] and "--force-reset" in args):
            return "resetting the database"
    if name == "alembic" and "downgrade" in positionals(args, "-c -n -x -m --config --name") and "--sql" not in args:
        return "database downgrade"
    if name in ("terraform", "tofu", "terragrunt"):
        verbs = positionals(args)
        if verbs[:1] in (["run"], ["run-all"]):
            verbs = verbs[1:]
        flags = {"-destroy", "--destroy", "-destroy=true", "--destroy=true"}
        if verbs[:1] == ["destroy"] or (verbs[:1] == ["apply"] and flags & set(args)):
            return "terraform destroy"
        if verbs[:1] == ["apply"] and {"-auto-approve", "--auto-approve"} & set(args):
            return "deploying"  # applied without showing the plan first
    if name in ("kubectl", "oc") and not dry_run(args):
        valued = ("-n --namespace --context --kubeconfig --cluster --user -s --server --as --as-group "
                  "--token --request-timeout -v")
        found = positionals(args, valued)
        verb = found[:1]
        if verb == ["delete"] or (verb == ["replace"] and "--force" in args):
            return "kubectl delete"
        if (found[1:2] if verb == ["adm"] else verb) in (["drain"], ["cordon"]):
            return "draining a node"
    if name == "gsutil":
        found = positionals(args, "-o -h -u -i")
        if found[:1] == ["rm"] and ("-m" in args[:args.index("rm")]
                                    or any(re.match(r"-[a-zA-Z]*[rR]", a) for a in args)):
            return "deleting cloud resources"
    if name == "aws" and "--dryrun" not in args:
        verbs = positionals(args, "--profile --region --output --endpoint-url")
        if (verbs[:2] == ["s3", "rb"] or (verbs[:2] == ["s3", "rm"] and "--recursive" in args)
                or re.match(r"(delete|terminate)-", "".join(verbs[1:2]))):
            return "deleting cloud resources"
    if ((name in ("gcloud", "az") and "delete" in verbs) or (name == "gh" and verbs[:2] == ["repo", "delete"])
            or (name == "heroku" and any(v.endswith(":destroy") for v in verbs[:1]))):
        return "deleting cloud resources"
    if name == "mvn" and "deploy" in verbs:
        return "publishing a package"
    if name in ("gradle", "gradlew") and not dry_run(args) and any(
            re.match(r"(:?[\w-]+:)*publish(?!\w*MavenLocal)\w*$", v) for v in verbs):
        return "publishing a package"
    if name == "dotnet" and verbs[:2] == ["nuget", "push"]:
        return "publishing a package"
    if name in ("hatch", "flit", "vsce") and verbs[:1] == ["publish"]:
        return "publishing a package"
    if name in ("docker", "podman"):
        if positionals(args, "-H --host --context -c -l --log-level")[:2] == ["system", "prune"] and any(
                a in ("--all", "--all=true") or re.match(r"-[a-z]*a[a-z]*$", a) for a in args):
            return "docker system prune -a"
    if name in ("docker", "podman", "docker-compose"):
        verbs = positionals(args, "-H --host --context -c -l --log-level -f --file -p --project-name --env-file --profile")
        if verbs[:1] == ["volume"] and verbs[1:2] in (["rm"], ["remove"], ["prune"]):
            return "deleting docker volumes"
        if (verbs[:2] == ["compose", "down"] or (name == "docker-compose" and verbs[:1] == ["down"])) and any(
                a == "--volumes" or re.match(r"-[a-z]*v[a-z]*$", a) for a in args):
            return "deleting docker volumes"
        if verbs[:2] == ["system", "prune"] and "--volumes" in args:
            return "deleting docker volumes"
    if name in ("npm", "pnpm", "yarn", "bun") and re.match(r"deploy([:_-]|$)", "".join(
            positionals([a for a in args if a != "run" and a != "run-script"], "-w --workspace --prefix --filter -C --dir")[:1])):
        if not dry_run(args) and verbs_run(args):
            return "deploying"
    if name in ("npm", "pnpm", "yarn", "bun") and not dry_run(args):
        verbs = positionals(args, "-w --workspace --prefix --filter -C --dir --registry --userconfig")
        if verbs[:1] == ["workspace"]:
            verbs = verbs[2:]
        if verbs[:1] == ["publish"] or verbs[:2] == ["npm", "publish"]:
            return "publishing a package"
    if name == "twine" and positionals(args, "--config-file")[:1] == ["upload"]:
        return "publishing a package"
    if name in ("uv", "poetry", "cargo", "gem") and not dry_run(args):
        verbs = [v for v in positionals(args, "--directory --project --manifest-path --config -C")
                 if not v.startswith("+")]  # cargo +nightly
        if verbs[:1] == ["push" if name == "gem" else "publish"]:
            return "publishing a package"
    return None


def nested_code(name, args, fed):
    """Text this program runs as shell commands, or None."""
    if name in SHELLS:
        for k, a in enumerate(args):
            if name in ("pwsh", "powershell") and a.lower() in ("-c", "-command"):
                return " ".join(args[k + 1:])
            if name == "cmd" and a.lower() in ("/c", "/k", "//c", "//k"):
                return " ".join(args[k + 1:])
            if re.match(r"-[a-z]*c$", a):
                return "".join(args[k + 1:k + 2])
        return fed if all(a.startswith("-") for a in args) else None
    if name in ("eval", "iex", "invoke-expression", "watch"):
        return " ".join(args)
    if name == "trap":
        return "".join(args[:1])
    if name == "ssh":
        rest = list(args)
        while rest and rest[0].startswith("-"):
            del rest[:2 if rest[0] in ("-i", "-p", "-o", "-l", "-J", "-F", "-L", "-R") else 1]
        return " ".join(rest[1:]) or fed
    return None


def call_reason(name, args, fed, depth):
    """The reason to ask for one program call, including shell text it runs."""
    if name in DB_CLIENTS and destructive_sql(args + fed):
        return "destructive SQL"
    if name == "redis-cli" and any(a.lower() in ("flushall", "flushdb") for a in args):
        return "resetting the database"
    if name in ("mongosh", "mongo") and any(
            re.search(r"\bdropDatabase\(|\.drop\(\)|\bdeleteMany\(\s*\{\s*\}", c) for c in args + fed):
        return "resetting the database"
    if name == "dropdb" and "--help" not in args:
        return "destructive SQL"
    if name == "mysqladmin" and "drop" in positionals(args):
        return "destructive SQL"
    reason = tool_reason(name, args)
    code = nested_code(name, args, "\n".join(fed))
    if not reason and code and depth < 5:
        reason = scan(code, depth + 1)
    return reason


def passes_on(words):
    """True if this later pipe stage puts its input on the screen."""
    name, args = resolve(words)
    silent = name in ("grep", "egrep", "fgrep", "rg") and any(
        re.match(r"-[a-zA-Z]*[qc][a-zA-Z]*$|--(quiet|silent|count)$", a) for a in args)
    echoes = name in ("write-output", "write-host") and not args  # PowerShell prints what is piped in
    return (name in SHOWS_INPUT or echoes) and not words.quiet and not silent


def prints_secret(pipeline, k):
    """True if stage k of the pipeline shows the value of a secret variable."""
    words, stdin = pipeline[k]
    name, args = resolve(words)
    if words.getenv:
        shown = True
    elif name in PRINTERS:
        marks = "$%" if name == "echo" else "$"  # %X% is cmd's echo; elsewhere % is a format
        shown = args[:1] != ["-v"] and any(set(getattr(a, "live", "")) & set(marks) for a in args)
    elif name in SHOWS_INPUT:  # cat <<< "$TOKEN", an unquoted heredoc, cat <(echo $TOKEN)
        shown = passes_on(words) and (any("$" in getattr(t, "live", "") for t in stdin)
                                      or any("<" in getattr(a, "live", "") for a in args))
    else:  # PowerShell prints a bare $env:NAME; inside ( ) it is usually a condition
        shown = (len(words) == 1 and not words.grouped and "$" in getattr(words[0], "live", "")
                 and bool(BARE_ENV.fullmatch(words[0])))
    return shown and not words.quiet and all(passes_on(later) for later, _ in pipeline[k + 1:])


def scan(command, depth=0):
    pipelines = []
    parse(command, pipelines)
    for pipeline in pipelines:
        upstream = []  # text the earlier stages of the pipe send on
        for k, (words, stdin) in enumerate(pipeline):
            if not words.level and prints_secret(pipeline, k):
                return "printing a secret variable"
            name, args = resolve(words)
            calls = [(name, args)]
            if name in ("docker", "podman", "docker-compose", "kubectl", "oc") and {"exec", "run"} & set(args):
                # a container or volume may be called "mysql" or "sh" too, so every such word is tried
                calls += [(program(a), args[k + 1:]) for k, a in enumerate(args)
                          if program(a) in DB_CLIENTS | SHELLS][:20]
            for called, rest in calls:
                reason = call_reason(called, rest, stdin + upstream, depth)
                if reason:
                    return reason
            upstream += stdin
            if name in ("echo", "printf", "write-output"):
                upstream.append(" ".join(args))
            elif len(words) == 1:  # PowerShell: "text" | program
                upstream.append(words[0])
    return None


def check(command):
    # An interpreter named only inside a heredoc body does not run that text, but one in a
    # quoted string may (tmux 'bash -c ...', | "sh"), and $( or ` inside quotes can nest
    # more quotes, so those commands are checked as written.
    outside, code = split_heredocs(command)
    raw = EXECUTES_TEXT.search(outside) or re.search(r"\$\(|`", re.sub(r"'[^']*'", "", outside))
    text = command + "\n" + re.sub(QUOTED, _unquote, command) if raw else strip_data(command) + "\n" + code
    for pattern, reason in ASK:
        if re.search(pattern, text):
            if pattern == ASK[0][0] and temp_only(command):
                continue  # plain rm -r on temp folders only
            return reason
    return scan(command)


def main():
    if {"guard", "all"} & set(os.environ.get("WORKBENCH_DISABLED_HOOKS", "").replace(",", " ").split()):
        return 0
    try:
        command = json.loads(sys.stdin.buffer.read())["tool_input"]["command"]
        reason = check(command)
    except Exception:
        return 0  # unreadable input: leave the normal permission flow in charge
    if reason:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "ask",
            "permissionDecisionReason": explain(reason)}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
