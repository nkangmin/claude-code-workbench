"""Reading a request: the kind of work, its size, its playbook, and silence where a note would only cost tokens."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "setup" / "hooks"))
import workbench_flow as flow  # noqa: E402
import workbench_session as session  # noqa: E402


class Plan(unittest.TestCase):
    def test_korean_requests_get_their_playbook(self):
        for mode, prompt, want in (("data", "sales.csv 정리하고 중복 제거해줘", "data:clean"),
                                   ("document", "경영진용 보고서 써줘", "document:draft"),
                                   ("design", "랜딩페이지 만들어줘", "design:create"),
                                   ("research", "경쟁사 조사해줘", "research:survey"),
                                   ("design", "이 시안이랑 똑같이 만들어줘", "design:match"),
                                   ("coding", "로그인 버그 고쳐줘", "coding:bugfix")):
            self.assertIn(want, flow.plan(prompt, mode)["playbooks"], prompt)

    def test_payment_work_asks_first_and_has_a_reviewer(self):
        plan = flow.plan("결제 모듈에 환불 기능 추가해줘", "coding")
        self.assertEqual((plan["level"], plan["approval_first"]), ("L3", True))
        self.assertIn("reviewer", str(plan["team"]))

    def test_money_and_sign_in_code_is_never_small(self):
        for prompt in ("결제 모듈 고쳐줘", "결제 API 구현해줘", "송금 기능 추가해줘", "add a refund endpoint for payments"):
            self.assertEqual(flow.plan(prompt, "coding")["level"], "L3", prompt)
        for prompt in ("결제 내역 엑셀 정리해줘", "결제 안내문 작성해줘", "목록 페이지 기능 추가해줘"):
            self.assertEqual(flow.plan(prompt, "coding")["level"], "L1", prompt)

    def test_a_question_about_a_score_is_a_check_to_run(self):
        self.assertEqual(flow.plan("이 벤치마크 점수 믿어도 돼?", "data")["playbooks"][0], "data:trust")
        self.assertIsNone(flow.plan("벤치마크가 뭐야?", "data"))

    def test_small_work_has_no_team(self):
        self.assertEqual(flow.plan("sales.csv 정리해줘", "data")["team"], [])


class Guide(unittest.TestCase):
    def test_no_second_copy_when_the_users_rules_have_it(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, CLAUDE_CONFIG_DIR=tmp):
            self.assertIn("Working numbers", session.guide("data", tmp))
            Path(tmp, "CLAUDE.md").write_text("# 일하는 방식\n- 시작할 때\n", encoding="utf-8")
            self.assertEqual(session.guide("data", tmp), "")


if __name__ == "__main__":
    unittest.main()
