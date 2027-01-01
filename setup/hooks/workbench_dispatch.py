#!/usr/bin/env python3
"""One process per hook event: `workbench_dispatch.py <event>` runs the workbench hooks of that event in order.

Python starts once instead of two or three times. The hook files stay as they are and work alone; this file
imports each one, gives it the same stdin JSON, captures what it prints and merges the answers:
  pre-bash       guard, originals, trim      an ask or deny from guard is final (trim does not run)
  pre-edit       editguard, originals, orchestrate, notes   a deny is final
  post-bash      originals
  user-prompt    context, scope, originals, router, brain, usage   additionalContext and systemMessage joined with newlines
  stop           brain (writes its log, prints nothing)
  session-start  session, brain, compact (compact only when source is "compact")   plain text, joined
Every hook runs in its own try block: an error or garbage output in one never silences the others. The hooks
read WORKBENCH_DISABLED_HOOKS themselves, so a disabled name is skipped exactly as when run alone. Always exit 0.
"""
import importlib
import io
import json
import os
import sys

GROUPS = {
    "pre-bash": [("guard", "workbench_guard"), ("originals", "workbench_originals"), ("trim", "workbench_trim_tests")],
    "pre-edit": [("editguard", "workbench_edit_guard"), ("originals", "workbench_originals"), ("orchestrate", "workbench_orchestrate_guard"),
                 ("notes", "workbench_notes")],
    "user-prompt": [("context", "workbench_context"), ("scope", "workbench_scope"), ("originals", "workbench_originals"), ("router", "workbench_router"),
                    ("brain", "workbench_brain"), ("usage", "workbench_usage")],
    "post-bash": [("originals", "workbench_originals")],
    "stop": [("brain", "workbench_brain")],
    "session-start": [("session", "workbench_session"), ("brain", "workbench_brain"), ("compact", "workbench_compact")],
}
FINAL = ("ask", "deny")


def run(module, raw, pre=False):
    """Output text of module.main() on stdin raw; "" on any failure. stdin, stdout, stderr and env are restored.
    For a pre-* hook a non-zero SystemExit without its own JSON answer becomes a deny with its stderr."""
    saved = sys.stdin, sys.stdout, sys.stderr, dict(os.environ)
    out = io.BytesIO()
    try:
        sys.stdin = io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8")
        sys.stdout = io.TextIOWrapper(out, encoding="utf-8", newline="\n", write_through=True)
        sys.stderr = io.StringIO()
        mod = importlib.import_module(module)
        try:
            mod.main([]) if module == "workbench_trim_tests" else mod.main()  # trim would read sys.argv
        except SystemExit as exc:
            code = exc.code
            if pre and code not in (None, 0):
                sys.stdout.flush()
                text = out.getvalue().decode("utf-8", "replace")
                if parse(text) is None:
                    why = sys.stderr.getvalue().strip() or (code if isinstance(code, str) else "") or \
                        "a safety hook exited with code %s" % code
                    return json.dumps({"hookSpecificOutput": {
                        "hookEventName": "PreToolUse", "permissionDecision": "deny",
                        "permissionDecisionReason": str(why)}})
        sys.stdout.flush()
        return out.getvalue().decode("utf-8", "replace")
    except BaseException:  # a failing hook must not stop its siblings (a Ctrl-C is not expected here)
        return ""
    finally:
        sys.stdin, sys.stdout, sys.stderr = saved[:3]
        if dict(os.environ) != saved[3]:
            os.environ.clear()
            os.environ.update(saved[3])


def parse(text):
    """The JSON object in text (the last line holding one when the whole text is not), or None."""
    for chunk in [text] + text.strip().splitlines()[::-1]:
        try:
            value = json.loads(chunk)
        except ValueError:
            continue
        if isinstance(value, dict):
            return value
    return None


def decision(obj):
    hso = obj.get("hookSpecificOutput")
    return hso.get("permissionDecision") if isinstance(hso, dict) else None


def merge_prompt(objects):
    contexts, messages, merged = [], [], {}
    for obj in objects:
        hso = obj.get("hookSpecificOutput")
        if isinstance(hso, dict):
            if hso.get("additionalContext"):
                contexts.append(str(hso["additionalContext"]))
            for key, value in hso.items():
                merged.setdefault(key, value)
        if obj.get("systemMessage"):
            messages.append(str(obj["systemMessage"]))
    result = {k: v for o in reversed(objects) for k, v in o.items() if k not in ("hookSpecificOutput", "systemMessage")}
    if contexts or merged:
        merged["hookEventName"] = merged.get("hookEventName", "UserPromptSubmit")
        if contexts:
            merged["additionalContext"] = "\n".join(contexts)
        result["hookSpecificOutput"] = merged
    if messages:
        result["systemMessage"] = "\n".join(messages)
    return result


def merge_pre(objects):
    merged, rest = {}, {}
    for obj in objects:
        hso = obj.get("hookSpecificOutput")
        if isinstance(hso, dict):
            merged.update(hso)
        rest.update({k: v for k, v in obj.items() if k != "hookSpecificOutput"})
    if merged:
        rest["hookSpecificOutput"] = merged
    return rest


def dispatch(event, raw):
    """The text to print for this event."""
    group = GROUPS.get(event)
    if not group:
        return ""
    data = parse(raw.decode("utf-8", "ignore")) or {}
    texts, objects = [], []
    for name, module in group:
        if event == "session-start" and name == "compact" and data.get("source") != "compact":
            continue
        text = run(module, raw, event.startswith("pre-"))
        if event == "session-start":
            if text.strip():
                texts.append(text.rstrip("\n"))
            continue
        obj = parse(text)
        if obj is None:
            continue  # empty or garbage: this hook says nothing
        objects.append(obj)
        if event.startswith("pre-") and decision(obj) in FINAL:
            break
    if event == "session-start":
        return "\n".join(texts) + "\n" if texts else ""
    if not objects:
        return ""
    return json.dumps(merge_prompt(objects) if event == "user-prompt" else merge_pre(objects))


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        raw = sys.stdin.buffer.read()
    except Exception:
        raw = b""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        text = dispatch(argv[0] if argv else "", raw)
        if text:
            sys.stdout.buffer.write(text.encode("utf-8"))
            sys.stdout.buffer.flush()
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
