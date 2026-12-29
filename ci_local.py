"""odoo-ai ci: run the project's CI on this machine before pushing.

Two parts, in the order GitHub runs them:

1. STATIC - every `run:` step of the `checks` job in .github/workflows/ci.yml,
   executed as written (bash, from the repository root, the venv's python
   first on PATH). The steps are read from the file each time, so a gate
   added to ci.yml is run here without touching this tool. The base ref the
   steps compare against is what a push would be compared against:
   origin/<current branch>.

2. TESTS - what the `tests` job does: a fresh database, every module the
   project ships installed without demo data, every test of ours run, each
   result line required to read "0 failed, 0 error(s)", then the project's
   own log gate (.github/scripts/check_test_log.py) when it has one.

The test part needs the database to itself: an Odoo server running against
the same PostgreSQL runs its crons on every database, and two writers on the
new one fail the run with "could not serialize access". When one is running
the tool stops and says so; --stop-servers stops them first.

With ODOO_AI_CI_EVENTS=1 every step is also reported as one line
"::ci::<json>" - what the VS Code extension (vscode-extension/) reads to draw
its view. The human-readable lines stay as they are.
"""
import json
import glob
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

from workspace_sync import WIN_ROOT, fs, project_dir, read_conf, resolve_project


def _say(text=""):
    print(text, flush=True)


EVENTS = os.environ.get("ODOO_AI_CI_EVENTS") == "1"


def _event(**data):
    """One machine-readable line for the VS Code extension."""
    if EVENTS:
        print("::ci::" + json.dumps(data, ensure_ascii=False), flush=True)


def _git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True).stdout.strip()


def _odoo_processes():
    """PIDs of running odoo-bin processes (Windows)."""
    ps = ("Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
          "Where-Object { $_.CommandLine -like '*odoo-bin*' } | "
          "ForEach-Object { \"$($_.ProcessId)`t$($_.CommandLine)\" }")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True).stdout
    rows = []
    for line in out.splitlines():
        if "\t" in line:
            pid, cmd = line.split("\t", 1)
            rows.append((int(pid), cmd.strip()))
    return rows


def _git_bash():
    """Git for Windows' bash - never the WSL launcher.

    Outside Git Bash, `bash` on PATH is usually C:\\Windows\\System32\\bash.exe
    or ...\\WindowsApps\\bash.exe: the WSL launcher, which runs the steps in
    Linux (or fails when no distribution is installed). VS Code starts this
    tool from such an environment.
    """
    candidates = []
    git = shutil.which("git")
    if git:
        root = os.path.dirname(os.path.dirname(os.path.realpath(git)))  # ...\\Git\\cmd\\git.exe -> ...\\Git
        candidates += [os.path.join(root, "bin", "bash.exe"), os.path.join(root, "usr", "bin", "bash.exe")]
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"),
                 os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs")):
        if base:
            candidates.append(os.path.join(base, "Git", "bin", "bash.exe"))
    found = shutil.which("bash")
    if found and not any(x in found.lower() for x in ("windowsapps", "system32")):
        candidates.append(found)
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    return None


def _static_steps(ci_yml, version):
    """The `run:` steps of the `checks` job, and where that job checks Odoo out, read with the project's venv.

    PyYAML is in every Odoo venv but not necessarily in the python that runs
    this tool (VS Code starts it with whatever `python` its PATH finds).

    A step may check `odoo/odoo` out (sparse, in a folder of the runner) for a later step to read; the second
    value lists those folders, so that run_static can point the later steps at the Odoo source of this machine.
    """
    py = fs(f"{WIN_ROOT}/odoo{version}/venv/Scripts/python.exe")
    code = ("import json, sys, yaml\n"
            "d = yaml.safe_load(open(sys.argv[1], encoding='utf-8'))\n"
            "job = (d.get('jobs') or {}).get('checks') or {}\n"
            "steps = job.get('steps', [])\n"
            "odoo = [(st.get('with') or {}).get('path') for st in steps\n"
            "        if str(st.get('uses', '')).startswith('actions/checkout')\n"
            "        and (st.get('with') or {}).get('repository') == 'odoo/odoo' and (st.get('with') or {}).get('path')]\n"
            "print(json.dumps({'steps': [[st.get('name') or 'step', st['run']] for st in steps if 'run' in st],\n"
            "                  'odoo': odoo}))")
    res = subprocess.run([py if os.path.isfile(py) else sys.executable, "-c", code, ci_yml],
                         capture_output=True, text=True, encoding="utf-8")
    if res.returncode:
        raise SystemExit("could not read ci.yml:\n" + res.stderr.strip())
    data = json.loads(res.stdout)
    return [tuple(step) for step in data["steps"]], data["odoo"]


