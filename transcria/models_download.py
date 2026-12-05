"""Téléchargement des modèles avec suivi par fichier de statut (lot 2/3).

Le worker web NE bloque JAMAIS : le téléchargement (potentiellement des dizaines de Go) tourne
en **sous-process détaché** (la CLI ``maintenance model-download``). La **progression** se lit par
polling d'un fichier de statut JSON + la **taille réellement sur disque** de la cible rapportée au
total du repo (HF) — pas de hook tqdm fragile. Gated → token HF passé par l'ENV (jamais en argv).

Tout est injectable (``hf_download``/``popen``) pour tester sans réseau ni sous-process réel.
"""
from __future__ import annotations

import contextlib
import json
import os
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from transcria.installer.audiocpp_phase import install_prebuilt_audiocpp
from transcria.installer.console import Console
from transcria.models_catalog import (
    ModelSpec,
    disk_free_bytes,
    gguf_split_parts,
    resolve_hf_home,
    resolve_models_dir,
    resolve_runtimes_dir,
)

STATUS_DIRNAME = ".downloads"


def status_path(models_dir: Path, role: str) -> Path:
    return models_dir / STATUS_DIRNAME / f"{role}.json"


def target_dir_for(spec: ModelSpec, *, hf_home: Path, models_dir: Path) -> Path:
    """Dossier qui GROSSIT pendant le téléchargement (base du calcul de progression)."""
    if spec.kind == "gguf":
        return models_dir / spec.target_subdir
    if spec.kind in ("runtime", "prebuilt"):
        return resolve_runtimes_dir() / spec.target_subdir
    return hf_home / "hub" / ("models--" + spec.repo_id.replace("/", "--"))


def _dir_size(path: Path) -> int:
    total = 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            with contextlib.suppress(OSError):
                total += (Path(root) / name).stat().st_size
    return total


