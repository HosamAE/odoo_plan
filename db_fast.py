"""
Odoo Fast Clean Test Runner (db_fast.py)
Creates an ephemeral clean database using a pre-installed Odoo core template,
installs and tests the target module in seconds, and drops the ephemeral database.
Guarantees 100% clean isolation with near-instant execution.
"""

import configparser
import os
import re
import subprocess
import sys
import time

from test_runner import find_odoo_paths

# How the helper scripts below reach PostgreSQL. Host, port, user and
# password come from the environment (see db_env), never from the
# command line: a password in `python -c "..."` is visible to every
# process listing on the machine.
CONNECT = ("psycopg2.connect(dbname='postgres', "
           "host=__import__('os').environ.get('PGHOST', '127.0.0.1'), "
           "port=int(__import__('os').environ.get('PGPORT', '5432')))")


def find_default_conf(start=None):
    """The project's own .conf: the nearest folder upwards from `start`
    that holds one, the file named after the folder preferred."""
    folder = os.path.abspath(start or os.getcwd())
    for _ in range(5):
        try:
            confs = sorted(f for f in os.listdir(folder) if f.endswith(".conf"))
        except OSError:
            confs = []
        if confs:
            preferred = f"{os.path.basename(folder)}.conf"
            return os.path.join(folder, preferred if preferred in confs else confs[0])
        parent = os.path.dirname(folder)
        if parent == folder:
            break
        folder = parent
    return None


def db_env(config_file=None):
    """The process environment plus the connection the .conf names.

    Without it the fast test could not even look for its template
    database: it connected with no user and no password, which fails on
    any server that asks for one - and a real project's always does.
    """
    env = dict(os.environ)
    if config_file and os.path.exists(config_file):
        parser = configparser.ConfigParser(interpolation=None)
        parser.read(config_file, encoding="utf-8")
        options = parser["options"] if parser.has_section("options") else {}
        for key, variable in (("db_host", "PGHOST"), ("db_port", "PGPORT"),
                              ("db_user", "PGUSER"), ("db_password", "PGPASSWORD")):
            value = (options.get(key) or "").strip()
            if value and value.lower() != "false":
                env[variable] = value
    return env


SAFE_NAME = re.compile(r"^[A-Za-z0-9_]+$")


def safe_name(value, what="name"):
    """A module or database name that may go into a SQL statement and a
    command line. Anything else is refused: these names are built into a
    `CREATE DATABASE` statement, which cannot take a bound parameter."""
    if not isinstance(value, str) or not SAFE_NAME.match(value):
        raise ValueError(f"not a safe {what}: {value!r} (letters, digits and _ only)")
    return value


def get_template_db_name(version="19"):
    return f"odoo{version}_clean_base"


def check_database_exists(db_name, python_exe, env=None):
    check_script = f"""
import psycopg2
try:
    conn = {CONNECT}
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute("SELECT 1 FROM pg_database WHERE datname='{db_name}'")
    exists = bool(cur.fetchone())
    conn.close()
    print("EXISTS" if exists else "NOT_FOUND")
except Exception as e:
    print("ERROR:" + str(e))
"""
    res = subprocess.run([python_exe, "-c", check_script], capture_output=True, text=True, env=env)
    return "EXISTS" in res.stdout


def create_template_db(version="19", config_file=None):
    """Initialize a brand-new base template database with Odoo core modules."""
    tpl_name = get_template_db_name(version)
    python_exe, odoo_bin = find_odoo_paths(version)

    print(f"[FAST-TEST] Initializing base clean template: '{tpl_name}'...")
    print(f"[FAST-TEST] This is done ONCE to guarantee fast, pure testing.\n")

    cmd = [
        python_exe,
        odoo_bin,
        "-i", "base",
        "--without-demo=all",
        "--stop-after-init",
        "-d", tpl_name,
        "--log-level=warn"
    ]
    config_file = config_file or find_default_conf()
    if config_file and os.path.exists(config_file):
        cmd.extend(["-c", config_file])
    t0 = time.perf_counter()
    res = subprocess.run(cmd, capture_output=True, text=True, env=db_env(config_file))
    duration = round(time.perf_counter() - t0, 1)

    if res.returncode == 0:
        print(f"[FAST-TEST] Successfully created template '{tpl_name}' in {duration}s!")
        return True
    else:
        print(f"[FAST-TEST] Failed to create template database:\n{res.stderr or res.stdout}")
        return False


RESULT_LINE = re.compile(r"(\d+) failed, (\d+) error\(s\) of (\d+) tests")
TEST_FAILURE = re.compile(r": (FAIL|ERROR): \S+")


