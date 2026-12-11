"""Phase ``default-stt`` : faire d'un moteur STT SERVI le backend par défaut d'une installation neuve.

Depuis 2026-12 le moteur par défaut d'une machine à GPU est ``cohere2`` (Cohere Transcribe 2.0
servi par audio.cpp : non gated, ~3 Gio de VRAM). Un moteur servi demande plus qu'une ligne de
configuration — un binaire compilé pour CETTE machine, des poids, une route, un moteur déclaré.
La phase enchaîne ces étapes et ne BASCULE ``models.stt_backend`` qu'à la fin, après avoir vu le
serveur répondre : tant qu'une étape échoue, la configuration garde le backend natif posé plus
tôt par l'installateur (whisper sans token, Cohere natif avec), qui devient aussi le repli du
moteur servi. Une installation n'est donc jamais laissée sur un moteur qui ne démarre pas.

Sans GPU, rien à faire ici : l'archive précompilée CPU d'audio.cpp ne contient que
``audiocpp_cli`` (diarisation), pas le serveur — ces machines gardent Kroko.
"""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from transcria import models_catalog
from transcria.config.served_stt_provisioning import apply_to_file, pick_gpu, plan_served_backend
from transcria.config.yaml_file import get_yaml_value, load_yaml_file
from transcria.gpu import inventory
from transcria.installer.audiocpp_phase import (
    AUDIOCPP_PINNED_COMMIT,
    AudiocppPhaseError,
    AudiocppPlan,
    apply_audiocpp,
    audiocpp_home,
)
from transcria.installer.yaml_text_edit import set_yaml_file_scalars
from transcria.stt.served_runtimes import SERVED_STT

SMOKE_TIMEOUT_S = 180.0

Runner = Callable[..., None]
Smoke = Callable[[str, int, int, Path], bool]


class DefaultSttPhaseError(RuntimeError):
    """Étape en échec : le moteur servi n'est PAS choisi, le backend natif reste en place."""


@dataclass(frozen=True)
class DefaultSttPlan:
    backend: str
    runtimes_dir: Path
    config_path: Path
    repo_root: Path