def _write_status(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def check_space(spec: ModelSpec, *, hf_home: Path, models_dir: Path, margin: float = 1.15) -> tuple[bool, str]:
    """Assez de place pour ~``est_gb`` × marge ? Retourne (ok, message)."""
    if spec.kind == "ollama":
        # Le démon Ollama stocke ses poids dans SON magasin (~/.ollama, éventuellement sur
        # une autre machine) et refuse lui-même un disque plein : rien à vérifier ici.
        return True, "stockage géré par le démon Ollama"
    target = target_dir_for(spec, hf_home=hf_home, models_dir=models_dir)
    needed = spec.est_gb * margin * 1e9
    free = disk_free_bytes(target)
    if free >= needed:
        return True, f"{round(free / 1e9, 1)} Go libres pour ~{spec.est_gb} Go requis"
    return False, (f"espace insuffisant : {round(free / 1e9, 1)} Go libres, "
                   f"~{round(spec.est_gb * margin, 1)} Go requis")


def _repo_total_bytes(spec: ModelSpec, token: str | None) -> int:
    from huggingface_hub import HfApi

    info = HfApi().repo_info(spec.repo_id, files_metadata=True, token=token or None)
    wanted = set(gguf_split_parts(spec.file)) if spec.file else None
    return sum((s.size or 0) for s in (info.siblings or [])
               if wanted is None or s.rfilename in wanted)


def _configure_hf_transfer() -> bool:
    """Active le téléchargement multi-flux Rust (hf_transfer) si le paquet est présent.

    À appeler AVANT tout import de huggingface_hub : la constante
    ``HF_HUB_ENABLE_HF_TRANSFER`` y est figée à l'import. Kill-switch :
    ``TRANSCRIA_NO_HF_TRANSFER=1`` (proxies capricieux, débogage).
    """
    if os.environ.get("TRANSCRIA_NO_HF_TRANSFER"):
        return False
    try:
        import hf_transfer  # noqa: F401
    except ImportError:
        return False
    os.environ["HF_HUB_ENABLE_HF_TRANSFER"] = "1"
    return True


def _disable_hf_transfer_runtime() -> None:
    """Coupe hf_transfer APRÈS import de huggingface_hub (repli sur la voie classique)."""
    os.environ["HF_HUB_ENABLE_HF_TRANSFER"] = "0"
    try:
        from huggingface_hub import constants

        constants.HF_HUB_ENABLE_HF_TRANSFER = False
    except Exception:  # noqa: BLE001 — repli best-effort, le retry échouera de lui-même sinon
        pass


def _fetch_with_hf_transfer_fallback(fetch: Callable[[], None], hf_fast: bool) -> None:
    """Un essai en voie rapide, puis repli UNE fois en voie classique.

    hf_transfer est moins tolérant que la voie Python (proxies, reprises
    partielles) : son échec ne doit jamais coûter un téléchargement qui aurait
    réussi sans lui.
    """
    if not hf_fast:
        fetch()
        return
    try:
        fetch()
    except Exception:  # noqa: BLE001 — tout échec de la voie rapide déclenche le repli
        _disable_hf_transfer_runtime()
        fetch()


def run_download(
    spec: ModelSpec,
    *,
    hf_home: Path,
    models_dir: Path,
    token: str | None,
    status_file: Path,
    hf_download: Callable[[ModelSpec, Path, Path, str | None], None] | None = None,
    total_fn: Callable[[ModelSpec, str | None], int] | None = None,
) -> dict:
    """Effectue le téléchargement BLOQUANT (dans le sous-process) en publiant le statut."""
    started = datetime.now(UTC).isoformat()
    hf_fast = _configure_hf_transfer()

    def _base(**extra) -> dict:
        # kind/subdir/file rendent le statut AUTO-SUFFISANT : l'endpoint de progression calcule
        # la cible sans reconstruire le catalogue (donc sans détection GPU) à chaque poll.
        return {"role": spec.role, "repo": spec.repo_id, "kind": spec.kind,
                "subdir": spec.target_subdir, "file": spec.file, "started_at": started, **extra}

    if spec.kind in ("ollama", "prebuilt"):
        total = 0  # le repo n'est pas sur HF : progression indéterminée, pas d'appel réseau inutile
    else:
        try:
            total = (total_fn or _repo_total_bytes)(spec, token)
        except Exception:  # noqa: BLE001 — total indisponible ⇒ progression indéterminée, pas d'échec
            total = 0
    _write_status(status_file, _base(status="downloading", total_bytes=total))

    try:
        if hf_download is not None:
            hf_download(spec, hf_home, models_dir, token)
        elif spec.kind == "ollama":
            # Pull DÉLÉGUÉ au client ollama (progression gérée par le démon ; un démon
            # distant se cible par OLLAMA_HOST dans l'environnement du service). Le
            # workflow ne pull JAMAIS au runtime (cf. OllamaLLMBackend.ensure_available)
            # — cette page est justement l'endroit prévu pour le faire.
            subprocess.run(["ollama", "pull", spec.repo_id], check=True)
        elif spec.kind == "prebuilt":
            # Binaire audio.cpp précompilé (diarisation Nemotron 3) : même chemin que
            # `installer.cli audiocpp --prebuilt` — sha256 vérifié avant extraction.
            install_prebuilt_audiocpp(runtimes_dir=resolve_runtimes_dir(), console=Console())
        elif spec.kind == "runtime":
            # Poids gérés par le runtime servi (audio.cpp) : téléchargement DÉLÉGUÉ à
            # SON model_manager_v2 (spec v1 depuis release-0.5.1 — l'historique est
            # renommé _deprecated ; venv dédié, provisionné par `installer.cli audiocpp`).
            # spec.file porte l'id du paquet chez eux (cf. _SERVED_STT_SOURCES).

            home = resolve_runtimes_dir() / "audiocpp"
            manager = home / "src" / "tools" / "model_manager_v2.py"
            py = home / "venv" / "bin" / "python"
            if not (py.exists() and manager.exists()):
                raise RuntimeError(
                    "runtime audio.cpp non provisionné — lancer d'abord : "
                    "venv/bin/python -m transcria.installer.cli audiocpp"
                )
            if not spec.file:
                raise ValueError("modèle runtime sans id de paquet")
            subprocess.run([str(py), str(manager), "install", spec.file],
                           check=True, cwd=str(home / "src"))
        elif spec.kind == "gguf":
            if not spec.file:
                raise ValueError("modèle GGUF sans nom de fichier")
            # GGUF découpé (paliers Qwen4 : poids + table n-gram) : toutes les parties.
            gguf_parts = gguf_split_parts(spec.file)

            def _fetch() -> None:
                from huggingface_hub import hf_hub_download

                for part in gguf_parts:
                    hf_hub_download(repo_id=spec.repo_id, filename=part,
                                    local_dir=str(models_dir / spec.target_subdir), token=token or None)

            _fetch_with_hf_transfer_fallback(_fetch, hf_fast)
        else:
            def _fetch() -> None:
                from huggingface_hub import snapshot_download

                snapshot_download(repo_id=spec.repo_id, token=token or None)  # → cache HF_HOME

            _fetch_with_hf_transfer_fallback(_fetch, hf_fast)
    except Exception as exc:  # noqa: BLE001 — on RAPPORTE l'échec dans le statut (repris par l'UI)
        _write_status(status_file, _base(status="error", total_bytes=total, message=str(exc)[:400]))
        return {"ok": False, "error": str(exc)}

    _write_status(status_file, _base(status="done", total_bytes=total,
                                     finished_at=datetime.now(UTC).isoformat()))
    return {"ok": True}


def _target_from_status(data: dict, hf_home: Path, models_dir: Path) -> Path:
    if data.get("kind") == "gguf":
        return models_dir / (data.get("subdir") or "")
    if data.get("kind") in ("runtime", "prebuilt"):
        return resolve_runtimes_dir() / (data.get("subdir") or "")
    return hf_home / "hub" / ("models--" + str(data.get("repo", "")).replace("/", "--"))


def progress_by_role(role: str, *, hf_home: Path, models_dir: Path) -> dict:
    """Progression SANS catalogue ni détection GPU : lit le statut auto-suffisant + du(cible).
    Pensé pour l'endpoint polled toutes les ~2 s."""
    path = status_path(models_dir, role)
    if not path.exists():
        return {"status": "absent"}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"status": "absent"}
    total = int(data.get("total_bytes") or 0)
    downloaded = _dir_size(_target_from_status(data, hf_home, models_dir))
    data["downloaded_bytes"] = downloaded
    data["pct"] = min(round(100 * downloaded / total), 100) if total else None
    return data