def judge_run(returncode, output):
    """(success, failures text) of an Odoo test run.

    Odoo says how it went in one line - "0 failed, 0 error(s) of 85
    tests" - and that line, with the exit code, is the verdict. Looking
    for the word ERROR anywhere in the log was not: Odoo's own `mail`
    module prints a docutils ERROR about its description on every
    install, so a run with every test green was reported as failed.
    """
    results = RESULT_LINE.findall(output)
    failed = sum(int(f) + int(e) for f, e, _n in results)
    ran = sum(int(n) for _f, _e, n in results)
    # No result line at all means no test ran - not the same as passing.
    success = returncode == 0 and bool(results) and ran > 0 and failed == 0
    failures = [line for line in output.splitlines()
                if TEST_FAILURE.search(line) or line.startswith("Traceback")]
    if not results:
        failures.append("No test result line in the output: no test ran.")
    return success, "\n".join(failures)


def run_fast_clean_test(module_name, version="19", config_file=None, tags=None):
    """Clone template DB in ~1 second, run test, then drop."""
    safe_name(module_name, "module name")
    python_exe, odoo_bin = find_odoo_paths(version)
    tpl_name = get_template_db_name(version)
    # The project's own .conf unless one was named: it holds the database
    # user and password, which every step below needs.
    config_file = config_file or find_default_conf()
    env = db_env(config_file)

    # 1. Ensure template DB exists
    if not check_database_exists(tpl_name, python_exe, env):
        print(f"[FAST-TEST] Template DB '{tpl_name}' not found. Initializing now...")
        if not create_template_db(version, config_file):
            return {"success": False, "error": "Could not initialize base template DB"}

    # 2. Generate unique ephemeral test DB name
    ephemeral_db = f"test_ephem_{module_name}_{int(time.time())}"
    print(f"[FAST-TEST] Cloning pure snapshot '{tpl_name}' -> '{ephemeral_db}' in seconds...")

    clone_sql = f"""
import psycopg2
conn = {CONNECT}
conn.autocommit = True
cur = conn.cursor()
cur.execute("CREATE DATABASE {ephemeral_db} TEMPLATE {tpl_name}")
conn.close()
"""
    t_clone = time.perf_counter()
    c_res = subprocess.run([python_exe, "-c", clone_sql], capture_output=True, text=True, env=env)
    if c_res.returncode != 0:
        # Never fall back to some other database: a test installs a module and
        # leaves its data behind, and a database named test_db may be somebody's.
        print(f"[FAST-TEST] Clone failed, nothing was tested. ({c_res.stderr})")
        return {"success": False, "error": "Could not clone the template database", "output": c_res.stderr}
    print(f"[FAST-TEST] Snapshot ready in {round(time.perf_counter() - t_clone, 2)}s!")

    # 3. Run test on clean clone
    cmd = [
        python_exe,
        odoo_bin,
        "--test-enable",
        "-i", module_name,
        "--stop-after-init",
        "-d", ephemeral_db,
        "--log-level=test"
    ]
    if tags:
        cmd.extend(["--test-tags", tags])
    if config_file and os.path.exists(config_file):
        cmd.extend(["-c", config_file])

    t0 = time.perf_counter()
    test_res = subprocess.run(cmd, capture_output=True, text=True, env=env)
    duration = round(time.perf_counter() - t0, 2)

    # 4. Cleanup ephemeral database (Drop DB)
    drop_sql = f"""
import psycopg2
try:
    conn = {CONNECT}
    conn.autocommit = True
    cur = conn.cursor()
    # Terminate any remaining connections to allow clean drop
    cur.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname='{ephemeral_db}'")
    cur.execute("DROP DATABASE IF EXISTS {ephemeral_db}")
    conn.close()
except:
    pass
"""
    subprocess.run([python_exe, "-c", drop_sql], capture_output=True, text=True, env=env)

    out = test_res.stdout + "\n" + test_res.stderr
    success, failures = judge_run(test_res.returncode, out)

    return {
        "success": success,
        "duration": duration,
        "output": out,
        "failures": failures,
    }


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Odoo Fast Clean Test Engine")
    parser.add_argument("action", nargs="?", default="init", choices=["init", "test"], help="Action: init base template or test module")
    parser.add_argument("-v", "--version", default="19", help="Odoo version (17, 18, 19, 20)")
    parser.add_argument("-m", "--module", default=None, help="Module technical name")
    args = parser.parse_args()

    if args.action == "init":
        create_template_db(version=args.version)
    elif args.action == "test":
        if not args.module:
            print("[ERROR] Please provide --module (-m) to test.")
            sys.exit(1)
        res = run_fast_clean_test(args.module, version=args.version)
        sys.exit(0 if res["success"] else 1)


