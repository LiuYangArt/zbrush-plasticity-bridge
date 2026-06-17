import json
import tempfile
import unittest
from pathlib import Path

from plasticity_zbrush_bridge.helper_commands import HelperResult, result_path, run_with_result, write_result


class HelperCommandTests(unittest.TestCase):
    def test_write_result_uses_results_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            bridge_dir = Path(tmp)
            path = write_result(bridge_dir, HelperResult(ok=True, operation="op", message="done"))
            self.assertEqual(path, result_path(bridge_dir, "op"))
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertTrue(data["ok"])

    def test_run_with_result_writes_failure_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            bridge_dir = Path(tmp)
            code = run_with_result(bridge_dir, "op", lambda: (_ for _ in ()).throw(RuntimeError("boom")))
            self.assertEqual(code, 1)
            data = json.loads(result_path(bridge_dir, "op").read_text(encoding="utf-8"))
            self.assertFalse(data["ok"])
            self.assertIn("boom", data["error"])
            self.assertTrue((bridge_dir / "bridge.log").exists())


if __name__ == "__main__":
    unittest.main()
