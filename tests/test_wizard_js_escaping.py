"""XSS stocké dans les champs d'un type de réunion personnalisé (signalé le 2026-12-26).

Le libellé d'un champ est rédigé par un utilisateur et affiché à quiconque ouvre le job : il doit
arriver échappé dans la page. Test d'EXÉCUTION du vrai `wizard.js` sous Node, DOM minimal."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

WIZARD_JS = Path(__file__).resolve().parents[1] / "transcria" / "web" / "static" / "js" / "wizard.js"

_HARNESS = """
const fs = require('fs');
const els = {};
function el(id) { return els[id] || (els[id] = {id, style: {}, dataset: {jobId: 'j1'}, innerHTML: '', textContent: '',
  classList: {add(){}, remove(){}, toggle(){}}, addEventListener(){}, querySelector(){ return null; }, querySelectorAll(){ return []; }}); }
global.window = {__JOB_ID__: 'j1', addEventListener(){}, location: {},
  __TYPE_SPECIFIC_FIELDS__: JSON.parse(process.argv[2]), __TYPE_SPECIFIC_DATA__: JSON.parse(process.argv[3])};
global.document = {getElementById: el, addEventListener(){}, querySelector(){ return null; }, querySelectorAll(){ return []; }};
global.t = (s) => s;
global.console = {log(){}, error(){}, warn(){}};
(0, eval)(fs.readFileSync(process.argv[1], 'utf8') + ';globalThis.__T = TranscrIA;');
globalThis.__T.updateTypeSpecificFields('Type A');
process.stdout.write(JSON.stringify({html: el('type-specific-body').innerHTML}));
"""


def _render(fields: list[dict], data: dict) -> str:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node absent : test d'exécution JavaScript")
    out = subprocess.run(
        [node, "-e", _HARNESS, str(WIZARD_JS), json.dumps({"Type A": fields}), json.dumps(data)],
        capture_output=True, text=True, timeout=30, check=True,
    )
    return json.loads(out.stdout)["html"]


def test_le_libelle_d_un_champ_personnalise_est_echappe():
    html = _render([{"key": "note", "label": "<img src=x onerror=alert(1)>", "type": "text"}], {})
    assert "<img" not in html
    assert "&lt;img src=x onerror=alert(1)&gt;" in html


def test_cle_et_type_ne_peuvent_pas_sortir_de_leur_attribut():
    html = _render([{"key": 'k" onfocus="x', "label": "Libellé A", "type": 'text" onfocus="y'}], {})
    assert 'onfocus="' not in html


def test_valeur_saisie_toujours_echappee_et_libelle_ordinaire_intact():
    html = _render(
        [{"key": "note", "label": "Référence & suivi", "type": "textarea"}], {"note": "<b>val</b>"},
    )
    assert "Référence &amp; suivi" in html
    assert "&lt;b&gt;val&lt;/b&gt;" in html
    assert "<b>" not in html
