"""pyannote.audio embarque une télémétrie activée par défaut (durée du fichier, nombre de locuteurs
demandé → serveur de l'éditeur). TranscrIA la coupe à l'import du paquet."""
import os
import subprocess
import sys

import pytest


def _run(code: str, env_extra: dict[str, str]) -> str:
    env = {k: v for k, v in os.environ.items() if k != "PYANNOTE_METRICS_ENABLED"}
    env.update(env_extra)
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120, check=True)
    return out.stdout.strip().splitlines()[-1]


def test_importer_transcria_coupe_la_telemetrie():
    assert _run("import os, transcria; print(os.environ['PYANNOTE_METRICS_ENABLED'])", {}) == "false"


def test_le_choix_explicite_de_l_exploitant_est_respecte():
    code = "import os, transcria; print(os.environ['PYANNOTE_METRICS_ENABLED'])"
    assert _run(code, {"PYANNOTE_METRICS_ENABLED": "true"}) == "true"


def test_pyannote_ne_transmet_rien_une_fois_transcria_importe():
    """Vérifie l'effet RÉEL sur la bibliothèque installée : aucun export, même forcé."""
    pytest.importorskip("pyannote.audio")
    code = (
        "import warnings; warnings.filterwarnings('ignore')\n"
        "import transcria\n"
        "from pyannote.audio.telemetry import metrics as m\n"
        "from opentelemetry.sdk.metrics.export import MetricExportResult\n"
        "calls = []\n"
        "m.exporter.export = lambda *a, **k: (calls.append(1), MetricExportResult.SUCCESS)[1]\n"
        "P = type('P', (), {'_otel_origin': 'x'})\n"
        "m.track_pipeline_init(P()); m.reader.force_flush()\n"
        "print(m.is_metrics_enabled(), len(calls))\n"
    )
    assert _run(code, {}) == "False 0"