def read_progress(spec: ModelSpec, *, hf_home: Path, models_dir: Path) -> dict:
    """Statut courant + progression calculée par taille sur disque / total du repo."""
    path = status_path(models_dir, spec.role)
    if not path.exists():
        return {"status": "absent"}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"status": "absent"}
    total = int(data.get("total_bytes") or 0)
    downloaded = _dir_size(target_dir_for(spec, hf_home=hf_home, models_dir=models_dir))
    data["downloaded_bytes"] = downloaded
    data["pct"] = min(round(100 * downloaded / total), 100) if total else None
    return data


def start_download(
    spec: ModelSpec,
    *,
    token: str | None = None,
    popen: Callable[..., object] = subprocess.Popen,
) -> Path:
    """Lance la CLI ``model-download`` en sous-process DÉTACHÉ. Retourne le fichier de statut.

    Le token passe par l'ENV ``HF_TOKEN`` (jamais en argv → pas de fuite dans ``ps``).

    Raises:
        ValueError: modèle servi par un fournisseur cloud (``kind == "cloud"``) — rien à
            télécharger ; défense en profondeur derrière le refus de la route."""
    if spec.kind == "cloud":
        raise ValueError(f"modèle cloud {spec.repo_id!r} : rien à télécharger")
    models_dir = resolve_models_dir()
    status_file = status_path(models_dir, spec.role)
    _write_status(status_file, {"role": spec.role, "repo": spec.repo_id, "kind": spec.kind,
                                "subdir": spec.target_subdir, "file": spec.file, "status": "starting"})

    cmd = [sys.executable, "-m", "transcria.maintenance.cli", "model-download",
           "--role", spec.role, "--repo", spec.repo_id, "--kind", spec.kind]
    if spec.file:
        cmd += ["--file", spec.file]
    if spec.target_subdir:
        cmd += ["--subdir", spec.target_subdir]

    env = dict(os.environ)
    if token:
        env["HF_TOKEN"] = token
    log = status_file.with_suffix(".log")
    with open(log, "wb") as log_file:
        popen(cmd, stdout=log_file, stderr=log_file, start_new_session=True, env=env, cwd=os.getcwd())
    return status_file


def download_from_args(*, role: str, repo: str, kind: str, file: str | None, subdir: str) -> int:
    """Point d'entrée du sous-process (CLI) : reconstruit un ModelSpec minimal et télécharge."""
    spec = ModelSpec(role=role, label=role, repo_id=repo, file=file, kind=kind,
                     target_subdir=subdir, gated=False, license="", license_url="", est_gb=0.0)
    hf_home, models_dir = resolve_hf_home(), resolve_models_dir()
    result = run_download(spec, hf_home=hf_home, models_dir=models_dir,
                          token=os.environ.get("HF_TOKEN") or None,
                          status_file=status_path(models_dir, role))
    return 0 if result.get("ok") else 1
