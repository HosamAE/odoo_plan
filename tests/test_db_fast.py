"""`odoo-ai test --fast`: the connection it uses and the verdict it gives.

Two things failed the first time it was run on a real project: it looked
for its template database with no user and no password (so it never got
as far as a test), and once it ran, a green run was reported as failed
because Odoo's own `mail` module prints the word ERROR about its
description on every install.
"""
import os
import sys
import tempfile
import unittest

TOOLS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

import db_fast  # noqa: E402

GREEN = ("2026 ERROR db odoo.addons.mail: <string>:38: (ERROR/3) Unexpected indentation.\n"
         "2026 INFO db odoo.tests.result: 0 failed, 0 error(s) of 85 tests when loading database 'x'")
RED = ("odoo.addons.m.tests.t: FAIL: TestX.test_y\n"
       "Traceback (most recent call last):\n"
       "2026 ERROR db odoo.tests.result: 1 failed, 0 error(s) of 5 tests when loading database 'x'")


class TestVerdict(unittest.TestCase):
    def test_a_green_run_is_green_whatever_else_the_log_says(self):
        self.assertTrue(db_fast.judge_run(0, GREEN)[0])

    def test_a_failed_test_is_named(self):
        success, failures = db_fast.judge_run(0, RED)
        self.assertFalse(success)
        self.assertIn("FAIL: TestX.test_y", failures)

    def test_errors_count_as_failures_too(self):
        out = "odoo.tests.result: 0 failed, 2 error(s) of 9 tests when loading database 'x'"
        self.assertFalse(db_fast.judge_run(0, out)[0])

    def test_a_run_where_no_test_ran_is_not_a_pass(self):
        success, failures = db_fast.judge_run(0, "nothing about tests here")
        self.assertFalse(success)
        self.assertIn("no test ran", failures)

    def test_a_failing_exit_code_is_a_failure_even_with_a_green_line(self):
        self.assertFalse(db_fast.judge_run(1, GREEN)[0])

    def test_the_results_of_several_databases_add_up(self):
        out = ("odoo.tests.result: 0 failed, 0 error(s) of 10 tests when loading database 'a'\n"
               "odoo.tests.result: 1 failed, 0 error(s) of 3 tests when loading database 'a'")
        self.assertFalse(db_fast.judge_run(0, out)[0])


class TestConnection(unittest.TestCase):
    def _conf(self, text):
        tmp = tempfile.NamedTemporaryFile("w", suffix=".conf", delete=False, encoding="utf-8")
        self.addCleanup(os.unlink, tmp.name)
        tmp.write(text)
        tmp.close()
        return tmp.name

    def test_the_conf_supplies_host_port_user_and_password(self):
        conf = self._conf("[options]\ndb_host = db.example\ndb_port = 5433\n"
                          "db_user = tester\ndb_password = s3cret%x\n")
        env = db_fast.db_env(conf)
        self.assertEqual(
            (env["PGHOST"], env["PGPORT"], env["PGUSER"], env["PGPASSWORD"]),
            ("db.example", "5433", "tester", "s3cret%x"))

    def test_false_in_the_conf_means_unset_and_does_not_override(self):
        conf = self._conf("[options]\ndb_host = False\ndb_password = False\n")
        base = dict(os.environ)
        base.pop("PGPASSWORD", None)
        old = os.environ.pop("PGPASSWORD", None)
        try:
            self.assertNotIn("PGPASSWORD", db_fast.db_env(conf))
            self.assertNotEqual(db_fast.db_env(conf).get("PGHOST"), "False")
        finally:
            if old is not None:
                os.environ["PGPASSWORD"] = old

    def test_no_conf_changes_nothing(self):
        self.assertEqual(db_fast.db_env(None), dict(os.environ))

    def test_the_password_never_reaches_a_command_line(self):
        """It travels in the environment: `python -c "..."` is visible to
        every process listing."""
        self.assertNotIn("PGPASSWORD", db_fast.CONNECT)
        self.assertNotIn("password", db_fast.CONNECT)

    def test_the_project_conf_is_found_from_a_folder_below_it(self):
        with tempfile.TemporaryDirectory() as root:
            project = os.path.join(root, "Proj")
            os.makedirs(os.path.join(project, "mod", "tests"))
            for name in ("Other.conf", "Proj.conf"):
                open(os.path.join(project, name), "w").close()
            found = db_fast.find_default_conf(os.path.join(project, "mod", "tests"))
            self.assertEqual(os.path.basename(found), "Proj.conf")


class TestRunShape(unittest.TestCase):
    """What `run_fast_clean_test` hands back, with the subprocesses faked."""

    def _run(self, output, returncode=0):
        from unittest import mock
        fake = mock.Mock(returncode=returncode, stdout=output, stderr="")
        with mock.patch.object(db_fast, "find_odoo_paths", return_value=("python", "odoo-bin")), \
                mock.patch.object(db_fast, "check_database_exists", return_value=True), \
                mock.patch.object(db_fast.subprocess, "run", return_value=fake):
            return db_fast.run_fast_clean_test("a_module")

    def test_failures_come_back_as_lines_of_text_not_characters(self):
        """The CLI prints `failures` as it is. It was a string joined AGAIN,
        so a failing run printed one character per line - and a passing
        run never showed it."""
        result = self._run(RED)
        self.assertFalse(result["success"])
        self.assertIsInstance(result["failures"], str)
        self.assertIn("odoo.addons.m.tests.t: FAIL: TestX.test_y", result["failures"].splitlines())

    def test_a_green_run_has_no_failures(self):
        result = self._run(GREEN)
        self.assertTrue(result["success"])
        self.assertEqual(result["failures"], "")


class TestSafeNames(unittest.TestCase):
    """A module name goes into a CREATE DATABASE statement: it must be a plain name."""

    def test_plain_names_pass(self):
        self.assertEqual(db_fast.safe_name("sale_stock2"), "sale_stock2")

    def test_anything_else_is_refused(self):
        for bad in ("x; DROP DATABASE postgres", "a-b", "a b", "", "a'b", "../x"):
            with self.assertRaises(ValueError, msg=bad):
                db_fast.safe_name(bad)

    def test_the_fast_test_refuses_before_touching_anything(self):
        with self.assertRaises(ValueError):
            db_fast.run_fast_clean_test("x; DROP DATABASE postgres")


if __name__ == "__main__":
    unittest.main()
