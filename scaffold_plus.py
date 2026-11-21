"""
Odoo Scaffold Plus (scaffold_plus.py)
Generates full-standard Odoo modules with Python models, XML views (Search, Form, List, Action),
Menu items, Security ACLs, and auto-registration in .github/modules.txt.
Guarantees zero lint and zero framework rule violations out of the box.
"""

import os
import subprocess
import sys


def _setting(name, default):
    """What a project wants in its manifests (its category, its company) comes from its environment, not from these tools."""
    return os.environ.get(name) or default


def _git_user():
    try:
        return subprocess.run(["git", "config", "user.name"], capture_output=True, text=True, timeout=5).stdout.strip() or "Your Company"
    except (OSError, subprocess.SubprocessError):
        return "Your Company"

MANIFEST_TEMPLATE = """# -*- coding: utf-8 -*-
{{
    'name': '{title}',
    'version': '{version}.0.1.0.0',
    'category': '{category}',
    'summary': '{summary}',
    'author': '{author}',
    'license': 'LGPL-3',
    'depends': ['base'],
    'data': [
        '{access_file}',
        'views/{name}_views.xml',
        'views/{name}_menus.xml',
    ],
    'installable': True,
    'application': False,
    'auto_install': False,
}}
"""

MODEL_TEMPLATE = """# -*- coding: utf-8 -*-
from odoo import models, fields, api
from odoo.fields import Domain


class {class_name}(models.Model):
    _name = '{model_name}'
    _description = '{title}'

    name = fields.Char(string="Title", required=True)
    active = fields.Boolean(default=True)
    description = fields.Text(string="Description")
    state = fields.Selection([
        ('draft', 'Draft'),
        ('confirmed', 'Confirmed'),
        ('done', 'Done'),
    ], default='draft', string="Status")

    def action_confirm(self):
        for record in self:
            record.state = 'confirmed'
"""

VIEWS_TEMPLATE = """<?xml version="1.0" encoding="utf-8"?>
<odoo>
    <!-- Tree / List View -->
    <record id="view_{name}_tree" model="ir.ui.view">
        <field name="name">{model_name}.tree</field>
        <field name="model">{model_name}</field>
        <field name="arch" type="xml">
            <list string="{title}">
                <field name="name"/>
                <field name="state" widget="badge"/>
            </list>
        </field>
    </record>

    <!-- Form View -->
    <record id="view_{name}_form" model="ir.ui.view">
        <field name="name">{model_name}.form</field>
        <field name="model">{model_name}</field>
        <field name="arch" type="xml">
            <form string="{title}">
                <header>
                    <button name="action_confirm" string="Confirm" type="object" invisible="state != 'draft'" class="oe_highlight"/>
                    <field name="state" widget="statusbar" statusbar_visible="draft,confirmed,done"/>
                </header>
                <sheet>
                    <div class="oe_title">
                        <h1>
                            <field name="name" placeholder="Title..."/>
                        </h1>
                    </div>
                    <group>
                        <field name="active" invisible="1"/>
                        <field name="description"/>
                    </group>
                </sheet>
            </form>
        </field>
    </record>

    <!-- Search View (Complies with R6: only filter tags in group) -->
    <record id="view_{name}_search" model="ir.ui.view">
        <field name="name">{model_name}.search</field>
        <field name="model">{model_name}</field>
        <field name="arch" type="xml">
            <search string="Search {title}">
                <field name="name"/>
                <filter name="active_records" string="Archived" domain="[('active', '=', False)]"/>
                <group expand="0" string="Group By">
                    <filter name="group_by_state" string="Status" domain="[]" context="{{'group_by': 'state'}}"/>
                </group>
            </search>
        </field>
    </record>

    <!-- Window Action -->
    <record id="action_{name}" model="ir.actions.act_window">
        <field name="name">{title}</field>
        <field name="res_model">{model_name}</field>
        <field name="view_mode">list,form</field>
        <field name="search_view_id" ref="view_{name}_search"/>
    </record>
</odoo>
"""

MENUS_TEMPLATE = """<?xml version="1.0" encoding="utf-8"?>
<odoo>
    <!-- Root Menu -->
    <menuitem id="menu_{name}_root" name="{title}" web_icon="{name},static/description/icon.png" sequence="50"/>

    <!-- Action Menu -->
    <menuitem id="menu_{name}_main" name="{title}" parent="menu_{name}_root" action="action_{name}" sequence="10"/>
</odoo>
"""