def smoke_engine(script: str, gpu: int, port: int, repo_root: Path, *, runtimes_dir: Path | None = None,
                 timeout_s: float = SMOKE_TIMEOUT_S) -> bool:
    """Lance le moteur, attend ``/v1/models``, l'arrête. True s'il a répondu.

    Le serveur charge ses poids avant d'écouter : une réponse prouve le binaire, ses bibliothèques
    CUDA et le modèle. Arrêt par le GROUPE du process lancé ici — jamais par nom ni par port."""
    env = dict(os.environ, STT_GPU=str(gpu), STT_PORT=str(port))
    if runtimes_dir is not None:
        env["TRANSCRIA_RUNTIMES_DIR"] = str(runtimes_dir)
    proc = subprocess.Popen(["bash", str(repo_root / script)], cwd=str(repo_root), env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    ok = False
    deadline = time.monotonic() + timeout_s
    try:
        while time.monotonic() < deadline and proc.poll() is None:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/v1/models", timeout=3) as resp:
                    if 200 <= resp.status < 300:
                        ok = True
                        break
            except Exception:  # noqa: BLE001 — pas encore prêt
                time.sleep(2)
    finally:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
    return ok


def _hf_download(repo: str, filename: str, local_dir: str) -> None:
    # Sous-processus : les backends natifs importés par le catalogue posent HF_HUB_OFFLINE=1 dans CE
    # process (chargement hors ligne des modèles), et huggingface_hub lit ce drapeau à l'import.
    code = ("import sys; from huggingface_hub import hf_hub_download; "
            "hf_hub_download(repo_id=sys.argv[1], filename=sys.argv[2], local_dir=sys.argv[3])")
    subprocess.run([sys.executable, "-c", code, repo, filename, local_dir], check=True,
                   env={**os.environ, "HF_HUB_OFFLINE": "0"})


def apply_default_stt(plan: DefaultSttPlan, *, console, runner: Runner, smoke: Smoke | None = None,
                      download: Callable[[str, str, str], None] | None = None) -> bool:
    """Rend True si ``plan.backend`` est devenu le backend STT ; lève ``DefaultSttPhaseError`` sinon."""
    rt = SERVED_STT.get(plan.backend)
    if rt is None or rt.runtime != "audiocpp":
        raise DefaultSttPhaseError(f"« {plan.backend} » n'est pas un moteur servi par audio.cpp")
    if not plan.config_path.is_file():
        raise DefaultSttPhaseError(f"{plan.config_path} absent")
    states = inventory.snapshot()
    if not states:
        raise DefaultSttPhaseError("aucun GPU visible — le serveur audio.cpp exige CUDA")

    # 1) Runtime (no-op s'il est déjà au commit épinglé).
    runtimes_dir = plan.runtimes_dir.expanduser().resolve()
    try:
        apply_audiocpp(AudiocppPlan(runtimes_dir=runtimes_dir, commit=AUDIOCPP_PINNED_COMMIT),
                       console=console, runner=runner)
    except AudiocppPhaseError as exc:
        raise DefaultSttPhaseError(f"runtime audio.cpp : {exc}") from exc

    # 2) Poids, par le gestionnaire de modèles du runtime (paquet = source unique du catalogue).
    os.environ.setdefault("TRANSCRIA_RUNTIMES_DIR", str(runtimes_dir))
    if not models_catalog.served_stt_weights_present(plan.backend):
        source = models_catalog._SERVED_STT_SOURCES[plan.backend]
        home = audiocpp_home(runtimes_dir)
        console.info(f"Téléchargement des poids {rt.label} (~{source.get('est_gb', '?')} Go)…")
        manager = home / "src" / "tools" / "model_manager_v2.py"
        try:
            if manager.is_file():
                runner([str(home / "venv" / "bin" / "python"), str(manager), "install", str(source["file"])],
                       cwd=str(home / "src"))
            elif source.get("hf_path"):
                # Runtime livré en binaires seuls (image Docker) : GGUF tiré tel quel dans MODELS_DIR.
                (download or _hf_download)(str(source["repo"]), str(source["hf_path"]), str(models_catalog.resolve_models_dir()))
            else:
                raise DefaultSttPhaseError("gestionnaire de modèles du runtime absent")
        except DefaultSttPhaseError:
            raise
        except Exception as exc:  # noqa: BLE001 — remonté en erreur typée
            raise DefaultSttPhaseError(f"téléchargement des poids : {exc}") from exc
        if not models_catalog.served_stt_weights_present(plan.backend):
            raise DefaultSttPhaseError("poids introuvables après téléchargement")

    # 3) Route + moteur déclarés ; le backend natif déjà en place devient le repli.
    cfg = load_yaml_file(plan.config_path)
    previous = str(get_yaml_value(cfg, "models.stt_backend") or "")
    # Carte la plus libre, de préférence HORS de celles de la LLM d'arbitrage (placement déjà écrit
    # par l'installateur) : le moteur reste résident à côté d'elle au lieu de lui disputer sa carte.
    llm_cards = {int(i) for i in (get_yaml_value(cfg, "gpu.llm_gpu_indices") or [])}
    outside = [st for st in states if int(st.id) not in llm_cards]
    prov = plan_served_backend(cfg, plan.backend, gpu_index=pick_gpu(outside or states), gpu_states=states)
    if previous and previous not in SERVED_STT and not prov.route_reused:
        prov.spec["fallback_backend"] = previous

    # 4) Le moteur démarre-t-il VRAIMENT sur cette machine ? (avant toute écriture)
    console.info(f"Vérification du moteur {plan.backend} (lancement sur la carte {prov.gpu}, port {prov.port})…")
    run_smoke = smoke or (lambda script, gpu, port, root: smoke_engine(script, gpu, port, root,
                                                                         runtimes_dir=runtimes_dir))
    if not run_smoke(rt.script, prov.gpu, prov.port, plan.repo_root):
        raise DefaultSttPhaseError("le serveur n'a pas répondu (binaire, bibliothèques CUDA ou VRAM libre)")

    # 5) Écriture : moteur déclaré, puis seulement le choix du backend.
    apply_to_file(plan.config_path, prov)
    set_yaml_file_scalars(plan.config_path, {"models.stt_backend": plan.backend})
    for warning in prov.warnings:
        console.warn(warning)
    console.ok(f"Transcription : {rt.label} par défaut (port {prov.port}, carte {prov.gpu}, lancé à la demande ; "
               f"repli {prov.spec.get('fallback_backend')})")
    return True
