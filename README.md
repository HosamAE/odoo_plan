# odoo_plan: the structure and tools of one Odoo version

**One window, one Odoo project, in VS Code, on Odoo 17 to 20.** Press a button instead of remembering a command:

- **Servers**: start, stop and follow every server of the project, however it was started, with its log and its errors tied to the line of your code.
- **Databases**: size, version and modules at a glance; upgrade, back up (with the filestore), check against the code, snapshot and roll back.
- **Quality**: the checks your CI runs, before you push: static checks, a fast test on a throwaway database, XML and XPath validation, a module audit.
- **A map of the module you are editing**: what it depends on, down to `base`, and what in your project needs it.

**Try it**: you need Windows (the only system it was tested on), Git, Python 3.12 and PostgreSQL. Follow [Getting to work on a new machine](#getting-to-work-on-a-new-machine), open your project's folder, and click the **Cockpit Odoo** icon. Nothing about your project or your company is stored in this repository; what belongs to one machine stays on it.

Each branch is one Odoo version (`17.0`, `18.0`, `19.0`, `20.0`), checked out as that version's tools in `C:\odoo\odoo<NN>\tools`. It carries the structure and everything around the code - the CI, the knowledge graph, the AI rules, lint, the project template, the plan projects follow - so nothing has to be built again from the start. The branches are generated from `main` (`odoo-ai sync-versions`): a change that every version shares is made once, in `main`; only what really differs between versions lives in `versions/<NN>/`.

What it does **not** carry: Odoo, enterprise, the themes, third-party addons and the venv. You download and create those yourself, as usual; `odoo-ai setup --check` says which are missing and gives the command for each.

## What it looks like

The Cockpit Odoo extension (`vscode-extension/`) puts one window on one project: its server, databases, quality checks, errors and module graph.

![The cockpit: the state of the project, and the buttons of every day](vscode-extension/media/screenshots/home.png)

![Two servers running: follow one, open it, stop it, start another](vscode-extension/media/screenshots/server.png)

![The dependency tree of a module: Odoo modules are hexagons, your own are plain rectangles](vscode-extension/media/screenshots/graph-map.png)

![The errors and warnings of the server, each tied to the line of your code](vscode-extension/media/screenshots/errors.png)

More pages, a light theme and the settings: [vscode-extension/README.md](vscode-extension/README.md).

## What is public, and what stays on your machine

This branch is the same for everyone. What belongs to one machine or one project is written next to it, never in it, and is kept out of git:

| What | Where | In git? |
| --- | --- | --- |
| The project's server settings, workspace, `.mcp.json`, `CLAUDE.md`, `odools.toml` | inside the project folder | no (the project's own repository decides) |
| The knowledge graph of a project and its config | `%LOCALAPPDATA%\odoo-kg\projects\<project>`, `kg\config\local\<project>.toml` | no (`kg/config/local/` is ignored) |
| Machine paths | `local.json` | no |
| Your manifests' category and author for new addons | the environment variables `ODOO_SCAFFOLD_CATEGORY`, `ODOO_SCAFFOLD_AUTHOR` (default: `Custom`, your `git config user.name`) | no |
| What `odoo-ai workspace` should know about YOUR estate: project ids, ports, families of projects with shared rules, the text of a CLAUDE.md | `tools\local\workspace_local.py` (an example: `docs\templates\workspace_local.example.py`); not needed for an ordinary project | no (`/local/` is ignored) |
| Another place to fetch the tools from | the environment variable `ODOO_PLAN_REMOTE` | no |

Nothing here stores a password or a key; `odoo-ai` has a secret scan (`odoo-ai secrets`) for what you are about to commit.

## Getting to work on a new machine

```powershell
# 1. the structure and tools of the version
git clone -b 19.0 https://github.com/HosamAE/odoo_plan C:\odoo\odoo19\tools

# 2. what you download yourself (setup --check lists the exact commands)
git clone --depth 1 -b 19.0 https://github.com/odoo/odoo.git C:\odoo\odoo19\odoo
git clone --depth 1 -b 19.0 https://github.com/odoo/enterprise.git C:\odoo\odoo19\enterprise      # with access
git clone --depth 1 -b 19.0 https://github.com/odoo/design-themes.git C:\odoo\odoo19\design-themes
#    third-party addons into C:\odoo\odoo19\third-party
py -3.12 -m venv C:\odoo\odoo19\venv
C:\odoo\odoo19\venv\Scripts\python.exe -m pip install -r C:\odoo\odoo19\odoo\requirements.txt -r C:\odoo\odoo19\tools\setup\requirements-extra.txt

# 3. the rest: odoo.conf, launcher on PATH, VS Code extension, rules files
python C:\odoo\odoo19\tools\cli.py setup
python C:\odoo\odoo19\tools\cli.py setup --db-role     # the PostgreSQL role (asks for postgres's password)

# 4. each project
odoo-ai new-project MyProject --git https://github.com/<owner>/<repo> --branch main
```

