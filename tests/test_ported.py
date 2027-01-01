"""Behaviour taken over from the removed plugins."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "setup" / "hooks"))
import workbench_compact as compact  # noqa: E402
import workbench_fast_check as fast  # noqa: E402


class Ported(unittest.TestCase):
    def test_design_mistakes(self):
        bad = '<img src="a.png">\n<meta content="user-scalable=no">\na { outline: none; font-size: 10px }'
        found = fast.design_error(bad)
        for word in ("alt", "zoom", "focus", "12px"):
            self.assertIn(word, found)
        good = '<img src="a.png" alt="">\na { outline: none; font-size: 16px } a:focus-visible { color: red }'
        self.assertIsNone(fast.design_error(good))

    def test_edited_files_after_compaction(self):
        with tempfile.TemporaryDirectory() as folder:
            def use(path):
                return json.dumps({"message": {"content": [{"type": "tool_use", "name": "Edit", "input": {"file_path": path}}]}})
            log = Path(folder) / "t.jsonl"
            log.write_text("\n".join([use(os.path.join(folder, "a.py")), "broken \"tool_use\"", use("/etc/hosts")]))
            text = compact.edited({"transcript_path": str(log)}, folder)
        self.assertTrue(text.endswith(": a.py"), text)


if __name__ == "__main__":
    unittest.main()
