#!/usr/bin/env python3
"""Reads what a request is about and names the smallest team that can finish it, as data and as one short note.

  python3 workbench_flow.py "sales.csv 정리하고 중복 제거해줘" [--mode data] [--json]

plan() is pure: text and mode in, a dict out (domain, intent, level, risk, team, playbooks, checks). The router prints
note() once per kind of work and session; /orchestrate and the chief-orchestrator run this file for the full team.
Standard library only, no side effects.
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

I = re.I
# domain -> intents in order of priority: (name, what the request looks like, needs more than one pair of hands)
INTENTS = {
    "data": (
        ("trust", r"(?:벤치마크|점수|설문|통계|실험|비교\s*결과|수치|숫자).{0,14}(?:믿어도|믿을\s*만|신뢰할)|\b(?:trust|believe|rely\s+on)\b.{0,30}\b(?:benchmark|score|survey|numbers?|results?)\b", False),
        ("merge", r"(?:데이터|파일|시트|표|csv|엑셀|xlsx|명단|목록).{0,20}(?:합쳐|합치|병합|매칭|조인|대조)|\b(?:merge|join|reconcile)\b.{0,40}(?:csv|xlsx|sheets?|tables?|datasets?)", True),
        ("clean", r"(?:데이터|csv|엑셀|xlsx|시트|명단|목록|표|행|열|중복|빈\s*칸|결측).{0,20}(?:정리|정제|클렌징|제거|통일|표준화)|\b(?:clean|dedupe|deduplicate|normali[sz]e)\b.{0,40}(?:data|csv|xlsx|rows?|columns?|sheets?|duplicates)", True),
        ("visualize", r"(?:차트|그래프|대시보드|시각화).{0,20}(?:만들|그려|보여|해\s*줘|작성)|(?:데이터|csv|엑셀|xlsx|매출|통계).{0,20}(?:차트|그래프|시각화)|\b(?:chart|plot|graph|visuali[sz]e|dashboard)\b.{0,40}(?:data|csv|xlsx|sales|metrics?)", False),
        ("query", r"\bsql\b|쿼리.{0,12}(?:짜|작성|만들|고쳐)|\b(?:write|fix)\b.{0,20}\bquer(?:y|ies)\b", False),
        ("analyze", r"(?:데이터|csv|엑셀|xlsx|매출|지표|통계|설문|로그).{0,30}(?:분석|집계|통계|피벗|수치화|계산|비교)|(?:수치화|정량화).{0,6}(?:해|하)|\b(?:analy[sz]e|aggregate|pivot|summari[sz]e|quantify)\b.{0,40}(?:data|csv|xlsx|sales|metrics?|dataset|survey)", True),
    ),
    "design": (
        ("match", r"(?:이미지|사진|시안|캡처|스크린샷|화면|사이트|디자인|피그마).{0,16}(?:똑같이|똑같게|그대로\s*(?:만들|구현|옮)|동일하게)|\b(?:match|pixel[- ]perfect)\b.{0,30}\b(?:mockup|screenshot|design|image|figma)\b", False),
        ("system", r"디자인\s*시스템|디자인\s*토큰|\bdesign\s+(?:system|tokens?)\b", True),
        ("graphic", r"(?:로고|포스터|배너|썸네일|카드\s*뉴스|아이콘|일러스트|명함).{0,14}(?:만들|그려|제작|디자인)|\b(?:design|make|create|draw)\b.{0,20}\b(?:logo|poster|banner|thumbnail|icons?|illustration)\b", False),
        ("audit", r"(?:화면|디자인|UI|UX|접근성|사이트).{0,14}(?:점검|검토|평가|감사|비평|봐\s*줘)|\b(?:audit|critique)\b.{0,30}\b(?:ui|ux|design|page|screen|accessibility)\b", False),
        ("refine", r"(?:화면|디자인|UI|UX|레이아웃|페이지|버튼|색감|글꼴|여백).{0,16}(?:다듬|개선|고도화|바꿔|예쁘|수정|세련)|\b(?:polish|redesign|restyle|refine)\b.{0,30}\b(?:ui|page|screen|layout|design|site)\b", False),
        ("create", r"(?:랜딩\s*페이지|화면|웹\s*페이지|목업|와이어\s*프레임|프로토타입|UI).{0,16}(?:만들|제작|디자인|그려|설계)|\b(?:design|build|make|create|mock\s?up)\b.{0,24}\b(?:landing\s?page|ui|screen|mockup|wireframe|web\s?page)\b", True),
    ),
    "document": (
        ("slides", r"(?:ppt|파워포인트|슬라이드|발표\s*자료|프레젠테이션).{0,16}(?:만들|작성|써|제작|정리|고도화)|\b(?:make|create|prepare|write)\b.{0,24}\b(?:slides?|slide\s?deck|presentation|ppt)\b", True),
        ("spec", r"(?:기획서|명세서?|요구\s*사항|스펙|\bPRD\b).{0,16}(?:써|작성|만들|정리|잡아)|\b(?:write|draft)\b.{0,20}\b(?:spec|prd|requirements)\b", True),
        ("summarize", r"(?:문서|보고서|회의록|논문|글|자료|pdf|계약서).{0,20}요약|\bsummari[sz]e\b.{0,30}\b(?:document|report|paper|pdf|minutes|article)\b", False),
        ("review", r"(?:문서|보고서|제안서|계약서|기획서|초안|글).{0,16}(?:검토|점검|리뷰|피드백)|\b(?:review|proofread)\b.{0,24}\b(?:document|report|proposal|draft|contract)\b", False),
        ("edit", r"(?:문서|보고서|제안서|글|문장|초안|기획서|이메일|공문).{0,16}(?:다듬|고쳐|수정|고도화|개선|교정|윤문)|\b(?:edit|rewrite|polish)\b.{0,24}\b(?:document|report|proposal|draft|text|copy|email)\b", False),
        ("draft", r"(?:보고서|제안서|계획서|공문|안내문|매뉴얼|가이드|블로그|보도\s*자료|문서).{0,16}(?:써|작성|만들|초안)|\b(?:write|draft|prepare)\b.{0,24}\b(?:report|proposal|whitepaper|guide|manual|article|memo)\b", True),
    ),
    "research": (
        ("factcheck", r"팩트\s*체크|사실\s*(?:확인|검증)|\bfact[- ]?check\b", False),
        ("survey", r"(?:시장|경쟁사|동향|논문|사례|제품|도구|업체|트렌드).{0,10}(?:조사|비교|분석)|조사해|\b(?:market|competitor|literature)\s+(?:research|analysis|review)\b|\bdeep\s+research\b", True),
    ),
    "coding": (
        ("security", r"보안.{0,10}(?:점검|취약점|감사|검토|강화)|취약점|\bsecurity\s+(?:audit|review)\b|\bvulnerabilit(?:y|ies)\b", True),
        ("performance", r"(?:속도|성능|메모리|쿼리).{0,14}(?:개선|최적화|빠르게|줄여|느려)|느려(?:요|졌)|\b(?:optimi[sz]e|speed\s?up|profile)\b.{0,40}\b(?:performance|latency|memory|query|function|build|api|code|app)\b", False),
        ("refactor", r"리팩토링|리팩터링|(?:코드|구조|함수|모듈).{0,10}(?:정리|분리|단순화)|\brefactor\b", True),
        ("review", r"코드\s*(?:리뷰|검토)|(?:\bPR\b|커밋|변경).{0,8}(?:리뷰|검토)|\b(?:code\s+review|review\s+(?:the\s+|this\s+|my\s+)?(?:pr|diff|code|changes))\b", False),
        ("plan", r"(?:개발|구현)\s*계획|설계\s*(?:해|안|문서)|\b(?:implementation\s+plan|plan\s+the\s+(?:implementation|feature))\b", False),
        ("bugfix", r"(?:버그|에러|오류|예외|테스트).{0,16}(?:고쳐|잡아|해결|수정|원인)|\b(?:fix|debug)\b.{0,40}\b(?:bug|error|crash|failure|tests?)\b", False),
        ("feature", r"(?:기능|엔드포인트|API|모듈|클래스|함수|스크립트|명령어|페이지).{0,16}(?:추가|구현|만들|개발|짜)|\b(?:implement|add|build)\b.{0,40}\b(?:feature|endpoint|api|module|function|command|script|support)\b", False),
    ),
}
INTENTS = {d: tuple((n, re.compile(p, I), t) for n, p, t in rows) for d, rows in INTENTS.items()}
DOMAINS = ("data", "document", "design", "research", "coding")  # a named data file outranks a general verb
WIDE = re.compile(r"전체|모든|전부|여러|각각|통째|대규모|일괄|\d{2,}\s*(?:개|건|장|명|쪽|페이지|파일)|\b(?:all|every|each|entire|whole|multiple|several|bulk)\b"
                  r"|\b\d{2,}\s+(?:files?|pages?|rows|sheets|screens)\b", I)
THOROUGH = re.compile(r"완벽|고도화|제대로|꼼꼼|철저|검증까지|끝까지|정확|\b(?:thorough(?:ly)?|production|polished|complete(?:ly)?|careful(?:ly)?)\b", I)
# Code that touches money, sign-in or stored data is L3 however small; its looks and wording are not.
SENSITIVE = re.compile(r"결제|환불|송금|출금|정산|청구|주문\s*(?:처리|로직)|로그인|인증|회원\s*가입|비밀번호|권한|마이그레이션"
                       r"|\b(?:payments?|refunds?|billing|payouts?|checkout|log[- ]?in|sign[- ]?in|auth\w*|passwords?|permissions?|migrations?)\b", I)
LOOKS = re.compile(r"색|버튼|글꼴|문구|오타|여백|정렬|스타일|주석|\b(?:colou?r|button|font|typo|label|padding|style|css|comments?)\b", I)
FIX_CODE = re.compile(r"(?:모듈|기능|API|코드|로직|함수|페이지|서버).{0,10}(?:고쳐|수정|바꿔|변경|손봐)|\b(?:change|update|modify)\b.{0,40}\b(?:module|api|code|logic|function|flow)\b", I)
# A follow-up about the last result, sent to that domain's own procedure.
FOLLOW = (
    ("verify", re.compile(r"^.{0,20}(?:검증해|제대로\s*(?:됐|된|했)|진짜\s*(?:돼|되)|잘\s*됐는지|맞는지\s*(?:봐|확인)|확인해\s*(?:줘|봐))|\b(?:verify|double[- ]check)\b", I)),
    ("simplify", re.compile(r"군더더기|너무\s*(?:복잡|길)|(?:단순|간단|간결)하게|짧게\s*줄여|\b(?:simplify|too\s+(?:complex|long|complicated))\b", I)),
    ("prevent", re.compile(r"또\s*(?:이러|그러|틀|같은|이래)|매번\s*(?:이래|이러|같은|틀)|같은\s*실수|회고|\b(?:same\s+mistake|again\s+and\s+again|retrospective)\b", I)),
)
# domain -> (who reads first, who makes, who judges, what proves it)
TEAM = {
    "coding": (("scout", "haiku", "locate files and callers"), ("implementer", "sonnet", "change and test"),
               ("reviewer", "sonnet", "judge the diff"), "tests pass and diff_audit.py is clean"),
    "data": (("scout", "haiku", "profile the sources"), ("implementer", "sonnet", "write the script, results to output/"),
             ("reviewer", "sonnet", "recompute totals and trace 5 rows"),
             "rows, blanks, duplicates and sums reconcile, sources unchanged"),
    "document": (("scout", "haiku", "collect facts with sources"), ("implementer", "sonnet", "draft"),
                 ("reviewer", "sonnet", "check facts as the reader"), "every claim has a source and doc_lint.py is clean"),
    "design": (("scout", "haiku", "list existing tokens and components"), ("implementer", "sonnet", "build"),
               ("reviewer", "sonnet", "look at 375, 768, 1440"), "screens seen at 3 widths and design_lint.py is clean"),
    "research": (("web-reader", "haiku", "one question each, 10 lines with URLs"), None,
                 ("reviewer", "sonnet", "look for leaps and missing counter-evidence"),
                 "every claim has a URL and a date"),
}
# Extra seats that an intent earns: (when, seat). "wide" = many parts or a thorough request.
EXTRA = {
    ("coding", "security"): ("reviewer", "opus", "attack the change as an outsider", "coding:security"),
    ("coding", "refactor"): ("reviewer", "sonnet", "compare behavior before and after", "coding:refactor"),
    ("document", "draft"): ("web-reader", "haiku", "find missing facts, 10 lines with URLs", "research:factcheck"),
    ("document", "slides"): ("reviewer", "sonnet", "read only the titles: does the story hold", "document:slides"),
    ("design", "create"): ("reviewer", "sonnet", "critique against the one action", "design:audit"),
    ("design", "system"): ("reviewer", "sonnet", "compare one migrated screen", "design:audit"),
    ("data", "merge"): ("debugger", "sonnet", "explain unmatched keys", "data:merge"),
}


def find_intent(text, mode="default"):
    """(domain, intent, needs a team) or None. The active work mode is tried first."""
    order = ([mode] if mode in INTENTS else []) + [d for d in DOMAINS if d != mode]
    for domain in order:
        for name, pattern, team in INTENTS[domain]:
            if pattern.search(text):
                return domain, name, team
    return None


def follow_up(text):
    """verify, simplify or prevent for a short remark about the last result, else ""."""
    if len(text) > 60:
        return ""
    return next((name for name, pattern in FOLLOW if pattern.search(text)), "")


def count_parts(text):
    from workbench_router import FILE_REF, ITEMS
    files = {m.group(0).replace("\\", "/").lower() for m in FILE_REF.finditer(text)}
    data = {m.lower() for m in re.findall(r"[^\s\"'`,]+\.(?:csv|tsv|xlsx?|json|docx?|pptx?|pdf|md|hwpx?)\b", text, I)}
    items = len(ITEMS.findall(text))
    return max(len(files | data), items if items >= 3 else 0, 1)


def plan(text, mode="default", risk=None):
    """What this request needs, or None when there is nothing to organize (a question, or no known kind of work)."""
    from workbench_router import L3, asking
    from workbench_math import optimal_parallel_agents
    from workbench_modes import AGENTS
    text = text[:4000]
    if asking(text) and not INTENTS["data"][0][1].search(text):  # "can I trust this score?" is a check to run
        return None
    found = find_intent(text, mode)
    touchy = bool(SENSITIVE.search(text)) and not LOOKS.search(text)
    if not found and touchy and FIX_CODE.search(text):
        found = ("coding", "bugfix", False)
    if risk is None or not risk:
        risk = bool(L3.search(text)) or bool(touchy and found and found[0] == "coding" and found[1] not in ("review", "plan"))
    if not found:
        if not risk:
            return None
        found = ("coding", "plan", True)
    domain, intent, heavy = found
    parts, wide, thorough = count_parts(text), bool(WIDE.search(text)), bool(THOROUGH.search(text))
    level = "L3" if risk else "L2" if parts >= 2 or wide or (heavy and thorough) else "L1"
    playbook = "%s:%s" % (domain, intent)
    k = optimal_parallel_agents(min(0.9, 0.25 * max(parts, 4 if wide else 1)), 0.12, 4)
    reader, maker, judge, proof = TEAM[domain]
    team = []
    if level != "L1":
        if level == "L3" and domain == "coding":
            team.append({"agent": "architect", "model": "opus", "does": "boundaries, file owners, risks; then the user approves",
                         "playbook": "coding:plan", "count": 1})
        team.append({"agent": reader[0], "model": reader[1], "does": reader[2], "playbook": playbook,
                     "count": k if reader[0] == "web-reader" else 1})
        if maker:
            team.append({"agent": maker[0], "model": maker[1], "does": maker[2], "playbook": playbook, "count": k})
        extra = EXTRA.get((domain, intent))
        if extra and (wide or thorough or level == "L3"):
            team.append({"agent": extra[0], "model": extra[1], "does": extra[2], "playbook": extra[3], "count": 1})
        if level == "L3" or domain != "coding" or thorough:  # L2 code: tests decide, no extra review
            team.append({"agent": judge[0], "model": "opus" if level == "L3" else judge[1], "does": judge[2],
                         "playbook": domain + ":verify", "count": 1})
    off = set(AGENTS.get(mode, {}).get("off", ()))
    for seat in team:
        if seat["agent"] in off:  # parked by this mode: same model and brief on a plain subagent
            seat["stands_in_for"], seat["agent"] = seat["agent"], "general-purpose"
    return {"domain": domain, "intent": intent, "level": level, "risk": risk, "parts": parts, "team": team,
            "playbooks": [playbook, domain + ":verify"], "done_when": proof, "approval_first": level == "L3"}


def seat_text(seat):
    return "%s%s(%s)" % ("%dx " % seat["count"] if seat["count"] > 1 else "", seat["agent"], seat["model"])


def note(result, command):
    """One or two lines for the main context."""
    if not result:
        return ""
    ids = " ".join(result["playbooks"])
    if not result["team"]:
        return "Flow: %s, L1, do it yourself. Steps: `%s show %s`." % (result["playbooks"][0], command, ids)
    return ("Flow: %s, %s. Team: %s. Give each the playbook id, paths and a 10-line limit; you integrate. Done when %s. Steps: `%s show %s`."
            % (result["playbooks"][0], result["level"], " > ".join(seat_text(s) for s in result["team"]), result["done_when"],
               command, ids))


def library():
    """Path of playbook.py: next to the hooks in the plugin, in workbench-library/ after install.py; None if absent."""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for folder in ("library", "workbench-library"):
        path = os.path.join(here, folder, "playbook.py")
        if os.path.isfile(path):
            return path
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("text")
    ap.add_argument("--mode")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    from workbench_session import active_mode
    result = plan(args.text, args.mode or active_mode())
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
        return 0
    if not result:
        print("L0 or unclear: answer directly, or ask what should be different afterwards.")
        return 0
    print("%s %s, %d part(s)%s" % (result["level"], result["playbooks"][0], result["parts"],
                                   "; write PLAN.md and wait for the user's OK first" if result["approval_first"] else ""))
    for n, seat in enumerate(result["team"], 1):
        print("%d. %s: %s [%s]%s" % (n, seat_text(seat), seat["does"], seat["playbook"],
                                     " (for %s, off in this mode)" % seat["stands_in_for"] if "stands_in_for" in seat else ""))
    if not result["team"]:
        print("Solo: no subagent earns its cost here.")
    print("Done when: " + result["done_when"])
    path = library()
    if path:
        print("Open a playbook: python3 \"%s\" show %s" % (path.replace("\\", "/"), " ".join(result["playbooks"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