Then open `C:\odoo\ProjectsOdoo19\MyProject\MyProject.code-workspace`.

Another version, in one command: `odoo-ai new-version 20` (clones the `20.0` tools, makes `ProjectsOdoo20`, runs `setup`; add `--check` to change nothing).

## The version folder

```text
C:\odoo\
├── bin\                                odoo-ai launcher (setup puts it on PATH)
└── odoo19\
    ├── odoo\ enterprise\ design-themes\  downloaded by you
    ├── third-party\  venv\               yours too
    ├── odoo.conf                         written by setup (passwords generated, never committed)
    ├── AGENTS.md  ODOO19_*.md            this version's rules (setup copies them from tools\docs\version)
    ├── tools\                            THIS REPOSITORY, branch 19.0

C:\odoo\ProjectsOdoo19\<PROJECT>\         a project: its own git; its workspace, conf, odools.toml,
                                          .mcp.json and CLAUDE.md inside it, never committed
```

## What the branch carries

| Path | What |
| --- | --- |
| `cli.py` | `odoo-ai`: `setup`, `new-project`, `workspace`, `ci`, `gates`, `port`, `doctor`, `kg`, `lint`, `test`, `audit`, `move-projects` |
| `project\` | what every project gets: the workspace and conf templates, and what the generated files are for |
| `docs\PROJECT_PLAN.md` | how a project is built on this structure: its files, rules, gates, tests, the way to a push |
| `docs\version\` `docs\shared\` | the version's AI rules (`AGENTS.md`, framework notes) and the rules all versions share |
| `setup\version.json` `setup\requirements-extra.txt` | the version's Python, sources, addons path, DB user, and the packages beyond Odoo's |
| `gates\` | the version's gates (names, framework rules, dependencies, log): `odoo-ai ci` runs them on every project, `odoo-ai gates --install` puts them in a project's CI |
| `kg\` | the knowledge-graph engine: one graph per project |
| `ci_local.py` | the project's CI on this machine (`odoo-ai ci`; `--changed` tests only the modules you changed, plus the sweeps in `.github/local_ci_sweeps.txt`, on a kept all-modules database; `--at "<UTC moment>"`) |
| `code_precheck.py` | `odoo-ai server precheck`: reads saved files, explains mistakes, names the module that needs `-u` (the extension calls it on every save) |
| `vscode-extension\` | **Cockpit Odoo**, the VS Code extension and the face of these tools: one panel for the servers, databases, quality checks, errors tied to your code, the project's graph with the dependency tree of the module you are editing, the tools, and remote databases over SSH (its own `README.md` says how it is laid out and how to work on it) |
| `.pylintrc` `.flake8` `pylint_plugins\` | lint configuration of this version |
| `launcher\` | the `odoo-ai` launcher and `build_graphs.bat` for `C:\odoo\bin` |
| `docs\LAYOUT.md` | the layout and the everyday commands in more detail |
| `sync_versions.py` `versions\` | builds the `17.0`/`18.0`/`20.0` branches from `main`; `versions\<NN>` holds only what differs |
| `secret_scan.py` | refuses a commit that adds a password or token (`odoo-ai secrets`) |
| `env_root.py` | finds the workspace root (`ODOO_ROOT`, else relative to the tools): no `C:\odoo` in the code |
| `tests\` | the tools' own tests: `odoo-ai test-self` |

## Every day

| Task | Command |
| --- | --- |
| Is this machine whole? | `odoo-ai doctor` (`--fix` repairs what is safe), `odoo-ai setup --check` |
| A new Odoo version | `odoo-ai new-version <NN>` (`--check` changes nothing) |
| A new project | `odoo-ai new-project <name> --git <url>` |
| Test before pushing | the `CI` button in VS Code, or `odoo-ai ci --changed` (minutes) / `odoo-ai ci` (the full run) |
| The version's gates in a project's own CI | `odoo-ai gates --install` |
| Keep a password out of git | `odoo-ai secrets --install-hook` once per repository; `odoo-ai secrets --staged` by hand |
| Is an addon (or a whole project) loadable and reachable? | `odoo-ai audit -p <addon or project>`: new models without access rows, files the manifest lists that do not exist, an access file the manifest does not load |
| A command that starts itself again | stops by itself: every launcher and `cli.py` counts the chain (`ODOO_AI_DEPTH`) and refuses past `ODOO_AI_MAX_DEPTH` (default 8), naming the chain; `ODOO_AI_GUARD_LOG=<file>` also writes the refusal there (see `recursion_guard.py`) |
| Test the tools themselves | `odoo-ai test-self`; and the way the CI runs them, for every version, before a push: `odoo-ai tools-ci` (`--install-hook` makes `git push` refuse a failing run) |
| Claude Code follows the workspace rules (git asks first, secrets refused, edits checked) | `odoo-ai claude --install` in the project (`--check` changes nothing) |
| Fast tests, snapshots, translations, XML | `odoo-ai init-fast-db` once, then `odoo-ai test -m <module> --fast`; `odoo-ai db-snap save|restore`; `odoo-ai i18n scan -m <module>`; `odoo-ai xpath-check` |
| Run, upgrade and judge a project's server | `odoo-ai server dbs --conf <project>.conf` (the databases to pick from); `odoo-ai server upgrade --conf ... -d <db> [-m all\|a,b]` (refuses a database another session uses); `odoo-ai server drift --conf ... -d <db>` (stored fields the code has and the database lacks, and the `-u` that fixes it); `odoo-ai server health --log <file>` (starting / healthy / problems / failed, with what to do); `odoo-ai server command` prints the exact start line. The extension's **Start Odoo Server**, **Start with Options...**, **Upgrade...** and the Health row use these (`server_ctl.py`, `server_scan.py`, `server_dbs.py`); the **Cockpit** page (`odooCi.cockpit`) puts it all in front of you: the server and its health, every database (size, version, last login; upgrade, check, back up, drop), a database's modules against the code, the progress of a start or an upgrade, the errors and warnings, and the live log; `odoo-ai server inventory|modules|backup|drop` are what it asks of the tools; drop needs `--yes`, refuses a database in use, and with `--backup-dir` backs up first and stops if that fails; its **Errors & Warnings** view (every error and warning with its line: next/previous, pick, filter by kind/database/module, the log opened painted red and yellow, your own file when a traceback ends in it) and the upgrade's progress (module i of N, what is left, which modules were upgraded) read `server health --json` |
| Databases on other servers (over SSH) | `odoo-ai server remote-hosts` (the hosts of `~/.ssh/config`, the ones Remote-SSH uses); `remote-check --host H`; `remote-list --host H` (its databases with size, owner, sessions, and the Odoo instances of `/etc/odoo*/*.conf`: only `db_name`, `db_user`, `data_dir`, `http_port` are read); `remote-pull --conf ... --host H -d <db> [--as <local>]` (a remote database into a NEW local one: dump, restore, filestore, then `odoo-bin neutralize`; never over an existing one; a failed pull removes its half-made copy); `remote-push ... --owner <role> --instance <conf> --yes` (a local database up as a NEW one, owned by the instance's role, with its filestore); `remote-backup --host H -d <db> --dir D` (a dump file here); `remote-drop --host H -d <db> --confirm H/<db>` (refuses `postgres`/templates, a database with sessions or one an instance serves; `--backup-dir` backs up first and stops if that fails). Key or agent login only (`--interactive` lets ssh ask); the postgres commands run through `sudo -n -u postgres` (`--no-sudo`/`--sudo-user`); no password is stored or printed (`remote_dbs.py`). The **Cockpit** (bottom panel, `odooCi.cockpitPanel`, or an editor tab, `odooCi.cockpit`) has a **Remote servers** tab: pick a host, see its databases, Pull / Backup file / Drop each one, Push a local one, and a host that wants a password offers to put your key on it |
| Translations: what is left, per module and language | `odoo-ai i18n status --path <project> [-m <module>] [-l sv_SE,ar] --json` (terms = translated strings in Python/XML, field labels and help, selections, model descriptions and view text; a language counts as done only when every term has a non-empty, non-fuzzy translation); `odoo-ai i18n update -m <module> -l <lang>` adds the missing terms to the .po; `odoo-ai i18n translate --path <project> -m <module> -l <lang> --endpoint <url> --model <name>` fills the empty entries with a model of your own through an OpenAI-compatible endpoint (a local Ollama costs nothing; the key is read from HX_TRANSLATE_KEY, a translation that loses a `%s`/`{name}`/tag is skipped, nothing is sent unless this command is run). The extension's **Translations** page (`odooCi.translations`, also in the explorer's context menu on any file of a module) shows every module with a tick where nothing is left, per language a bar or the tick, and the buttons Add missing terms / Translate automatically (on only when `odooCi.i18n.translatorUrl` and `translatorModel` are set; a host that is not on this machine is asked about once; the key is kept in the editor's secret storage) / Open .po (`i18n_status.py`) |
| The project's graph | `odoo-ai kg status` / `odoo-ai kg index`; all of them: `C:\odoo\bin\build_graphs.bat`. In VS Code the **Graph** page of the cockpit does the same (status, update, how Claude Code is connected) and draws the whole dependency tree of the module of the open file (`kg_map.py`); it updates a stale graph quietly when the project opens |

## Changing the tools

Change them in `main`. `odoo-ai sync-versions` shows what each version branch would become; `apply -v NN` builds it as a local branch `sync/NN.0` (on top of `NN.0`, so pushing it is a plain fast-forward). It never pushes: that is yours.

Something only one version needs goes in `versions/<NN>/files/` (a file that replaces main's), `remove` (a file the version must not have) or `replace` (a text substitution that fails loudly when main changes under it) in `versions/<NN>/MANIFEST.json`. A clone has one branch: `odoo-ai sync-versions fetch` gets the others.