def _use_local_odoo(script, folders, version):
    """In a step's script, the folder the CI checks Odoo out into becomes this machine's Odoo source."""
    source = f"{WIN_ROOT}/odoo{version}/odoo".replace("\\", "/")
    if not os.path.isdir(fs(source)):
        return script
    for folder in folders:
        script = re.sub(r"(?<![\w./-])" + re.escape(folder) + r"(?![\w./-])", source, script)
    return script


def run_static(repo, version, base):
    ci_yml = os.path.join(repo, ".github", "workflows", "ci.yml")
    if not os.path.isfile(ci_yml):
        _say("  (no .github/workflows/ci.yml: only the version's own gates run)")
        return run_version_gates(repo, version, has_ci=False)
    bash = _git_bash()
    if not bash:
        _say("  [ERROR] Git Bash not found (Git for Windows provides it; WSL's bash is not used)")
        _event(type="step", phase="static", name="Git Bash is needed to run the ci.yml steps", status="fail",
               details=["Install Git for Windows: https://git-scm.com/download/win"])
        return False
    env = dict(os.environ)
    venv_scripts = fs(f"{WIN_ROOT}/odoo{version}/venv/Scripts")
    env["PATH"] = venv_scripts + os.pathsep + env.get("PATH", "")
    env["PYTHONIOENCODING"] = "utf-8"
    env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    ok = True
    steps, odoo_folders = _static_steps(ci_yml, version)
    for name, script in steps:
        if "steps.base.outputs.ref" not in script and "${{" in script:
            if "github.event_name" in script or "GITHUB_OUTPUT" in script:
                continue  # the step that works out the base ref: done here instead
            _say(f"  [SKIP] {name} (uses GitHub-only values)")
            _event(type="step", phase="static", name=name, status="skip")
            continue
        script = script.replace("${{ steps.base.outputs.ref }}", base)
        script = _use_local_odoo(script, odoo_folders, version)
        _event(type="step", phase="static", name=name, status="running")
        started = time.time()
        res = subprocess.run([bash, "-e", "-o", "pipefail", "-c", script], cwd=repo, env=env,
                             capture_output=True, text=True, encoding="utf-8", errors="replace")
        took = time.time() - started
        if res.returncode == 0:
            _say(f"  [OK]   {name}  ({took:.0f}s)")
            _event(type="step", phase="static", name=name, status="ok", seconds=round(took))
        else:
            ok = False
            _say(f"  [FAIL] {name}")
            tail = [row for row in (res.stdout + res.stderr).strip().splitlines()
                    if row.strip() and not row.startswith("[notice]")][-25:]
            for line in tail:
                _say("         " + line)
            _event(type="step", phase="static", name=name, status="fail", seconds=round(took), details=tail)
    return run_version_gates(repo, version, has_ci=True) and ok


#: The gates every project of this version keeps (tools/gates). A project whose
#: ci.yml runs its own copy (.github/scripts/<same name>) is not asked twice.
#: For a project that has not taken them yet (`odoo-ai gates --install`) they
#: WARN and do not fail: an old project's hundreds of findings would otherwise
#: turn its CI red for good, and a gate nobody can get green is ignored.
VERSION_GATES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "gates")


def run_version_gates(repo, version, has_ci):
    if not os.path.isdir(VERSION_GATES):
        return True
    py = fs(f"{WIN_ROOT}/odoo{version}/venv/Scripts/python.exe")
    env = dict(os.environ, PYTHONIOENCODING="utf-8", GATE_ROOT=repo)
    ok = True
    adopted = os.path.isfile(os.path.join(repo, ".github", "scripts", "gate_common.py"))
    for gate in sorted(os.listdir(VERSION_GATES)):
        if not gate.startswith("check_") or gate == "check_test_log.py" or not gate.endswith(".py"):
            continue
        if has_ci and os.path.isfile(os.path.join(repo, ".github", "scripts", gate)):
            continue
        name = f"version gate: {gate[6:-3].replace('_', ' ')}"
        _event(type="step", phase="static", name=name, status="running")
        started = time.time()
        res = subprocess.run([py, os.path.join(VERSION_GATES, gate)], cwd=repo, env=env,
                             capture_output=True, text=True, encoding="utf-8", errors="replace")
        took = time.time() - started
        if res.returncode == 0:
            _say(f"  [OK]   {name}  ({took:.0f}s)")
            _event(type="step", phase="static", name=name, status="ok", seconds=round(took))
        else:
            tail = [row for row in (res.stdout + res.stderr).strip().splitlines() if row.strip()][-25:]
            if adopted:
                ok = False
                _say(f"  [FAIL] {name}")
            else:
                _say(f"  [WARN] {name} - not failing: this project has not taken the version's gates yet "
                     f"(odoo-ai gates --install)")
                tail = tail[-3:]
            for line in tail:
                _say("         " + line)
            _event(type="step", phase="static", name=name, status="fail" if adopted else "skip",
                   seconds=round(took), details=tail)
    return ok


