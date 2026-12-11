"""Phase ``default-stt`` : un moteur servi ne devient le backend qu'après avoir DÉMARRÉ.

Runtime, poids, déclaration, vérification du serveur, puis bascule — et à la moindre étape en
échec la configuration garde son backend natif (aucune écriture)."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from fakes import FakeConsole

from transcria import models_catalog
from transcria.gpu import inventory
from transcria.installer import default_stt_phase as phase
from transcria.installer.default_stt_phase import DefaultSttPhaseError, DefaultSttPlan, apply_default_stt

_GPUS = (SimpleNamespace(id=0, free_gib=23.0, total_gib=24.0), SimpleNamespace(id=1, free_gib=20.0, total_gib=24.0))


def _setup(tmp_path: Path, monkeypatch, *, backend="whisper", weights=True, gpus=_GPUS, extra=None):
    cfg = {"models": {"stt_backend": backend}, "inference": {"mode": "local"}}
    cfg.update(extra or {})
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    monkeypatch.setattr(inventory, "snapshot", lambda: gpus)
    monkeypatch.setattr(phase, "apply_audiocpp", lambda plan, *, console, runner: None)
    state = {"weights": weights}
    monkeypatch.setattr(models_catalog, "served_stt_weights_present", lambda name: state["weights"])
    monkeypatch.setenv("TRANSCRIA_RUNTIMES_DIR", str(tmp_path / "runtimes"))
    monkeypatch.setenv("MODELS_DIR", str(tmp_path / "models"))
    # Jamais de réseau en test : sans gestionnaire de modèles, la phase tirerait le GGUF (2,4 Go).
    monkeypatch.setattr(phase, "_hf_download", lambda repo, filename, local_dir: None)
    plan = DefaultSttPlan(backend="cohere2", runtimes_dir=tmp_path / "runtimes", config_path=path, repo_root=tmp_path)
    return plan, path, state


def _read(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def test_bascule_apres_verification_et_garde_le_natif_en_repli(tmp_path, monkeypatch):
    plan, path, _ = _setup(tmp_path, monkeypatch)
    vus = []
    console = FakeConsole()
    assert apply_default_stt(plan, console=console, runner=lambda *a, **k: None,
                             smoke=lambda script, gpu, port, root: vus.append((script, gpu, port)) or True)
    cfg = _read(path)
    assert cfg["models"]["stt_backend"] == "cohere2" and cfg["inference"]["mode"] == "hybrid"
    route = cfg["inference"]["stt"]["backends"]["cohere2"]
    assert route["url"] == "http://127.0.0.1:8025/v1" and route["fallback_backend"] == "whisper"
    engine = cfg["resource_node"]["engines"][0]
    assert engine["name"] == "cohere2" and engine["port"] == 8025
    assert vus == [("scripts/launch_stt_cohere2.sh", 0, 8025)]


def test_le_backend_natif_deja_pose_devient_le_repli(tmp_path, monkeypatch):
    plan, path, _ = _setup(tmp_path, monkeypatch, backend="cohere")
    apply_default_stt(plan, console=FakeConsole(), runner=lambda *a, **k: None, smoke=lambda *a: True)
    assert _read(path)["inference"]["stt"]["backends"]["cohere2"]["fallback_backend"] == "cohere"


def test_serveur_muet_rien_n_est_ecrit(tmp_path, monkeypatch):
    plan, path, _ = _setup(tmp_path, monkeypatch)
    avant = path.read_text(encoding="utf-8")
    with pytest.raises(DefaultSttPhaseError, match="pas répondu"):
        apply_default_stt(plan, console=FakeConsole(), runner=lambda *a, **k: None, smoke=lambda *a: False)
    assert path.read_text(encoding="utf-8") == avant


def test_poids_telecharges_par_le_gestionnaire_du_runtime(tmp_path, monkeypatch):
    plan, path, state = _setup(tmp_path, monkeypatch, weights=False)
    manager = tmp_path / "runtimes" / "audiocpp" / "src" / "tools" / "model_manager_v2.py"
    manager.parent.mkdir(parents=True)
    manager.write_text("", encoding="utf-8")
    commandes = []

    def runner(cmd, *, cwd=None):
        commandes.append((cmd, cwd))
        state["weights"] = True

    apply_default_stt(plan, console=FakeConsole(), runner=runner, smoke=lambda *a: True)
    (cmd, cwd), = commandes
    assert cmd[-2:] == ["install", "cohere_transcribe_2_q8_0"] and cmd[1].endswith("model_manager_v2.py")
    assert cwd.endswith("audiocpp/src")


def test_telechargement_en_echec_backend_inchange(tmp_path, monkeypatch):
    plan, path, _ = _setup(tmp_path, monkeypatch, weights=False)

    def runner(cmd, *, cwd=None):
        raise RuntimeError("réseau")

    with pytest.raises(DefaultSttPhaseError, match="poids"):
        apply_default_stt(plan, console=FakeConsole(), runner=runner, smoke=lambda *a: True)
    assert _read(path)["models"]["stt_backend"] == "whisper"


def test_sans_gpu_refus_explicite(tmp_path, monkeypatch):
    plan, path, _ = _setup(tmp_path, monkeypatch, gpus=())
    with pytest.raises(DefaultSttPhaseError, match="GPU"):
        apply_default_stt(plan, console=FakeConsole(), runner=lambda *a, **k: None, smoke=lambda *a: True)


def test_carte_hors_de_celles_de_la_llm_quand_il_y_en_a(tmp_path, monkeypatch):
    plan, path, _ = _setup(tmp_path, monkeypatch, extra={"gpu": {"llm_gpu_indices": [0]}})
    apply_default_stt(plan, console=FakeConsole(), runner=lambda *a, **k: None, smoke=lambda *a: True)
    assert _read(path)["resource_node"]["engines"][0]["gpu"] == 1


def test_build_en_echec_remonte_sans_toucher_la_config(tmp_path, monkeypatch):
    plan, path, _ = _setup(tmp_path, monkeypatch)

    def casse(plan, *, console, runner):
        raise phase.AudiocppPhaseError("cmake introuvable")

    monkeypatch.setattr(phase, "apply_audiocpp", casse)
    with pytest.raises(DefaultSttPhaseError, match="cmake"):
        apply_default_stt(plan, console=FakeConsole(), runner=lambda *a, **k: None, smoke=lambda *a: True)
    assert _read(path)["models"]["stt_backend"] == "whisper"


def test_runtime_en_binaires_seuls_poids_tires_dans_models_dir(tmp_path, monkeypatch):
    """Image Docker : pas de gestionnaire de modèles — le GGUF est tiré tel quel dans MODELS_DIR."""
    plan, path, state = _setup(tmp_path, monkeypatch, weights=False)
    monkeypatch.setenv("MODELS_DIR", str(tmp_path / "models"))
    appels = []

    def download(repo, filename, local_dir):
        appels.append((repo, filename, local_dir))
        state["weights"] = True

    def runner(*a, **k):
        raise AssertionError("aucune commande attendue sans gestionnaire de modèles")

    assert apply_default_stt(plan, console=FakeConsole(), runner=runner, smoke=lambda *a: True, download=download)
    assert appels == [("audio-cpp/audio.cpp-gguf", "Cohere-Transcribe-2-GGUF/cohere-transcribe-2.0-q8_0.gguf",
                       str(tmp_path / "models"))]
    assert _read(path)["models"]["stt_backend"] == "cohere2"


def test_poids_reconnus_dans_models_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("TRANSCRIA_RUNTIMES_DIR", str(tmp_path / "runtimes"))
    monkeypatch.setenv("MODELS_DIR", str(tmp_path / "models"))
    assert not models_catalog.served_stt_weights_present("cohere2")
    dossier = tmp_path / "models" / "Cohere-Transcribe-2-GGUF"
    dossier.mkdir(parents=True)
    (dossier / "cohere-transcribe-2.0-q8_0.gguf").write_bytes(b"x")
    assert models_catalog.served_stt_weights_present("cohere2")
