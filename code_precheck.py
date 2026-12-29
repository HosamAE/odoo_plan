"""Look at the code that just changed, before Odoo does: does it parse, and does the database need an upgrade?

`odoo-ai server precheck --files a.py b.xml` answers, for every changed file:
  - problems  a syntax error, an XML that is not well formed, a manifest listing a file that is not there ...
              each with the file, the line and a sentence a person can act on;
  - upgrade   the modules whose database part changed (models, views, data, security, manifest). A change to
              JavaScript, SCSS or a QWeb template of the web client needs no upgrade: assets are rebuilt by a reload.
Nothing here starts Odoo, so it answers in milliseconds and is safe to run on every save.
"""
import ast
import csv
import io
import os
import xml.etree.ElementTree as ET

#: Folders whose files are loaded by the web client, not stored in the database.
ASSET_DIRS = ("static",)
DATA_SUFFIXES = (".py", ".xml", ".csv")


def find_module(path):
    """(module_dir, name) of the Odoo module that owns `path`, or (None, None)."""
    folder = os.path.dirname(os.path.abspath(path))
    while True:
        if os.path.isfile(os.path.join(folder, "__manifest__.py")):
            return folder, os.path.basename(folder)
        parent = os.path.dirname(folder)
        if parent == folder:
            return None, None
        folder = parent


def _problem(path, line, message, advice):
    return {"file": path, "line": line, "message": message, "advice": advice}


def check_python(path, text):
    try:
        ast.parse(text, filename=path)
    except SyntaxError as error:
        line = error.lineno or 1
        what = error.msg or "invalid syntax"
        advice = "Python cannot read this line, so Odoo would stop while importing the module."
        if "indent" in what.lower():
            advice = "The indentation does not match the lines around it (mix of tabs and spaces, or one level too many)."
        elif "never closed" in what or "unexpected EOF" in what or "was never closed" in what:
            advice = "A bracket or quote opened here is never closed. Look at this line and the ones just before it."
        elif "expected ':'" in what:
            advice = "A line that opens a block (if, for, def, class) must end with a colon."
        return [_problem(path, line, f"Syntax error: {what}", advice)]
    return []


def check_xml(path, text):
    try:
        root = ET.fromstring(text.encode("utf-8") if isinstance(text, str) else text)
    except ET.ParseError as error:
        line, column = error.position if hasattr(error, "position") else (1, 0)
        return [_problem(path, line, f"The XML is not well formed: {error}",
                         "A tag is not closed or not nested properly. Odoo refuses the whole file while loading it.")]
    problems, seen = [], {}
    for node in root.iter():
        xml_id = node.get("id")
        if node.tag in ("record", "template", "menuitem") and xml_id:
            if xml_id in seen:
                problems.append(_problem(path, 1, f"The id '{xml_id}' is used twice in this file",
                                         "The second one silently replaces the first. Rename one of them "
                                         f"(the first is element number {seen[xml_id]})."))
            seen[xml_id] = len(seen) + 1
    return problems


def check_csv(path, text):
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        return []
    width = len(rows[0])
    for number, row in enumerate(rows[1:], start=2):
        if row and len(row) != width:
            return [_problem(path, number, f"Row has {len(row)} columns, the header has {width}",
                             "Odoo reads the file column by column; a missing or extra comma shifts every value after it.")]
    return []


def check_manifest(path, text):
    try:
        data = ast.literal_eval(text.strip())
    except (ValueError, SyntaxError) as error:
        line = getattr(error, "lineno", 1) or 1
        return [_problem(path, line, f"The manifest is not a plain dictionary: {error}",
                         "__manifest__.py may hold only one dictionary literal (no code, no variables).")]
    if not isinstance(data, dict):
        return [_problem(path, 1, "The manifest is not a dictionary", "It must be one { ... } with name, depends, data.")]
    folder = os.path.dirname(path)
    problems = []
    for key in ("data", "demo"):
        for relative in data.get(key, []) or []:
            if not os.path.isfile(os.path.join(folder, relative)):
                line = next((n for n, row in enumerate(text.splitlines(), 1) if relative in row), 1)
                problems.append(_problem(path, line, f"'{relative}' is listed in '{key}' but the file is not there",
                                         "Odoo stops while loading the module. Create the file, fix the path or remove the line."))
    return problems


def needs_upgrade(path, module_dir):
    """Does a change to this file need `-u <module>`?"""
    relative = os.path.relpath(path, module_dir).replace("\\", "/")
    first = relative.split("/")[0]
    if first in ASSET_DIRS or first in ("tests", "i18n", "static") or first.startswith("."):
        return False
    return relative.endswith(DATA_SUFFIXES) or relative == "__manifest__.py"


def precheck(files):
    """{problems: [...], upgrade: [module,...], skipped: n} for the changed files."""
    problems, upgrade, skipped = [], [], 0
    for path in files:
        path = os.path.abspath(path)
        module_dir, module = find_module(path)
        if not module or not os.path.isfile(path):
            skipped += 1
            continue
        try:
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
        except (OSError, UnicodeDecodeError) as error:
            problems.append(_problem(path, 1, f"The file cannot be read as UTF-8: {error}", "Save it as UTF-8."))
            continue
        name = os.path.basename(path)
        found = []
        if name == "__manifest__.py":
            found = check_manifest(path, text)
        elif path.endswith(".py"):
            found = check_python(path, text)
        elif path.endswith(".xml"):
            found = check_xml(path, text)
        elif path.endswith(".csv"):
            found = check_csv(path, text)
        for item in found:
            item["module"] = module
        problems.extend(found)
        if not found and needs_upgrade(path, module_dir) and module not in upgrade:
            upgrade.append(module)
    return {"problems": problems, "upgrade": sorted(upgrade), "skipped": skipped}
