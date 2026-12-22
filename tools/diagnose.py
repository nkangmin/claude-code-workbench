#!/usr/bin/env python3
"""One read-only report over local session logs: tokens, leak sources, hooks, recommendations.

  python3 tools/diagnose.py [--days N] [--json] [--root DIR] [--tuning-plan]

Combines token_report, output_replay, session_replay and guard_replay, and the
measures of workbench_math (modelled ones are labelled estimates). Reads
~/.claude/projects, writes nothing, calls no model. Only counts, characters, tool
names and file base names are printed: never message, command or file text.
"Recorded" numbers come from what the hooks left in the logs; "estimated" ones
replay a rule over past sessions.

--tuning-plan prints only recommendations for this kit's settings and habits, each
with the number behind it. It is built from an allowlist: counts, characters,
tool names, file base names and constant labels.
"""
import argparse
import collections
import datetime
import glob
import json
import os
import re
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "setup", "hooks"))
import output_replay  # noqa: E402
import workbench_context  # noqa: E402
import workbench_guard  # noqa: E402
import workbench_math  # noqa: E402
from workbench_math import CHEAP_COST, DEBUG_COST, OVERHEAD_C, PARALLEL_P, STRONG_COST, STRONG_PASS  # noqa: E402
import workbench_modes  # noqa: E402
import workbench_nudge  # noqa: E402
import workbench_read_guard  # noqa: E402
import workbench_router  # noqa: E402
import workbench_session  # noqa: E402
import workbench_stop  # noqa: E402
import session_replay  # noqa: E402

BIG_CALL = 200_000
BIG_INPUT = {"Bash": 2000, "Write": 20000, "Edit": 5000}  # characters of tool input
INPUT_KEYS = {"Bash": ("command",), "Write": ("content",), "Edit": ("old_string", "new_string")}
USAGE = (("input", "input_tokens"), ("cache_write", "cache_creation_input_tokens"),
         ("cache_read", "cache_read_input_tokens"), ("output", "output_tokens"))
READ_DENY = "Workbench read guard:"
STOP_MARK = workbench_stop.REASON.split(",")[0]  # "Workbench: you edited code this turn and ran nothing..."
# each mode's stop-gate reason up to its first full stop
STOP_MARKS = {mode: reason.split(". ")[0] for mode, reason in
              dict({"coding": workbench_stop.REASON}, **{m: g[1] for m, g in workbench_modes.GATES.items()}).items()}
SUBSUMED_MARK = workbench_read_guard.SUBSUMED.split(";")[0]
# after Default the orchestrate guard drops "orchestrate" from its head, so match its own two sentences there
OWNERSHIP_HEAD = "Workbench ownership guard:"
ORCHESTRATE_HEADS = ("Workbench orchestrate guard:", "Workbench guard: this file touches",
                     "Workbench guard: this is the 3rd", OWNERSHIP_HEAD)
NUDGE_MARKS = ("Bash calls in a row have failed", "the same command failed twice")
REJECTED = "doesn't want to proceed"
CLEAR_MARK = "<command-name>/clear</command-name>"
REBUILD_REPLIES = 3  # replies after a reset whose fresh tokens count as rebuilding the context
MIN_RESETS = 5  # fewer resets than this and H stays the configured assumption
CACHE_READ_PRICE = 0.10  # as in workbench_math.cache_effective_cost
MODELS = ("haiku", "sonnet", "opus")
MIN_CLUSTER = 3  # fewer repeats than this is not a pattern (as pitfalls.MIN_REPEAT)
CONTEXT_FIRST_MAX = 180_000  # below the autoCompactWindow install.py sets
DELEGATES = ("scout", "implementer", "web-reader")
# wording of the router's size note that only one mode gets; "tests decide" is coding or default, so unknown
L2_MODE_MARKS = (("web-reader", "research"), ("scout(haiku) profiles,", "data"),
                 ("scout(haiku) gets facts,", "document"), ("design_lint.py decides", "design"))
NOT_PROMPTS = ("[Request interrupted", "<local-command", "<task-notification", "<system-reminder")
# a base name that looks like a key, an address or a random id is not printed
RISKY_NAME = re.compile(r"(?i)^(sk|pk|rk|ghp|gho|github_pat|hf|xox[abp])[-_]|AKIA[0-9A-Z]{8}|[=@:]|"
                        r"(?=[a-z]*\d)(?=\d*[a-z])[a-z0-9]{20,}|(secret|passw|token|bearer)\w*[-_ ]+\w*\d")


def clean(item):
    """The log line with unknown shapes removed, so the replayed hooks can read it."""
    message = item.get("message")
    message = dict(message) if isinstance(message, dict) else {}
    content = message.get("content")
    if isinstance(content, list):
        blocks = []
        for block in content:
            if not isinstance(block, dict):
                continue
            block = dict(block)
            for key in ("id", "tool_use_id", "name"):
                if key in block and not isinstance(block[key], str):
                    block[key] = str(block[key])
            if not isinstance(block.get("text", ""), str):
                block["text"] = ""
            if not isinstance(block.get("input", {}), dict):
                block["input"] = {}
            if block.get("type") == "tool_result" and isinstance(block.get("content"), list):
                block["content"] = [x for x in block["content"]
                                    if isinstance(x, dict) and isinstance(x.get("text", ""), str)]
            blocks.append(block)
        message["content"] = blocks
    elif not isinstance(content, str):
        message["content"] = []
    return dict(item, message=message)


def read_items(path):
    try:
        with open(path, encoding="utf-8", errors="ignore") as f:
            for line in f:
                try:
                    item = json.loads(line)
                except (ValueError, RecursionError):
                    continue
                if isinstance(item, dict):
                    yield clean(item)
    except OSError:
        return


def basename(path):
    return str(path).replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]


def safe_name(name):
    return "(hidden name)" if len(name) > 60 or not name.isprintable() or RISKY_NAME.search(name) else name