def _modules_and_tags(repo, version):
    py = fs(f"{WIN_ROOT}/odoo{version}/venv/Scripts/python.exe")
    # a project may own a script that prints its module register (`<company>_modules.py`, with --tags for the test tags)
    found = sorted(glob.glob(os.path.join(repo, ".github", "scripts", "*_modules.py")))
    script = found[0] if found else ""
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    if script:
        mods = subprocess.run([py, script], cwd=repo, capture_output=True, text=True, env=env)
        tags = subprocess.run([py, script, "--tags"], cwd=repo, capture_output=True, text=True, env=env)
        if mods.returncode or tags.returncode:
            raise SystemExit(os.path.basename(script) + " refused the module register:\n" + mods.stdout + mods.stderr)
        return mods.stdout.strip(), tags.stdout.strip()
    names = sorted(d for d in os.listdir(repo)
                   if os.path.isfile(os.path.join(repo, d, "__manifest__.py")))
    return ",".join(names), ",".join("/" + n for n in names)


# ----------------------------------------------------------------------
# --changed: the middle road between "Fast DB test" and the full run
#
# The fast test installs ONE module on a database that has only Odoo's core,
# so it cannot see two modules disagreeing (a menu a group sees but cannot
# open, a field that reads another company's records). The full run sees
# them but takes as long as CI. This one keeps a database with EVERY module
# of the project installed (built once, rebuilt when the module register
# changes), copies it for each run, updates only the modules you changed and
# runs their tests plus the project's cross-module sweeps.
#
# The sweeps are the project's own, one test tag per line in
# .github/local_ci_sweeps.txt, e.g. `/base_module:TestMenuReachability`.
# Odoo runs the tests of the modules it updates, so the module a sweep lives
# in is updated too.
# ----------------------------------------------------------------------
NAME_OK = re.compile(r"^[A-Za-z0-9_]+$")
SWEEPS_FILE = os.path.join(".github", "local_ci_sweeps.txt")


def changed_modules(repo, base):
    """Modules (top folders with a manifest) that differ from `base`, are
    modified, or are new and untracked."""
    names = set()
    for args in (("diff", "--name-only", f"{base}...HEAD"), ("diff", "--name-only", "HEAD"),
                 ("ls-files", "--others", "--exclude-standard")):
        for line in _git(repo, *args).splitlines():
            top = line.strip().split("/", 1)[0]
            if top and os.path.isfile(os.path.join(repo, top, "__manifest__.py")):
                names.add(top)
    return sorted(names)


def sweep_tags(repo):
    """The project's cross-module test tags and the modules they live in."""
    path = os.path.join(repo, SWEEPS_FILE)
    if not os.path.isfile(path):
        return [], []
    tags = [ln.strip() for ln in open(path, encoding="utf-8") if ln.strip() and not ln.lstrip().startswith("#")]
    modules = []
    for tag in tags:
        module = tag.lstrip("-+/").split(":", 1)[0].split(".", 1)[0]
        if NAME_OK.match(module) and module not in modules:
            modules.append(module)
    return tags, modules


def template_name(project):
    return re.sub(r"[^a-z0-9_]", "_", f"{project.lower()}_ci_all")


def _register_stamp(modules):
    import hashlib
    return hashlib.sha256(modules.encode()).hexdigest()


def _template_ok(stamp_path, modules):
    try:
        return json.load(open(stamp_path)).get("register") == _register_stamp(modules)
    except (OSError, ValueError):
        return False


