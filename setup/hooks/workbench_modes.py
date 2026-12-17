#!/usr/bin/env python3
"""Single source of truth for the four work modes (imported by hooks; skills scripts stay standalone,
a parity test checks their copies). Standard library only, no side effects."""

MODES = ("coding", "document", "research", "data")
TOOLS = {"coding": "code_map.py", "document": "doc_lint.py", "research": "research_ledger.py", "data": "data_profile.py"}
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
}