def prompt_text(item):
    """The text of a line the user typed, or None."""
    content = item["message"].get("content")
    if item.get("type") != "user" or item.get("isMeta") or item.get("isSidechain"):
        return None
    if isinstance(content, list):
        if any(b.get("type") == "tool_result" for b in content):
            return None
        content = " ".join(b.get("text", "") for b in content if b.get("type") == "text")
    if not isinstance(content, str) or not content or content.startswith(NOT_PROMPTS):
        return None
    return content


def router_note(item):
    """What the prompt router told this turn, or "". Read for its level and mode, never printed."""
    attachment = item.get("attachment")
    if not isinstance(attachment, dict) or not str(attachment.get("type")).startswith("hook"):
        return ""
    if attachment.get("hookEvent") != "UserPromptSubmit" and "workbench_router" not in str(attachment.get("command")):
        return ""
    if attachment.get("type") == "hook_additional_context":
        content = attachment.get("content")
        return "\n".join(x for x in content if isinstance(x, str)) if isinstance(content, list) else str(content)
    return str(hook_output(attachment)[0].get("additionalContext") or "")


def read_note(turn, note):
    """Fills the turn's level and mode from the router's own wording."""
    for line in note.split("\n"):
        if line.startswith(workbench_router.L3_NOTE[:40]):
            turn["level"] = "L3"
        elif re.match(r"L2 \(\d+ parts\): ", line):
            turn["level"] = turn["level"] or "L2"
            turn["mode"] = next((m for mark, m in L2_MODE_MARKS if mark in line), turn["mode"])
        found = re.match(r"Mode note: .*?, mode is (\w+):", line)
        if found and found.group(1) in workbench_modes.MODES:
            turn["mode"] = found.group(1)


def hook_output(attachment):
    """(hookSpecificOutput dict, all text the hook left) for a hook attachment."""
    stdout = attachment.get("stdout")
    text = "%s %s" % (stdout if isinstance(stdout, str) else "", attachment.get("content") or "")
    try:
        out = json.loads(stdout)["hookSpecificOutput"]
    except Exception:
        out = None
    return (out if isinstance(out, dict) else {}), text


