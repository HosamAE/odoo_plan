import os
import sys
import tempfile
import unittest

os.environ.setdefault("ODOO_AI_WORKSPACE_LOCAL", "")

TOOLS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

import ci_local  # noqa: E402
import workspace_sync  # noqa: E402


class TestUseLocalOdoo(unittest.TestCase):
    """The CI checks Odoo out into a folder of the runner and a step reads it there; on this machine that
    folder is the Odoo source of the version (without it the step fails with its own usage message)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = self._tmp.name.replace("\\", "/")
        os.makedirs(os.path.join(self._tmp.name, "odoo20", "odoo"))
        for module, name, value in ((ci_local, "WIN_ROOT", self.root), (workspace_sync, "WIN_ROOT", self.root),
                                    (workspace_sync, "FS_ROOT", self._tmp.name)):
            self.addCleanup(setattr, module, name, getattr(module, name))
            setattr(module, name, value)

    def test_the_folder_of_the_runner_becomes_the_local_source(self):
        out = ci_local._use_local_odoo("python .github/scripts/check_frontend_20.py odoo20", ["odoo20"], "20")
        self.assertEqual(out, f"python .github/scripts/check_frontend_20.py {self.root}/odoo20/odoo")

    def test_only_the_whole_word_is_replaced(self):
        script = "pip install x && ls odoo20_extra ./odoo20/addons my-odoo20 && check odoo20"
        out = ci_local._use_local_odoo(script, ["odoo20"], "20")
        self.assertEqual(out, f"pip install x && ls odoo20_extra ./odoo20/addons my-odoo20 && check {self.root}/odoo20/odoo")

    def test_without_the_local_source_the_script_is_left_alone(self):
        self.assertEqual(ci_local._use_local_odoo("check odoo19", ["odoo19"], "19"), "check odoo19")

    def test_no_checkout_step_means_no_change(self):
        self.assertEqual(ci_local._use_local_odoo("echo odoo20", [], "20"), "echo odoo20")


if __name__ == "__main__":
    unittest.main()