def _ensure_template(repo, version, name, conf_file, rebuild, modules, log_dir, py, odoo_bin, env):
    """The database with every module installed. True when it is ready."""
    import db_fast
    tpl = template_name(name)
    stamp = os.path.join(log_dir, "template.json")
    exists = db_fast.check_database_exists(tpl, py, env)
    if exists and not rebuild and _template_ok(stamp, modules):
        _say(f"  template   {tpl} (ready)")
        return True
    why = "asked for" if rebuild else ("the module register changed" if exists else "first use")
    _say(f"  template   {tpl}: building ({why}); this is the slow part and happens once")
    _event(type="step", phase="tests", key="template", status="running",
           name=f"Build the all-modules database ({why}, once)")
    started = time.time()
    subprocess.run([py, odoo_bin, "db", "-c", conf_file, "drop", tpl], capture_output=True)
    log_path = os.path.join(log_dir, "template-build.log")
    with open(log_path, "w", encoding="utf-8") as log:
        res = subprocess.run([py, odoo_bin, "-c", conf_file, "-d", tpl, f"--db-filter=^{tpl}$",
                              "--without-demo=all", "-i", modules, "--stop-after-init",
                              "--http-port=1994", "--log-level=warn"],
                             stdout=log, stderr=subprocess.STDOUT, cwd=os.path.dirname(odoo_bin))
    ok = res.returncode == 0 and db_fast.check_database_exists(tpl, py, env)
    if ok:
        json.dump({"register": _register_stamp(modules), "built": time.strftime("%Y-%m-%d %H:%M")}, open(stamp, "w"))
    _say(f"  template   {'ready' if ok else 'FAILED, see ' + log_path} ({(time.time() - started) / 60:.1f} min)")
    _event(type="step", phase="tests", key="template", status="ok" if ok else "fail",
           name="The all-modules database is ready" if ok else "The all-modules database could not be built",
           seconds=round(time.time() - started), details=[] if ok else [log_path])
    return ok


def run_changed(repo, version, name, conf_file, base, keep_db=False, rebuild=False):
    import db_fast
    py = fs(f"{WIN_ROOT}/odoo{version}/venv/Scripts/python.exe")
    odoo_bin = fs(f"{WIN_ROOT}/odoo{version}/odoo/odoo-bin")
    changed = changed_modules(repo, base)
    if not changed:
        _say("  nothing changed against " + base + ": no module to test")
        _event(type="step", phase="tests", key="tests", status="ok", name="No module changed")
        return True
    modules, _tags = _modules_and_tags(repo, version)
    tags, sweep_mods = sweep_tags(repo)
    log_dir = os.path.join(tempfile.gettempdir(), "odoo-ai-ci", f"{version}-{name}")
    os.makedirs(log_dir, exist_ok=True)
    env = db_fast.db_env(conf_file)
    if not _ensure_template(repo, version, name, conf_file, rebuild, modules, log_dir, py, odoo_bin, env):
        return False
    update = list(dict.fromkeys(changed + sweep_mods))
    run_tags = ",".join([f"/{m}" for m in changed] + tags)
    tpl = template_name(name)
    db = f"{tpl}_run"
    log_path = os.path.join(log_dir, "odoo-test.log")
    _say(f"  changed    {', '.join(changed)}")
    _say(f"  sweeps     {len(tags)} cross-module test tag(s)" if tags else "  sweeps     none (.github/local_ci_sweeps.txt)")
    _event(type="log", path=log_path)
    _event(type="step", phase="tests", key="tests", status="running",
           name=f"Test {len(changed)} changed module(s) with all the others installed")
    subprocess.run([py, odoo_bin, "db", "-c", conf_file, "drop", db], capture_output=True)
    cloned = subprocess.run([py, odoo_bin, "db", "-c", conf_file, "duplicate", tpl, db],
                            capture_output=True, text=True)
    if cloned.returncode:
        _say("  [FAIL] could not copy the template database: " + (cloned.stderr or cloned.stdout)[-300:])
        _event(type="step", phase="tests", key="tests", status="fail",
               name="Could not copy the template database", details=[(cloned.stderr or cloned.stdout)[-300:]])
        return False
    started = time.time()
    with open(log_path, "w", encoding="utf-8") as log:
        subprocess.run([py, odoo_bin, "-c", conf_file, "-d", db, f"--db-filter=^{db}$",
                        "-u", ",".join(update), "--test-enable", "--test-tags", run_tags,
                        "--stop-after-init", "--http-port=1994", "--log-level=warn",
                        "--log-handler=odoo.tests:INFO"],
                       stdout=log, stderr=subprocess.STDOUT, cwd=os.path.dirname(odoo_bin))
    ok = _judge_run(repo, py, log_path, started)
    if not keep_db:
        subprocess.run([py, odoo_bin, "db", "-c", conf_file, "drop", db], capture_output=True)
    return ok