class Report:
    def __init__(self):
        self.files = 0
        self.seen = set()  # line uuids: a resumed session copies earlier lines into a new file
        self.usage = {}  # message id -> (usage, is subagent); one API message spans several lines
        self.uses = {}  # tool_use id -> (name, input)
        self.done = set()  # tool_use ids whose result was counted
        self.per_tool = collections.Counter()
        self.results = 0
        self.leaks = collections.defaultdict(collections.Counter)  # kind -> count, chars
        self.read_names = collections.Counter()
        self.commands = set()
        self.asks = collections.Counter()
        self.recorded = collections.defaultdict(set)  # hook -> ids of the things it did
        self.stop_lines = collections.Counter()
        self.gates = collections.Counter()  # (mode, "meta" or "attachment") -> stop-gate blocks
        self.hook_records = 0
        self.compactions = collections.Counter()
        self.pre_tokens = []
        self.replay = collections.Counter()
        self.quant = collections.Counter()
        self.growth = []
        self.snr = []
        self.session_turns = []
        self.session_tax = []
        self.rebuild = []  # (kind of reset, fresh-token units spent in the replies after it)
        self.batches = collections.Counter()  # message id -> subagents it launched
        self.launches = set()
        self.sub_models = {}  # message id of a subagent call -> model family
        self.bases = []  # context size of the first reply after each reset
        self.failures = collections.Counter()  # (tool, error class constant) -> failed results
        self.noisy = collections.defaultdict(collections.Counter)  # tool -> oversize, chars, failed
        self.turns = collections.Counter()  # (mode, level, delegated) -> routed turns
        self.unsized = 0  # turns with no L2 or L3 note: their size is not in the logs

    def add_resets(self, items):
        """Reread tax of one session, and what the replies after each compaction or /clear cost."""
        stretches, sizes, replies = [], [], set()
        pending, kind = None, None  # costs of the replies since the last reset
        for item in items:
            if item.get("type") == "system" and item.get("subtype") == "compact_boundary":
                stretches.append(sizes)
                sizes, pending, kind = [], [], "compaction"
                continue
            message = item["message"]
            content = message.get("content")
            if not replies and item.get("type") == "user" and isinstance(content, str) and CLEAR_MARK in content[:200]:
                pending, kind = [], "clear"
            usage = message.get("usage")
            if item.get("type") != "assistant" or not isinstance(usage, dict):
                continue
            fresh, write, read = (v if isinstance(v, int) else 0 for v in (usage.get(k) for k in (
                "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")))
            key = str(message.get("id") or item.get("uuid") or len(replies))
            size = fresh + write + read
            if not size or key in replies:
                continue
            replies.add(key)
            if sizes and size < 0.7 * sizes[-1]:  # a reset of unknown kind: no cost is taken from it
                stretches.append(sizes)
                sizes, pending = [], None
            sizes.append(size)
            if pending is not None:
                pending.append(workbench_math.cache_effective_cost(fresh, write, 0, 0))
                if len(pending) == REBUILD_REPLIES:
                    self.rebuild.append((kind, sum(pending)))
                    pending = None
        stretches.append(sizes)
        self.bases += [run[0] for run in stretches[1:] if run]
        total = once = 0.0
        for run in filter(None, stretches):
            deltas = [0] + [max(0, b - a) for a, b in zip(run, run[1:])]
            weight = run[0] + sum(deltas)
            total += workbench_math.reread_tax(run[0], deltas) * weight
            once += weight
        if once:
            self.session_tax.append(total / once)

    def add_routing(self, item, sub):
        message = item["message"]
        if item.get("type") != "assistant":
            return
        if sub:
            model = str(message.get("model") or "")
            if isinstance(message.get("usage"), dict) and model != "<synthetic>":
                family = next((m for m in MODELS if m in model), "other")
                self.sub_models[str(message.get("id") or item.get("uuid"))] = family
            return
        content = message.get("content")
        for block in content if isinstance(content, list) else []:
            if block.get("type") == "tool_use" and block.get("name") in ("Task", "Agent"):
                use_id = str(block.get("id"))
                if use_id not in self.launches:
                    self.launches.add(use_id)
                    self.batches[str(message.get("id") or item.get("uuid"))] += 1

    def reset_cost(self):
        taxes = sorted(self.session_tax)
        current = workbench_context.HANDOFF_COST
        kinds = collections.Counter(kind for kind, _ in self.rebuild)
        estimate = None
        if len(self.rebuild) >= MIN_RESETS:
            units = statistics.median(cost for _, cost in self.rebuild)
            estimate = int(round(units / CACHE_READ_PRICE, -4))
        suggested = estimate if estimate and not current / 2 < estimate < current * 2 else None
        return {"sessions": len(taxes),
                "reread_tax_median": round(statistics.median(taxes), 1) if taxes else None,
                "reread_tax_highest": round(taxes[-1], 1) if taxes else None,
                "resets": len(self.rebuild), "compactions": kinds["compaction"], "clears": kinds["clear"],
                "handoff_cost_estimate": estimate, "handoff_cost_current": current, "suggested": suggested}

    def routing(self):
        strong = workbench_math.expected_model_cost(STRONG_COST, STRONG_PASS, DEBUG_COST)
        cheap_pass_needed = round(1 - (strong - CHEAP_COST) / DEBUG_COST, 1)
        return {"launches": len(self.launches),
                "parallel_replies": sum(n > 1 for n in self.batches.values()),
                "largest_batch": max(self.batches.values(), default=0),
                "subagent_calls_by_model": dict(collections.Counter(self.sub_models.values()).most_common()),
                "assumed_parallel_bound": workbench_math.optimal_parallel_agents(PARALLEL_P, OVERHEAD_C),
                "assumed_cheap_pass_needed": cheap_pass_needed}

    def add_quant(self, items):
        stats = workbench_context.session_stats(items)
        for key in ("cumulative", "once", "reads", "dup_reads", "dup_chars"):
            self.quant[key] += stats[key]
        self.growth += stats["growth"]
        if stats["turns"]:
            self.session_turns.append(stats["turns"])
        if stats["results"]:
            self.snr.append(workbench_math.context_health(stats["total_signal"], stats["total_noise"])["snr_db"])

    def quantitative(self, tokens):
        """None wherever there is nothing to divide by."""
        def mean(values, digits=1):
            return round(sum(values) / len(values), digits) if values else None

        total = tokens["input"] + tokens["cache_write"] + tokens["cache_read"]
        uncached = total + 5.0 * tokens["output"]
        cost = workbench_math.cache_effective_cost(
            tokens["input"], tokens["cache_write"], tokens["cache_read"], tokens["output"])
        growth = mean(self.growth, 0)
        q = self.quant
        return {
            "reread_tax_multiplier": round(q["cumulative"] / q["once"], 1) if q["once"] else None,
            "cache_hit_ratio": round(workbench_math.cache_hit_ratio(tokens["cache_read"], total), 3) if total else None,
            "effective_cost_index": round(cost / uncached, 3) if uncached else None,
            "context_snr_db": mean(self.snr),
            "growth_tokens_per_reply": int(growth) if growth else None,
            "optimal_reset_replies": workbench_math.optimal_reset_turns(
                workbench_context.HANDOFF_COST, growth) if growth else None,
            "mean_session_replies": mean(self.session_turns),
            "duplicate_reads": q["dup_reads"] if q["reads"] else None,
            "duplicate_read_chars": q["dup_chars"] if q["reads"] else None,
        }

    def add_usage(self, item, sub):
        message = item["message"]
        usage = message.get("usage")
        if item.get("type") != "assistant" or not isinstance(usage, dict):
            return
        key = message.get("id") or item.get("uuid") or len(self.usage)
        row = self.usage.setdefault(str(key), [dict.fromkeys((n for n, _ in USAGE), 0), sub])[0]
        for name, field in USAGE:
            if isinstance(usage.get(field), int):
                row[name] = max(row[name], usage[field])

    def add_deny(self, reason, key):
        """Index hits, subsumed ranges and orchestrate triggers, from a refusal's own wording."""
        if reason.startswith(READ_DENY) and " Index: " in reason:
            self.recorded["index"].add(key)
        if reason.startswith(SUBSUMED_MARK):
            self.recorded["subsumed"].add(key)
        if reason.startswith(ORCHESTRATE_HEADS):
            if reason.startswith(OWNERSHIP_HEAD):
                self.recorded["trigger_c"].add(key)
            elif "high-risk area" in reason:
                self.recorded["trigger_a"].add(key)
            elif "3rd code file" in reason:
                self.recorded["trigger_b"].add(key)

    def add_gate(self, text, source):
        for mode, mark in STOP_MARKS.items():
            if mark in text:
                self.gates[mode, source] += 1

    def add_hook(self, item):
        if item.get("type") == "system" and item.get("subtype") == "compact_boundary":
            meta = item.get("compactMetadata")
            meta = meta if isinstance(meta, dict) else {}
            trigger = meta.get("trigger")
            self.compactions[trigger if trigger in ("auto", "manual") else "other"] += 1
            if isinstance(meta.get("preTokens"), int):
                self.pre_tokens.append(meta["preTokens"])
            return
        content = item["message"].get("content")
        if item.get("type") == "user" and item.get("isMeta"):
            if STOP_MARK in str(content):
                self.stop_lines["meta"] += 1
            self.add_gate(str(content), "meta")
            return
        attachment = item.get("attachment")
        if not isinstance(attachment, dict) or not str(attachment.get("type")).startswith("hook"):
            return
        self.hook_records += 1
        out, text = hook_output(attachment)
        key = str(attachment.get("toolUseID") or item.get("uuid") or self.hook_records)
        reason = str(out.get("permissionDecisionReason") or "")
        command = str(attachment.get("command") or "")
        if out.get("permissionDecision") == "ask" and reason.startswith("Workbench guard: "):
            if key not in self.recorded["guard"]:
                self.recorded["guard"].add(key)
                label = reason[len("Workbench guard: "):].split(".")[0]
                self.asks[label if label in workbench_guard.WHY else "other"] += 1
        if out.get("permissionDecision") == "deny" and reason.startswith(READ_DENY):
            self.recorded["read_deny"].add(key)
        if out.get("permissionDecision") == "deny":
            self.add_deny(reason, key)
        if "updatedInput" in out:
            if "workbench_read_guard" in command:
                self.recorded["grep_cap"].add(key)
            elif "workbench_trim_tests" in command:
                self.recorded["trim"].add(key)
        if any(mark in text for mark in NUDGE_MARKS):
            self.recorded["nudge"].add(key)
        if "Context is about" in text:
            self.recorded["context"].add(key)
        if attachment.get("type") == "hook_blocking_error" and STOP_MARK in str(attachment):
            self.stop_lines["attachment"] += 1
        if attachment.get("type") == "hook_blocking_error":
            self.add_gate(str(attachment), "attachment")

    def add_tools(self, item, streak):
        """Main-session tool calls and results. `streak` is this file's run of failed Bash results."""
        content = item["message"].get("content")
        for block in content if isinstance(content, list) else []:
            if block.get("type") == "tool_use":
                name, tool_input = block.get("name", "?"), block.get("input") or {}
                if block.get("id") in self.done:
                    continue
                if name == "Bash" and isinstance(tool_input.get("command"), str):
                    self.commands.add(tool_input["command"])
                if name in BIG_INPUT:
                    size = sum(len(str(tool_input.get(k) or "")) for k in INPUT_KEYS[name])
                    if size > BIG_INPUT[name]:
                        self.leak("oversized %s input" % name, size)
            elif block.get("type") == "tool_result":
                use_id = block.get("tool_use_id")
                if use_id in self.done:
                    continue
                self.done.add(use_id)
                self.add_result(use_id, block, streak)

    def add_result(self, use_id, block, streak):
        name, tool_input = self.uses.get(use_id, ("?", {}))
        text = output_replay.text_of(block.get("content"))
        path = tool_input.get("file_path")
        path = path if isinstance(path, str) else ""
        per, total, read_cut, web_cut = output_replay.estimate([(name, dict(tool_input, file_path=path), text)])
        known = name if name.isalnum() and name in self.TOOLS else ("mcp" if "mcp" in per else "other")
        self.per_tool[known] += total
        self.results += 1
        self.add_noise(known, text, block.get("is_error") is True)
        if read_cut > 0:
            self.leak("large un-ranged Read", len(text))
            self.leaks["large un-ranged Read"]["cut"] += read_cut
            self.read_names[basename(path)] += len(text)
        if web_cut > 0:
            self.leak("bulky %s result" % name, len(text))
            self.leaks["bulky %s result" % name]["cut"] += web_cut
        if block.get("is_error") is True and text.find(READ_DENY, 0, 200) >= 0:
            self.recorded["read_deny"].add(use_id)
        if block.get("is_error") is True:
            found = text.find("Workbench ", 0, 200)
            if found >= 0:
                self.add_deny(text[found:], use_id)
        if name == "Bash":
            if block.get("is_error") is True and REJECTED not in text:
                streak.append(len(text))
            else:
                self.end_streak(streak)

    def add_noise(self, tool, text, failed):
        import pitfalls  # it imports this module, so not at the top
        if len(text) > workbench_context.BIG_RESULT:
            self.noisy[tool]["oversize_results"] += 1
            self.noisy[tool]["oversize_chars"] += len(text)
        # a refusal by the user or by a hook is not a failure of the tool
        if failed and not any(mark in text for mark in pitfalls.SKIPPED) and "Workbench " not in text[:200]:
            self.noisy[tool]["failed_results"] += 1
            self.failures[tool, pitfalls.error_class(text)] += 1

    def add_turns(self, item, turn):
        """Follows one main session: which typed prompt is open, its routed size and what it launched."""
        if prompt_text(item) is not None:
            self.end_turn(turn)
            turn.update(open=True, level=None, mode=None, delegated=False)
            return
        if not turn.get("open"):
            return
        read_note(turn, router_note(item))
        content = item["message"].get("content")
        for block in content if item.get("type") == "assistant" and isinstance(content, list) else []:
            if block.get("type") == "tool_use" and block.get("name") in ("Task", "Agent"):
                agent = str((block.get("input") or {}).get("subagent_type") or "").rsplit(":", 1)[-1]
                turn["delegated"] = turn["delegated"] or agent in DELEGATES

    def end_turn(self, turn):
        if not turn.get("open"):
            return
        if turn["level"]:
            self.turns[turn["mode"] or "unknown", turn["level"], turn["delegated"]] += 1
        else:
            self.unsized += 1
        turn["open"] = False

    TOOLS = {"Read", "Grep", "Glob", "Bash", "PowerShell", "Write", "Edit", "MultiEdit", "NotebookEdit",
             "WebFetch", "WebSearch", "Task", "Agent", "Skill", "ToolSearch", "TodoWrite"}

    def leak(self, kind, chars):
        self.leaks[kind]["count"] += 1
        self.leaks[kind]["chars"] += chars

    def end_streak(self, streak):
        if len(streak) >= workbench_nudge.LIMIT:
            self.leak("Bash failure streak", sum(streak))
            self.leaks["Bash failure streak"]["failed_calls"] += len(streak)
        del streak[:]

    def add_file(self, path, sub, since):
        self.files += 1
        items, streak, turn = [], [], {}
        for item in read_items(path):
            content = item["message"].get("content")
            for block in content if isinstance(content, list) else []:
                if block.get("type") == "tool_use":  # kept even before the window, to name later results
                    self.uses[block.get("id")] = (block.get("name", "?"), block.get("input") or {})
            stamp = item.get("timestamp")
            if since and isinstance(stamp, str) and stamp[:19] < since:
                continue
            uuid = item.get("uuid")
            if isinstance(uuid, str):
                if uuid in self.seen:
                    continue
                self.seen.add(uuid)
            sidechain = sub or bool(item.get("isSidechain"))
            self.add_usage(item, sidechain)
            self.add_routing(item, sidechain)
            self.add_hook(item)
            if not sidechain:
                self.add_turns(item, turn)
                self.add_tools(item, streak)
                if item.get("type") in ("user", "assistant", "system"):
                    items.append(item)
        self.end_streak(streak)
        self.end_turn(turn)
        if items:
            self.add_quant(items)
            self.add_resets(items)
            self.replay["nudges"] += session_replay.failures(items)[1]
            turns, blocked = session_replay.turns(items)
            self.replay["turns"] += turns
            self.replay["blocked"] += len(blocked)

    def data(self, days):
        tokens = collections.Counter()
        for row, sub in self.usage.values():
            prompt = row["input"] + row["cache_write"] + row["cache_read"]
            if not prompt:
                continue
            tokens.update(row)
            tokens["calls"] += 1
            tokens["subagent_calls"] += sub
            tokens["calls_over_200k"] += prompt > BIG_CALL
            if not sub:
                tokens["main_calls"] += 1
                tokens["main_calls_over_first"] += prompt >= workbench_context.FIRST
        keys = ("calls", "subagent_calls", "main_calls", "main_calls_over_first", "calls_over_200k") + tuple(
            n for n, _ in USAGE)
        leaks = [dict(source=kind, **counts) for kind, counts in self.leaks.items()]
        leaks.sort(key=lambda x: (-x["chars"], x["source"]))
        for leak in leaks:
            if leak["source"] == "large un-ranged Read":
                leak["top_files"] = [safe_name(n) for n, _ in self.read_names.most_common(3)]

        def recorded(hook):  # without any hook record a zero would be a guess
            return len(self.recorded[hook]) if self.hook_records or self.recorded[hook] else None

        would = collections.Counter(filter(None, map(workbench_guard.check, self.commands)))
        read = self.leaks.get("large un-ranged Read", {})
        hooks = {
            "hook_records": self.hook_records,
            "guard": {"asks_recorded": recorded("guard"), "asks_by_reason": dict(self.asks),
                      "asks_estimated": sum(would.values()), "distinct_commands": len(self.commands)},
            "read_guard": {"denies_recorded": recorded("read_deny"), "grep_caps_recorded": recorded("grep_cap"),
                           "cut_chars_estimated": read.get("cut", 0)},
            "trim": {"wraps_recorded": recorded("trim"), "lines_saved": "not measurable"},
            "context_notes": {"recorded": recorded("context")},
            "nudge": {"recorded": recorded("nudge"), "triggers_estimated": self.replay["nudges"]},
            "stop_gate": {"blocks_recorded": max(self.stop_lines.values(), default=0),
                          "blocks_estimated_if_enabled": self.replay["blocked"], "turns": self.replay["turns"],
                          "blocks_by_mode": {m: max(self.gates[m, "meta"], self.gates[m, "attachment"])
                                             if self.hook_records or self.gates else None for m in STOP_MARKS}},
            "index": {"hits_recorded": recorded("index")},
            "subsumed_ranges": {"blocks_recorded": recorded("subsumed")},
            "orchestrate_guard": {t: recorded("trigger_" + t) for t in ("a", "b", "c")},
            "compactions": {"recorded": sum(self.compactions.values()), "by_trigger": dict(self.compactions),
                            "avg_pre_tokens": sum(self.pre_tokens) // len(self.pre_tokens) if self.pre_tokens else None},
        }
        result = {"days": days, "files": self.files, "tokens": {k: tokens[k] for k in keys},
                  "tool_results": {"count": self.results, "chars": sum(self.per_tool.values()),
                                   "by_tool": dict(self.per_tool.most_common(6))},
                  "leaks": leaks, "hooks": hooks}
        result["quantitative"] = self.quantitative(tokens)
        result["quantitative"]["recommendations"] = recommend_quantitative(result["quantitative"])
        result["reset_cost"] = self.reset_cost()
        result["routing"] = self.routing()
        result["active_mode"] = active_mode()
        result["prefix"] = prefix_size()
        result["recommendations"] = recommend(result)
        return result


def active_mode():
    """Line 1 of ~/.claude/mode (set by the work-mode skills): a known mode, "other", or None."""
    root = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    try:
        with open(os.path.join(root, "mode"), encoding="utf-8-sig", errors="ignore") as f:
            mode = f.readline().strip().lower()
    except OSError:
        return None
    return (mode if mode in workbench_modes.MODES else "other") if mode else None


def recommend(data):
    """Each entry names what to change and the measured number behind it."""
    tokens, out = data["tokens"], []
    leaks = {x["source"]: x for x in data["leaks"]}
    total = data["tool_results"]["chars"] or 1

    def add(action, because):
        out.append({"action": action, "because": because})

    if tokens["calls_over_200k"]:
        add("Set autoCompactWindow (install.py sets 200000, python3 install.py --apply --lean sets 150000).",
            "%d of %d calls were over 200k context." % (tokens["calls_over_200k"], tokens["calls"]))
    share = 100 * tokens["main_calls_over_first"] / max(tokens["main_calls"], 1)
    if share >= 25:
        add("Run /handoff then /clear between tasks, or lower WORKBENCH_CONTEXT_FIRST to be told earlier.",
            "%.0f%% of main-session calls had %s or more tokens of context." % (share, f"{workbench_context.FIRST:,}"))
        add("Consider the --lean profile of install.py (lower autoCompactWindow, shorter outputs, haiku subagents).",
            "Those %d calls reread that context; %s cache-read tokens in all." % (
                tokens["main_calls_over_first"], f"{tokens['cache_read']:,}"))
        if data["active_mode"] in (None, "default"):
            add("Try the work modes (python3 install.py --apply --modes, then /coding, /document, /research or /data) "
                "to turn off what a task does not need.", "No work mode is set and context is often large.")
    web = [leaks[k] for k in ("bulky WebFetch result", "bulky WebSearch result") if k in leaks]
    if web:
        add("Delegate web reading to the web-reader subagent.",
            "%d bulky web results, about %.1f%% of tool-result characters could have stayed out (estimated)." % (
                sum(x["count"] for x in web), 100 * sum(x["cut"] for x in web) / total))
    if "large un-ranged Read" in leaks:
        x = leaks["large un-ranged Read"]
        add("Keep the read guard on; give wide searches to the scout subagent.",
            "%d whole-file reads over the limit, about %.1f%% of tool-result characters (estimated)." % (
                x["count"], 100 * x["cut"] / total))
    if "Bash failure streak" in leaks:
        x = leaks["Bash failure streak"]
        add("Hand repeated failures to the debugger subagent.",
            "%d streaks of 3 or more failures, %d failed calls." % (x["count"], x["failed_calls"]))
    for name in BIG_INPUT:
        x = leaks.get("oversized %s input" % name)
        if x:
            add("Give long writing and scripts to the implementer subagent.",
                "%d oversized %s inputs, %s characters." % (x["count"], name, f"{x['chars']:,}"))
            break
    return out


def recommend_quantitative(q):
    """At most 3, each naming the number it rests on."""
    out = []

    def add(action, because):
        out.append({"action": action, "because": because})

    length, best = q["mean_session_replies"], q["optimal_reset_replies"]
    if best and length and length > 1.5 * best:
        add("Reset sooner: /handoff, then /clear at a finished step.",
            "Sessions average %.1f replies; the estimated best is about %d (estimate)." % (length, best))
    if (q["duplicate_read_chars"] or 0) >= 10000:
        add("Do not reread an unchanged range; note what was found, or Grep for it.",
            "%d repeat reads brought in %s characters again (measured)." % (
                q["duplicate_reads"], f"{q['duplicate_read_chars']:,}"))
    if q["context_snr_db"] is not None and q["context_snr_db"] < 3:
        add("Give failing commands and long output to a subagent.",
            "Average signal to noise of tool results is %.1f dB (estimate)." % q["context_snr_db"])
    if q["cache_hit_ratio"] is not None and q["cache_hit_ratio"] < 0.5:
        add("Keep model, tools and instructions unchanged within a session so the cache is reused.",
            "Only %.0f%% of input tokens came from the cache (measured)." % (100 * q["cache_hit_ratio"]))
    return out[:3]


def quantitative_lines(q):
    def num(key, form="{:,}"):
        return "n/a" if q[key] is None else form.format(q[key])

    lines = ["", "(e) Quantitative efficiency",
             "  reread tax: %s times reading once (estimate)" % num("reread_tax_multiplier"),
             "  cache hit ratio: %s of input tokens (measured)" % num("cache_hit_ratio", "{:.1%}"),
             "  effective cost index: %s of the uncached cost (estimate, list price weights)" % num(
                 "effective_cost_index"),
             "  context signal to noise: %s (estimate)" % num("context_snr_db", "{} dB"),
             "  replies per session: %s measured; best reset about %s (estimate, +%s tokens per reply)" % (
                 num("mean_session_replies"), num("optimal_reset_replies"), num("growth_tokens_per_reply")),
             "  duplicate reads: %s, %s characters (measured)" % (
                 num("duplicate_reads"), num("duplicate_read_chars"))]
    lines += ["  - %s\n    Because: %s" % (x["action"], x["because"]) for x in q["recommendations"]]
    return lines


def reset_lines(r):
    lines = ["", "(f) Reread tax and handoff cost"]
    if r["sessions"]:
        lines.append("  reread tax per session: median %sx, highest %sx over %d sessions (estimate)" % (
            r["reread_tax_median"], r["reread_tax_highest"], r["sessions"]))
    else:
        lines.append("  reread tax per session: not measurable")
    if r["handoff_cost_estimate"] is None:
        lines.append("  handoff cost H: %s (assumption; %d resets with %d replies after them, %d needed to estimate)" % (
            f"{r['handoff_cost_current']:,}", r["resets"], REBUILD_REPLIES, MIN_RESETS))
    else:
        lines.append("  handoff cost H: about %s (estimate from %d resets: %d compactions, %d /clear)" % (
            f"{r['handoff_cost_estimate']:,}", r["resets"], r["compactions"], r["clears"]))
        lines.append("    median of input + 1.25 x cache writes in the first %d replies after a reset, / %.1f; "
                     "leaves out writing the summary or note" % (REBUILD_REPLIES, CACHE_READ_PRICE))
    if r["suggested"]:
        lines.append("  suggested: WORKBENCH_HANDOFF_COST=%d (now %d)" % (r["suggested"], r["handoff_cost_current"]))
    return lines


def routing_lines(r):
    models = ", ".join("%s %d" % x for x in r["subagent_calls_by_model"].items())
    return ["", "(g) Routing and parallelism",
            "  subagent launches: %d; replies launching 2 or more at once: %d, largest %d (measured)" % (
                r["launches"], r["parallel_replies"], r["largest_batch"]),
            "  subagent API replies by model: %s (measured)" % (models or "none"),
            "  parallel agents worth running: about %d (assumption: %.0f%% of the work splits, %.0f%% overhead each)" % (
                r["assumed_parallel_bound"], 100 * PARALLEL_P, 100 * OVERHEAD_C),
            "  a cheaper model pays off above about %.0f%% first-pass success (assumption: cost %d against %d at "
            "%.0f%%, debugging %d); the logs do not record success" % (
                100 * r["assumed_cheap_pass_needed"], CHEAP_COST, STRONG_COST, 100 * STRONG_PASS, DEBUG_COST)]


def suggest_first(report, reset):
    """WORKBENCH_CONTEXT_FIRST as the size reached N* replies after a reset, or None. An estimate."""
    growth = statistics.mean(report.growth) if report.growth else 0
    handoff = reset["handoff_cost_estimate"]  # None below MIN_RESETS
    if not handoff or not growth or not report.bases:
        return None
    replies = workbench_math.optimal_reset_turns(handoff, growth)
    value = int(round(statistics.median(report.bases) + growth * replies, -4))
    value = max(workbench_context.ROT_FIRST, min(CONTEXT_FIRST_MAX, value))
    return value if abs(value - workbench_context.FIRST) >= 0.2 * workbench_context.FIRST else None


def tuning_plan(report, days):
    data = report.data(days)
    reset = data["reset_cost"]
    recs = []

    def add(action, because):
        recs.append({"action": action, "because": because})

    settings = {"resets": reset["resets"], "min_resets": MIN_RESETS,
                "WORKBENCH_CONTEXT_FIRST": suggest_first(report, reset),
                "WORKBENCH_HANDOFF_COST": reset["suggested"]}
    for name, now in (("WORKBENCH_CONTEXT_FIRST", workbench_context.FIRST),
                      ("WORKBENCH_HANDOFF_COST", workbench_context.HANDOFF_COST)):
        if settings[name]:
            add("Set %s=%d (now %d)." % (name, settings[name], now),
                "Estimated from %d resets in the logs." % reset["resets"])

    top_files = [{"name": safe_name(n), "chars": c} for n, c in report.read_names.most_common(3)]
    if top_files:
        add("Grep, then Read ranges of: %s." % ", ".join(x["name"] for x in top_files),
            "Large un-ranged reads of them brought in %s characters." % f"{sum(x['chars'] for x in top_files):,}")
    for leak in data["leaks"][:3]:
        if leak["source"] != "large un-ranged Read":
            add("Reduce the leak source \"%s\" (delegate it or ask for less)." % leak["source"],
                "%d cases, %s characters." % (leak["count"], f"{leak['chars']:,}"))

    noisy = [dict({"oversize_results": 0, "oversize_chars": 0, "failed_results": 0}, tool=tool, **counts)
             for tool, counts in report.noisy.items()]
    noisy = [x for x in noisy if max(x["oversize_results"], x["failed_results"]) >= MIN_CLUSTER]
    noisy.sort(key=lambda x: (-x["oversize_chars"], -x["failed_results"], x["tool"]))
    for x in noisy[:3]:
        add("Narrow %s calls or hand them to a subagent." % x["tool"],
            "%d results over %s characters (%s in all), %d failed results." % (
                x["oversize_results"], f"{workbench_context.BIG_RESULT:,}", f"{x['oversize_chars']:,}",
                x["failed_results"]))

    clusters = [{"tool": tool, "kind": kind, "count": n}
                for (tool, kind), n in sorted(report.failures.items(), key=lambda x: (-x[1], x[0]))
                if n >= MIN_CLUSTER][:8]
    rerun = any(x["tool"] in ("Bash", "PowerShell") for x in clusters)
    if rerun:
        add("Rerun python3 tools/pitfalls.py and review its draft.",
            "%d repeated shell failure clusters of %d or more." % (
                sum(x["tool"] in ("Bash", "PowerShell") for x in clusters), MIN_CLUSTER))

    rows = []
    for mode, level in sorted({key[:2] for key in report.turns}):
        yes, no = report.turns[mode, level, True], report.turns[mode, level, False]
        rows.append({"mode": mode, "level": level, "turns": yes + no, "delegated": yes, "none": no,
                     "ratio": round(yes / (yes + no), 2)})
        if yes + no >= MIN_CLUSTER and yes * 2 < yes + no:
            add("Delegate %s turns (mode: %s) to %s." % (level, mode, " / ".join(DELEGATES)),
                "Only %d of %d such turns launched one." % (yes, yes + no))

    return {"days": days, "files": report.files, "active_mode": data["active_mode"], "settings": settings,
            "leaks": [{k: x[k] for k in ("source", "count", "chars")} for x in data["leaks"][:5]],
            "top_files": top_files, "top_tools": data["tool_results"]["by_tool"], "noisy_tools": noisy[:5],
            "failure_clusters": clusters, "rerun_pitfalls": rerun,
            "delegation": {"sized_turns": sum(report.turns.values()), "unsized_turns": report.unsized, "rows": rows},
            "recommendations": recs}


def tuning_report(plan):
    s, d = plan["settings"], plan["delegation"]
    lines = ["Tuning plan: %d files%s; active mode: %s" % (
        plan["files"], "" if plan["days"] is None else ", last %d days" % plan["days"], plan["active_mode"] or "none")]
    if s["resets"] < s["min_resets"]:
        lines.append("Settings: none suggested, %d resets in the logs and %d needed." % (s["resets"], s["min_resets"]))
    lines.append("Top tools by characters: %s" % (
        ", ".join("%s %s" % (t, f"{c:,}") for t, c in plan["top_tools"].items()) or "none"))
    lines.append("Repeated failure clusters: %s" % (", ".join(
        "%s %s x%d" % (x["tool"], x["kind"], x["count"]) for x in plan["failure_clusters"]) or "none"))
    lines.append("Rerun tools/pitfalls.py: %s" % ("yes" if plan["rerun_pitfalls"] else "no"))
    lines.append("Delegation in L2/L3 turns (%d sized, %d of unknown size):" % (d["sized_turns"], d["unsized_turns"]))
    lines += ["  mode %s, %s: %d of %d delegated, %d did not" % (
        x["mode"], x["level"], x["delegated"], x["turns"], x["none"]) for x in d["rows"]]
    if not d["rows"]:
        lines.append("  cannot be told: no L2 or L3 routing note in the logs.")
    elif any(x["mode"] == "unknown" for x in d["rows"]):
        lines.append("  mode unknown: the logs do not say which mode those turns ran in.")
    lines.append("Recommendations: %d" % len(plan["recommendations"]))
    lines += ["  - %s\n    Because: %s" % (x["action"], x["because"]) for x in plan["recommendations"]]
    return "\n".join(lines)


def analyze(root, days=None):
    return scan(root, days).data(days)


def scan(root, days=None):
    since = None
    if days is not None:
        start = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days)
        since = start.strftime("%Y-%m-%dT%H:%M:%S")
    report = Report()
    for path in sorted(glob.glob(os.path.join(glob.escape(root), "**", "*.jsonl"), recursive=True)):
        try:
            if since and os.path.getmtime(path) < start.timestamp():
                continue  # nothing in it can be inside the window
        except OSError:
            continue
        report.add_file(path, "subagents" in os.path.relpath(path, root).split(os.sep), since)
    return report


