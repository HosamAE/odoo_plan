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


class TestChangedMode(unittest.TestCase):
    """--changed: which modules, which sweeps, and the template's name."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = self._tmp.name
        for module in ("mod_a", "mod_b"):
            os.makedirs(os.path.join(self.repo, module))
            open(os.path.join(self.repo, module, "__manifest__.py"), "w").write("{}")
        os.makedirs(os.path.join(self.repo, "docs"))
        self._git = ci_local._git
        self.addCleanup(setattr, ci_local, "_git", self._git)

    def _fake_git(self, outputs):
        def fake(repo, *args):
            return outputs.get(args[0] + " " + args[1], "")
        ci_local._git = fake

    def test_only_folders_with_a_manifest_count_once_each(self):
        self._fake_git({"diff --name-only": "mod_a/models/x.py\nmod_a/views/y.xml\ndocs/readme.md\nnofolder.txt"})
        self.assertEqual(ci_local.changed_modules(self.repo, "origin/x"), ["mod_a"])

    def test_untracked_new_modules_are_included(self):
        self._fake_git({"ls-files --others": "mod_b/__manifest__.py"})
        self.assertEqual(ci_local.changed_modules(self.repo, "origin/x"), ["mod_b"])

    def test_sweeps_name_their_modules_and_skip_comments(self):
        os.makedirs(os.path.join(self.repo, ".github"))
        open(os.path.join(self.repo, ci_local.SWEEPS_FILE), "w").write(
            "# cross-module\n/base_x:TestMenu\n\n/base_x:TestReads\n/other_y\n")
        tags, modules = ci_local.sweep_tags(self.repo)
        self.assertEqual(tags, ["/base_x:TestMenu", "/base_x:TestReads", "/other_y"])
        self.assertEqual(modules, ["base_x", "other_y"])

    def test_no_sweeps_file_means_no_sweeps(self):
        self.assertEqual(ci_local.sweep_tags(self.repo), ([], []))

    def test_the_template_name_is_safe_for_a_database(self):
        self.assertEqual(ci_local.template_name("My-Project 2"), "my_project_2_ci_all")

    def test_a_template_is_stale_when_the_module_register_changes(self):
        stamp = os.path.join(self.repo, "template.json")
        self.assertFalse(ci_local._template_ok(stamp, "a,b"))
        import json
        json.dump({"register": ci_local._register_stamp("a,b")}, open(stamp, "w"))
        self.assertTrue(ci_local._template_ok(stamp, "a,b"))
        self.assertFalse(ci_local._template_ok(stamp, "a,b,c"))


if __name__ == "__main__":
    unittest.main()
