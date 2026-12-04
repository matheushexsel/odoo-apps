#!/usr/bin/env python3
"""Cria o esqueleto de um módulo Odoo pronto para a App Store.

Uso:
    python3 tools/new_module.py nome_tecnico "Nome Bonito" --summary "Resumo de uma linha"
"""
import argparse
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
ODOO_VERSION = "19.0"
AUTHOR = "Matheus Hexsel"
WEBSITE = "https://github.com/matheushexsel/odoo-apps"

MANIFEST = '''{{
    "name": "{name}",
    "summary": "{summary}",
    "version": "{version}.1.0.0",
    "category": "Extra Tools",
    "author": "{author}",
    "website": "{website}",
    "support": "suporte@example.com",
    "license": "OPL-1",
    "price": 49.0,
    "currency": "USD",
    "depends": ["base"],
    "data": [
        "security/ir.model.access.csv",
        "views/{tech}_views.xml",
    ],
    "images": ["static/description/banner.png"],
    "installable": True,
    "application": False,
}}
'''

LICENSE = """Odoo Proprietary License v1.0

This software and associated files (the "Software") may only be used (executed,
modified, executed after modifications) if you have purchased a valid license
from the authors, typically via Odoo Apps, or if you have received a written
agreement from the authors of the Software (see the COPYRIGHT file).

You may develop Odoo modules that use the Software as a library (typically by
depending on it, importing it and using its resources), but without copying any
source code or material from the Software. You may distribute those modules
under the license of your choice, provided that this license is compatible with
the terms of the Odoo Proprietary License (For example: LGPL, MIT, or
proprietary licenses similar to this one).

It is forbidden to publish, distribute, sublicense, or sell copies of the
Software or modified copies of the Software.

The above copyright notice and this permission notice must be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""

VIEWS = '''<?xml version="1.0" encoding="utf-8"?>
<odoo>
    <!-- Views de {tech}. Adicione herdas (inherit_id) ou novas actions aqui. -->
</odoo>
'''

ACCESS = "id,name,model_id:id,group_id:id,perm_read,perm_write,perm_create,perm_unlink\n"

TEST = '''from odoo.tests.common import TransactionCase


class Test{cls}(TransactionCase):
    def test_module_installed(self):
        module = self.env["ir.module.module"].search([("name", "=", "{tech}")])
        self.assertEqual(module.state, "installed")
'''

INDEX_HTML = '''<section class="oe_container">
    <div class="oe_row oe_spaced">
        <h2 class="oe_slogan">{name}</h2>
        <h3 class="oe_slogan">{summary}</h3>
    </div>
</section>
<section class="oe_container oe_dark">
    <div class="oe_row oe_spaced">
        <h3>Problem</h3>
        <p>Describe the pain this module solves.</p>
        <h3>Solution</h3>
        <p>Describe what the module does, step by step, with screenshots.</p>
        <h3>Support</h3>
        <p>Email support within 24h on business days.</p>
    </div>
</section>
'''


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tech", help="nome técnico em snake_case com prefixo hx_, ex: hx_br_pix_qrcode")
    parser.add_argument("name", help="nome de exibição")
    parser.add_argument("--summary", default="", help="resumo de uma linha")
    args = parser.parse_args()

    if not re.fullmatch(r"[a-z][a-z0-9_]*", args.tech):
        print("nome técnico inválido: use snake_case minúsculo", file=sys.stderr)
        return 1
    mod = ROOT / args.tech
    if mod.exists():
        print(f"{mod} já existe", file=sys.stderr)
        return 1

    cls = "".join(p.capitalize() for p in args.tech.split("_"))
    files = {
        "__init__.py": "from . import models\n",
        "__manifest__.py": MANIFEST.format(
            name=args.name, summary=args.summary or args.name,
            version=ODOO_VERSION, author=AUTHOR, website=WEBSITE, tech=args.tech),
        "LICENSE": LICENSE,
        "models/__init__.py": "",
        "views/%s_views.xml" % args.tech: VIEWS.format(tech=args.tech),
        "security/ir.model.access.csv": ACCESS,
        "tests/__init__.py": "from . import test_%s\n" % args.tech,
        "tests/test_%s.py" % args.tech: TEST.format(cls=cls, tech=args.tech),
        "static/description/index.html": INDEX_HTML.format(
            name=args.name, summary=args.summary or args.name),
        "static/description/.gitkeep": "",
        "i18n/.gitkeep": "",
    }
    for rel, content in files.items():
        path = mod / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    print(f"módulo criado em {mod}")
    print("faltam: static/description/icon.png e banner.png")
    return 0


if __name__ == "__main__":
    sys.exit(main())
