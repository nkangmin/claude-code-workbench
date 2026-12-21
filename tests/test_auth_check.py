"""mode-pick/auth_check.py: only three keys come out; the CLI is a fake."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "setup" / "skills" / "mode-pick" / "auth_check.py"


class AuthCheck(unittest.TestCase):
    def check(self, output):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp, "fake.py")
            fake.write_text("print(%r)" % output, encoding="utf-8")
            env = dict(os.environ, WORKBENCH_CLAUDE_BIN=json.dumps([sys.executable, str(fake)]))
            done = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, env=env, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn(b"someone", done.stdout)
        result = json.loads(done.stdout)
        self.assertEqual(set(result), {"loggedIn", "daysLeft", "needsRenewal"})
        return result

    def status(self, days, logged_in=True):
        when = datetime.now(timezone.utc) + timedelta(days=days, hours=1)
        return json.dumps({"loggedIn": logged_in, "email": "someone@example.invalid", "token": "someone-secret",
                           "loginExpiresAt": when.strftime("%Y-%m-%dT%H:%M:%S.000Z")})

    def test_renewal_window(self):
        self.assertEqual(self.check(self.status(30)), {"loggedIn": True, "daysLeft": 30, "needsRenewal": False})
        self.assertTrue(self.check(self.status(7))["needsRenewal"])
        self.assertFalse(self.check(self.status(8))["needsRenewal"])
        self.assertTrue(self.check(self.status(30, logged_in=False))["needsRenewal"])

    def test_missing_or_unreadable(self):
        # API key or cloud provider sign-in has no expiry
        self.assertEqual(self.check(json.dumps({"loggedIn": True})),
                         {"loggedIn": True, "daysLeft": None, "needsRenewal": False})
        self.assertTrue(self.check(json.dumps({"loggedIn": True, "loginExpiresAt": "soon"}))["needsRenewal"])
        self.assertEqual(self.check("someone, not json"),
                         {"loggedIn": False, "daysLeft": None, "needsRenewal": True})


if __name__ == "__main__":
    unittest.main()
