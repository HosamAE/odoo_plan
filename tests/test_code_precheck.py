"""code_precheck: the changed files are read before Odoo is started, and the answer says which module needs -u."""
import os
import sys
import tempfile
import unittest

TOOLS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

import code_precheck  # noqa: E402


class TestPrecheck(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.mod = os.path.join(self.tmp.name, "my_mod")
        os.makedirs(os.path.join(self.mod, "models"))
        os.makedirs(os.path.join(self.mod, "static", "src"))
        self.write("__manifest__.py", "{'name': 'x', 'data': ['views/a.xml']}")

    def write(self, relative, text):
        path = os.path.join(self.mod, *relative.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path

    def test_valid_model_asks_for_an_upgrade_of_its_module(self):
        path = self.write("models/m.py", "x = 1\n")
        result = code_precheck.precheck([path])
        self.assertEqual(result["problems"], [])
        self.assertEqual(result["upgrade"], ["my_mod"])

    def test_javascript_needs_no_upgrade(self):
        path = self.write("static/src/a.js", "let x = ;")
        result = code_precheck.precheck([path])
        self.assertEqual(result, {"problems": [], "upgrade": [], "skipped": 0})

    def test_syntax_error_names_the_line_and_does_not_suggest_upgrade(self):
        path = self.write("models/m.py", "a = 1\nif a\n    b = 2\n")
        result = code_precheck.precheck([path])
        self.assertEqual(result["upgrade"], [])
        problem = result["problems"][0]
        self.assertEqual(problem["line"], 2)
        self.assertEqual(problem["module"], "my_mod")
        self.assertIn("colon", problem["advice"])

    def test_broken_xml_and_duplicate_ids(self):
        broken = self.write("views/a.xml", "<odoo><record id='a'></odoo>")
        dup = self.write("views/b.xml", "<odoo><record id='a'/><record id='a'/></odoo>")
        result = code_precheck.precheck([broken, dup])
        self.assertEqual(len(result["problems"]), 2)
        self.assertIn("not well formed", result["problems"][0]["message"])
        self.assertIn("used twice", result["problems"][1]["message"])

    def test_manifest_lists_a_missing_file(self):
        result = code_precheck.precheck([os.path.join(self.mod, "__manifest__.py")])
        self.assertIn("views/a.xml", result["problems"][0]["message"])

    def test_csv_with_a_shifted_row(self):
        path = self.write("security/a.csv", "id,name,x\n1,a,b\n2,c\n")
        result = code_precheck.precheck([path])
        self.assertEqual(result["problems"][0]["line"], 3)

    def test_file_outside_any_module_is_skipped(self):
        stray = os.path.join(self.tmp.name, "stray.py")
        with open(stray, "w", encoding="utf-8") as handle:
            handle.write("x = 1")
        self.assertEqual(code_precheck.precheck([stray])["skipped"], 1)


if __name__ == "__main__":
    unittest.main()