def show(value):
    if value is None:
        return "not measurable"
    return f"{value:,}" if isinstance(value, int) else str(value)


def prefix_size():
    """Characters this kit adds to every session: the hook's rules per mode and the listed descriptions.
    A skill with disable-model-invocation is not listed to the model, so it is left out."""
    setup = os.path.join(os.path.dirname(HERE), "setup")
    rules = {mode: len(workbench_session.CORE) + 1 + len(workbench_session.mode_rules(mode, plugin=True))
             for mode in workbench_modes.TOOLS}
    described = 0
    for path in glob.glob(os.path.join(setup, "agents", "*.md")) + glob.glob(os.path.join(setup, "skills", "*", "SKILL.md")):
        with open(path, encoding="utf-8") as f:
            head = f.read(4000)
        if re.search(r"^disable-model-invocation:\s*true", head, re.M):
            continue
        found = re.search(r'^description:\s*(.*)$', head, re.M)
        described += len(found.group(1).strip('"')) if found else 0
    return {"rules_chars_by_mode": rules, "description_chars": described,
            "estimated_tokens": (max(rules.values()) + described) // 4}


def text_report(data):
    t, h = data["tokens"], data["hooks"]
    lines = ["Session logs: %d files%s" % (data["files"], "" if data["days"] is None else ", last %d days" % data["days"]),
             "", "(a) Tokens (measured)",
             "  calls %s (subagent %s), over 200k context: %s" % (
                 show(t["calls"]), show(t["subagent_calls"]), show(t["calls_over_200k"])),
             "  input %s | cache write %s | cache read %s | output %s" % tuple(show(t[n]) for n, _ in USAGE),
             "", "(b) Leak sources, main sessions, ranked by characters",
             "  tool results: %s, %s characters" % (
                 show(data["tool_results"]["count"]), show(data["tool_results"]["chars"]))]
    for leak in data["leaks"]:
        extra = ", %s cuttable (estimated)" % show(leak["cut"]) if "cut" in leak else ""
        if "failed_calls" in leak:
            extra = ", %d failed calls" % leak["failed_calls"]
        if leak.get("top_files"):
            extra += "; top: " + ", ".join(leak["top_files"])
        lines.append("  %-24s %4d x %11s chars%s" % (leak["source"], leak["count"], show(leak["chars"]), extra))
    if not data["leaks"]:
        lines.append("  none found")
    g, r, s, c = h["guard"], h["read_guard"], h["stop_gate"], h["compactions"]
    lines += ["", "(c) Hooks (%s hook records in the logs)" % show(h["hook_records"]),
              "  guard asks: recorded %s; estimated %s on replaying %s distinct commands" % (
                  show(g["asks_recorded"]), show(g["asks_estimated"]), show(g["distinct_commands"]))]
    lines += ["    %d x %s" % (n, reason) for reason, n in sorted(g["asks_by_reason"].items(), key=lambda x: -x[1])]
    lines += ["  read guard: denies %s, Grep caps %s; estimated %s characters still cuttable" % (
                  show(r["denies_recorded"]), show(r["grep_caps_recorded"]), show(r["cut_chars_estimated"])),
              "  trim: commands wrapped %s; lines saved: not measurable" % show(h["trim"]["wraps_recorded"]),
              "  context notes: recorded %s" % show(h["context_notes"]["recorded"]),
              "  nudge: recorded %s; estimated %s triggers" % (
                  show(h["nudge"]["recorded"]), show(h["nudge"]["triggers_estimated"])),
              "  stop gate (opt-in): blocks seen %s; estimated %s of %s turns if enabled" % (
                  show(s["blocks_recorded"]), show(s["blocks_estimated_if_enabled"]), show(s["turns"])),
              "  stop gate by mode: %s" % ", ".join("%s %s" % (m, show(n)) for m, n in s["blocks_by_mode"].items()),
              "  inline index hits: %s; subsumed-range blocks: %s" % (
                  show(h["index"]["hits_recorded"]), show(h["subsumed_ranges"]["blocks_recorded"])),
              "  orchestrate guard: trigger A %s, B %s, C %s" % tuple(show(h["orchestrate_guard"][t]) for t in "abc"),
              "  prefix (estimated): about %s tokens per session" % show(data["prefix"]["estimated_tokens"]),
              "  compactions: %s %s, average size before %s" % (
                  show(c["recorded"]), c["by_trigger"] or "", show(c["avg_pre_tokens"])),
              "", "(d) Recommendations"]
    lines += ["  - %s\n    Because: %s" % (x["action"], x["because"]) for x in data["recommendations"]]
    lines.insert(1, "Active work mode: %s" % (data["active_mode"] or "none"))
    if not data["recommendations"]:
        lines.append("  none: nothing measured calls for a change")
    lines += quantitative_lines(data["quantitative"])
    lines += reset_lines(data["reset_cost"]) + routing_lines(data["routing"])
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Read-only diagnosis of local session logs.")
    ap.add_argument("--days", type=int, help="only the last N days")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--tuning-plan", action="store_true", help="only evidence-backed tuning recommendations")
    ap.add_argument("--root", default=os.path.expanduser("~/.claude/projects"), help="log folder")
    args = ap.parse_args(argv)
    if args.days is not None and not 0 <= args.days <= 36500:
        ap.error("--days must be between 0 and 36500")
    if args.tuning_plan:
        data, render = tuning_plan(scan(args.root, args.days), args.days), tuning_report
    else:
        data, render = analyze(args.root, args.days), text_report
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")  # a file name the console cannot encode
    print(json.dumps(data, indent=2) if args.json else render(data))
    return 0


if __name__ == "__main__":
    sys.exit(main())