#: Starts odoo-bin with the clock set to a moment (freezegun, ticking from there):
#: `odoo-ai ci --at "2026-11-07 23:30"` runs the suite as if it were that UTC time.
#: The database's own now() is NOT moved: create_date and SQL now() stay real, so a
#: test comparing create_date with the Python clock fails at a frozen moment and
#: passes at the real one - read such a failure before calling it a bug
#: (2026-11-08: crm_core's response alert, create_date vs now()).
#: freezegun swaps time.localtime, which logging.Formatter keeps as its converter
#: and then calls as a method: every log line failed to format. It is put back
#: as a staticmethod after the clock starts.
FROZEN_START = "\n".join((
    "import logging, runpy, sys, time",
    "from freezegun import freeze_time",
    "freeze_time(sys.argv[1], tick=True).start()",
    "logging.Formatter.converter = staticmethod(time.localtime)",
    "sys.argv = sys.argv[2:]",
    "runpy.run_path(sys.argv[0], run_name='__main__')",
))


def run_tests(repo, version, name, conf_file, keep_db, at=None):
    py = fs(f"{WIN_ROOT}/odoo{version}/venv/Scripts/python.exe")
    odoo_bin = fs(f"{WIN_ROOT}/odoo{version}/odoo/odoo-bin")
    db = re.sub(r"[^a-z0-9_]", "_", f"{name.lower()}_ci_local")
    modules, tags = _modules_and_tags(repo, version)
    log_dir = os.path.join(tempfile.gettempdir(), "odoo-ai-ci", f"{version}-{name}")
    os.makedirs(log_dir, exist_ok=True)
    log_path = os.path.join(log_dir, "odoo-test.log")
    _say(f"  database   {db} (dropped and created fresh)")
    _say(f"  modules    {len(modules.split(','))}")
    _say(f"  log        {log_path}")
    _event(type="log", path=log_path)
    _event(type="step", phase="tests", key="tests", status="running",
           name=f"Install {len(modules.split(','))} modules and run their tests")
    subprocess.run([py, odoo_bin, "db", "-c", conf_file, "drop", db], capture_output=True)
    started = time.time()
    with open(log_path, "w", encoding="utf-8") as log:
        odoo_args = [odoo_bin, "-c", conf_file, "-d", db, f"--db-filter=^{db}$",
                     "--without-demo=all", "-i", modules, "--test-enable", "--test-tags", tags,
                     "--stop-after-init", "--http-port=1994", "--log-level=warn",
                     "--log-handler=odoo.tests:INFO"]
        command = [py, "-c", FROZEN_START, at] + odoo_args if at else [py] + odoo_args
        if at:
            _say(f"  clock      {at} UTC (frozen start, ticking)")
        subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, cwd=os.path.dirname(odoo_bin))
    ok = _judge_run(repo, py, log_path, started)
    if not keep_db:
        subprocess.run([py, odoo_bin, "db", "-c", conf_file, "drop", db], capture_output=True)
    return ok


def _judge_run(repo, py, log_path, started, key="tests", phase="tests"):
    """Read an Odoo test log the way CI does: every result line must say
    "0 failed, 0 error(s)", then the project's own log gate. Says each
    verdict, reports it to the extension, returns True when all is clean."""
    _say(f"  took       {(time.time() - started) / 60:.1f} min")
    text = open(log_path, encoding="utf-8", errors="replace").read()
    results = [row for row in text.splitlines() if "odoo.tests.result" in row]
    ok = True
    if not results:
        _say("  [FAIL] no test result line: the run did not reach the tests - see the log")
        ok = False
    summaries = []
    for line in results:
        clean = "0 failed, 0 error(s)" in line
        ok &= clean
        summary = line.split("odoo.tests.result: ", 1)[-1].strip()
        summaries.append(summary)
        _say(f"  [{'OK' if clean else 'FAIL'}]   {summary}")
    failed_tests = []
    if not ok:
        for line in text.splitlines():
            if re.search(r"(FAIL|ERROR): Test", line) or re.search(r": (FAIL|ERROR): ", line):
                failed_tests.append(line.split(" odoo.", 1)[-1][:180])
                _say("         " + failed_tests[-1])
    _event(type="step", phase=phase, key=key, status="ok" if ok else "fail",
           name=(summaries[-1] if summaries else "The run did not reach the tests"),
           seconds=round(time.time() - started), details=failed_tests[:40])
    gate = os.path.join(repo, ".github", "scripts", "check_test_log.py")
    if not os.path.isfile(gate):
        gate = os.path.join(VERSION_GATES, "check_test_log.py")   # the version's own
    if os.path.isfile(gate):
        res = subprocess.run([py, gate, log_path], cwd=repo, capture_output=True, text=True,
                             env=dict(os.environ, PYTHONIOENCODING="utf-8", GATE_ROOT=repo))
        gate_ok = res.returncode == 0
        ok &= gate_ok
        _say(f"  [{'OK' if gate_ok else 'FAIL'}]   framework warnings in the log")
        found = res.stdout.strip().splitlines()[-20:] if not gate_ok else []
        for line in found:
            _say("         " + line)
        _event(type="step", phase=phase, key="logwarnings", status="ok" if gate_ok else "fail",
               name="No framework warnings from our modules in the log", details=found)
    return ok