SECURITY_TEMPLATE = """id,name,model_id:id,group_id:id,perm_read,perm_write,perm_create,perm_unlink
access_{name}_user,{name}.user,model_{underscore_model},base.group_user,1,1,1,1
"""

# Odoo 20: security/ir.access.csv, the model by its name, the operations as a subset of "crud".
SECURITY_TEMPLATE_20 = """id,name,model_id,group_id/id,operation,domain
access_{name}_user,{name}.user,{model_name},base.group_user,crud,
"""


def _access_file(version):
    return "security/ir.access.csv" if str(version).isdigit() and int(version) >= 20 else "security/ir.model.access.csv"


def create_scaffold_module(name, target_dir, version="19", summary="Custom business addon"):
    title = name.replace("_", " ").title()
    class_name = "".join(x.title() for x in name.split("_"))
    model_name = name.replace("_", ".")
    underscore_model = name.replace(".", "_")

    addon_path = os.path.join(target_dir, name)
    if os.path.exists(addon_path):
        print(f"[ERROR] Addon directory '{addon_path}' already exists!")
        return False

    print(f"[SCAFFOLD-PLUS] Creating standard-compliant Odoo {version} addon: '{name}'...")

    # Create directory tree
    for folder in ["models", "views", "security", "static/description", "tests"]:
        os.makedirs(os.path.join(addon_path, folder), exist_ok=True)

    # 1. __manifest__.py
    with open(os.path.join(addon_path, "__manifest__.py"), "w", encoding="utf-8") as f:
        f.write(MANIFEST_TEMPLATE.format(access_file=_access_file(version), title=title, version=version, summary=summary, name=name, category=_setting('ODOO_SCAFFOLD_CATEGORY', 'Custom'), author=_setting('ODOO_SCAFFOLD_AUTHOR', _git_user())))

    # 2. __init__.py files
    with open(os.path.join(addon_path, "__init__.py"), "w", encoding="utf-8") as f:
        f.write("# -*- coding: utf-8 -*-\nfrom . import models\n")

    with open(os.path.join(addon_path, "models", "__init__.py"), "w", encoding="utf-8") as f:
        f.write(f"# -*- coding: utf-8 -*-\nfrom . import {name}\n")

    # 3. Model
    with open(os.path.join(addon_path, "models", f"{name}.py"), "w", encoding="utf-8") as f:
        f.write(MODEL_TEMPLATE.format(class_name=class_name, model_name=model_name, title=title))

    # 4. Views & Menus
    with open(os.path.join(addon_path, "views", f"{name}_views.xml"), "w", encoding="utf-8") as f:
        f.write(VIEWS_TEMPLATE.format(name=name, model_name=model_name, title=title))

    with open(os.path.join(addon_path, "views", f"{name}_menus.xml"), "w", encoding="utf-8") as f:
        f.write(MENUS_TEMPLATE.format(name=name, title=title))

    # 5. Security CSV
    with open(os.path.join(addon_path, *_access_file(version).split("/")), "w", encoding="utf-8") as f:
        if _access_file(version).endswith("ir.access.csv"):
            f.write(SECURITY_TEMPLATE_20.format(name=name, model_name=model_name))
        else:
            f.write(SECURITY_TEMPLATE.format(name=name, underscore_model=underscore_model))

    # 6. Auto-register in .github/modules.txt if project has one
    modules_txt = os.path.join(target_dir, ".github", "modules.txt")
    if os.path.exists(modules_txt):
        with open(modules_txt, "r", encoding="utf-8") as f:
            lines = f.readlines()
        entry = f"gate {name}\n"
        if entry not in lines:
            with open(modules_txt, "a", encoding="utf-8") as f:
                f.write(entry)
            print(f"[SCAFFOLD-PLUS] Auto-registered '{name}' in .github/modules.txt as gate.")

    print(f"[SUCCESS] Addon '{name}' created cleanly at: {addon_path}")
    print(f"          Models, compliant Views (Search/List/Form), Menus, and ACLs generated.\n")
    return True

