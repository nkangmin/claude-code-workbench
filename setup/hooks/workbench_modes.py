#!/usr/bin/env python3
"""Single source of truth for the modes (default plus five work modes (imported by hooks; skills scripts stay standalone,
a parity test checks their copies). Standard library only, no side effects."""

DEFAULT = "default"  # no mode file or an unknown value: no mode rules, no stop gate, no B/C orchestrate triggers
WORK_MODES = ("coding", "document", "research", "data", "design")  # the modes with rules, a helper tool and a skill plan
MODES = (DEFAULT,) + WORK_MODES
TOOLS = {"coding": "code_map.py", "document": "doc_lint.py", "research": "research_ledger.py", "data": "data_profile.py",
         "design": "design_lint.py"}
# Which of the mode-bound agents are on or parked per mode; a copy of AGENT_POLICY in mode_backup.py (parity test).
AGENTS = {
    "coding": {"on": ("implementer", "debugger", "architect"), "off": ()},
    "data": {"on": ("implementer", "debugger"), "off": ("architect",)},
    "document": {"on": ("implementer",), "off": ("debugger", "architect")},
    "research": {"on": (), "off": ("implementer", "debugger", "architect")},
    "design": {"on": ("implementer",), "off": ("debugger", "architect")},
}
# Stop gate per mode: edits to these suffixes count (coding: code files, the default) and the reason names the checker.
GATES = {
    "document": ((".md", ".txt", ".rst"),
                 "Workbench: you edited documents this turn and checked nothing after the last edit. "
                 "Run doc_lint.py on them and show the result, or say plainly what was not checked and why."),
    "research": ((".md", ".txt", ".rst"),
                 "Workbench: you edited research notes this turn and checked nothing after the last edit. "
                 "Run research_ledger.py on them and show the result, or say plainly what was not checked and why."),
    "data": ((".csv", ".json", ".yaml", ".yml", ".toml"),
             "Workbench: you edited data or config files this turn and checked nothing after the last edit. "
             "Run data_profile.py or a test on them and show the result, or say plainly what was not checked and why."),
    "design": ((".svg", ".css", ".html", ".htm", ".json"),
               "Workbench: you edited design files this turn and checked nothing after the last edit. "
               "Run design_lint.py on them and show the result, or say plainly what was not checked and why."),
}