def run_ci(path=".", static_only=False, stop_servers=False, keep_db=False, at=None, changed=False, rebuild=False):
    project = resolve_project(os.path.abspath(path))
    if not project:
        raise SystemExit(f"not inside a project (expected ...\\ProjectsOdoo<version>\\<Project>): {path}")
    version, name = project[0], project[1]
    repo = fs(project_dir(version, name))
    branch = _git(repo, "rev-parse", "--abbrev-ref", "HEAD")
    _git(repo, "fetch", "--quiet", "origin")
    base = f"origin/{branch}" if _git(repo, "rev-parse", "--verify", "--quiet", f"origin/{branch}") else "HEAD"
    dirty = len([row for row in _git(repo, "status", "--porcelain").splitlines() if row.strip()])
    _say(f"[CI] Odoo {version} / {name}  branch {branch}, compared with {base}"
         + (f", {dirty} uncommitted file(s) included" if dirty else ""))

    _event(type="start", project=name, version=version, branch=branch, base=base, dirty=dirty,
           mode="static" if static_only else ("changed" if changed else "full"))
    _say("\n== Static checks (the `checks` job of ci.yml)")
    _event(type="phase", phase="static", name="Static checks (ci.yml)")
    static_ok = run_static(repo, version, base)
    if static_only:
        _say("\n[CI] " + ("PASSED" if static_ok else "FAILED") + " (static checks only)")
        _event(type="result", passed=static_ok, mode="static")
        return 0 if static_ok else 1

    _say("\n== Install and test (the `tests` job)")
    _event(type="phase", phase="tests", name="Install and test")
    running = _odoo_processes()
    if running:
        if not stop_servers:
            _say("  [STOP] an Odoo server is running; its crons would write to the test database:")
            for pid, cmd in running:
                _say(f"         pid {pid}: {cmd[:110]}")
            _say("         Stop it, or run again with --stop-servers.")
            _event(type="blocked", reason="server-running", pids=[pid for pid, _ in running])
            _event(type="result", passed=False, mode="full", blocked=True)
            return 1
        for pid, _cmd in running:
            subprocess.run(["powershell", "-NoProfile", "-Command", f"Stop-Process -Id {pid} -Force"],
                           capture_output=True)
        _say(f"  stopped    {len(running)} Odoo process(es)")
    conf = read_conf(repo, name)
    if not conf:
        raise SystemExit(f"no .conf in {repo}")
    conf_file = os.path.join(repo, conf["file"])
    if changed:
        tests_ok = run_changed(repo, version, name, conf_file, base, keep_db, rebuild)
    else:
        tests_ok = run_tests(repo, version, name, conf_file, keep_db, at)

    passed = static_ok and tests_ok
    _say("\n[CI] " + ("PASSED - safe to push" if passed else "FAILED - fix the above before pushing"))
    _event(type="result", passed=passed, mode="changed" if changed else "full")
    return 0 if passed else 1


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--path", "-p", default=".")
    parser.add_argument("--static-only", action="store_true")
    parser.add_argument("--stop-servers", action="store_true")
    parser.add_argument("--keep-db", action="store_true")
    parser.add_argument("--changed", action="store_true")
    parser.add_argument("--rebuild-template", action="store_true")
    a = parser.parse_args()
    sys.exit(run_ci(a.path, a.static_only, a.stop_servers, a.keep_db, None, a.changed, a.rebuild_template))
