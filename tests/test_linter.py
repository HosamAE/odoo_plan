import os
import sys
import unittest

TOOLS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

import linter  # noqa: E402


class TestLinterEnvironment(unittest.TestCase):
    def test_the_linters_print_utf8_whatever_the_console_code_page_is(self):
        """On a machine whose console is cp1256 or cp1252, pylint crashed on a name such as "Öst" (F0002) and the
        file was not checked at all; the report said so only as a message among thousands."""
        env = linter.odoo_env("19")
        self.assertEqual(env["PYTHONIOENCODING"], "utf-8")
        self.assertEqual(env["PYTHONUTF8"], "1")


if __name__ == "__main__":
    unittest.main()
