#!/usr/bin/env python3
"""Is the Claude sign-in still good? Prints only {"loggedIn", "daysLeft", "needsRenewal"}.

Runs `claude auth status`; the e-mail, organisation and tokens in its output are never printed or stored.
needsRenewal: signed out, an unreadable expiry, or 7 days or less left. Signed in with no expiry at all (API key,
cloud provider) needs none. WORKBENCH_CLAUDE_BIN overrides the executable."""
import json
import os
import subprocess
import sys
from datetime import datetime, timezone

WARN_DAYS = 7


def claude_argv():
    env = os.environ.get("WORKBENCH_CLAUDE_BIN")
    if env:
        if not env.lstrip().startswith("["):
            return [env]
        try:
            value = json.loads(env)
        except ValueError:
            return None
        return value if value and all(isinstance(v, str) for v in value) else None
    # not shutil.which: on Windows it looks in the current folder first
    here = os.path.normcase(os.path.abspath(os.getcwd()))
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        if not entry or os.path.normcase(os.path.abspath(entry)) == here:
            continue
        for ext in os.environ.get("PATHEXT", ".EXE;.CMD;.BAT").split(";") if os.name == "nt" else [""]:
            found = os.path.join(entry, "claude" + ext)
            if os.path.isfile(found) and os.access(found, os.X_OK):
                return [found]
    return None


def check():
    status = {}
    prefix = claude_argv()
    if prefix:
        try:
            done = subprocess.run(prefix + ["auth", "status"], capture_output=True, timeout=60,
                                  stdin=subprocess.DEVNULL)
            status = json.loads(done.stdout.decode("utf-8", "replace"))
        except (OSError, ValueError, subprocess.SubprocessError):
            status = {}
    status = status if isinstance(status, dict) else {}
    logged_in = status.get("loggedIn") is True
    raw, days = status.get("loginExpiresAt"), None
    try:
        expires = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
        days = (expires - datetime.now(timezone.utc)).days
    except ValueError:
        pass
    return {"loggedIn": logged_in, "daysLeft": days,
            "needsRenewal": not logged_in or (raw is not None and (days is None or days <= WARN_DAYS))}


if __name__ == "__main__":
    print(json.dumps(check()))
    sys.exit(0)
