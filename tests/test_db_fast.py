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


if __name__ == "__main__":
    unittest.main()
