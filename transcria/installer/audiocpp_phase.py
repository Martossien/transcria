"""Phase installeur : runtime STT servi audio.cpp (backend `qwen3asr`).

Provisionne, dans ``<runtimes_dir>/audiocpp/`` :
  - ``src/``  : checkout git ÉPINGLÉ (commit précis — jamais un main flottant :
    audio.cpp est jeune et bouge vite, on a vu un bug de session corrigé en un
    jour ; l'épinglage rend l'install reproductible) ;
  - ``bin/audiocpp_server`` et ``bin/audiocpp_cli`` : compilés CUDA (cmake) ;
  - ``venv/`` : venv dédié aux outils (tools/model_manager.py — torch CPU),
    isolé du venv projet ;
  - ``etc/``  : configs serveur générées par le lanceur (voir
    ``scripts/launch_stt_qwen3asr.sh`` + ``audiocpp_server_config``) ;
  - ``COMMIT`` : marqueur d'idempotence (SHA effectivement construit).

Opt-in : ni ``install.sh`` ni les images ne l'exécutent par défaut —
``python -m transcria.installer.cli audiocpp`` (opérateur). Même patron que
``moss_site_phase`` : plan figé, runner injecté, erreurs typées, idempotent.
"""
from __future__ import annotations

import json
import os
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

# Commit épinglé = tag v0.9.9 (2026-12-21 ; précédents : v0.9.8 du 2026-12-08, v0.9.3 du 2026-10-26).
# Monter de version = nouveau SHA, rebuild
# `--force`, puis un test de fumée RÉEL (lancer le moteur, transcrire un fichier) — la
# requalification sur le banc n'est plus exigée à chaque bump : elle n'a jamais rien
# attrapé que le test de fumée n'attrape pas. Apports utiles depuis le dernier bump :
# diarisation Nemotron 3 (`nemotron_3_diar`), ASR Nemotron étiqueté par locuteur,
# noyaux CUDA natifs Turing. Un GGUF Qwen3-ASR antérieur embarque une spec de modèle
# « legacy » : le serveur l'accepte avec un avertissement (constaté au test de fumée).
# v0.9.8 : famille `cohere_asr2` (Cohere Transcribe 2.0, backend servi `cohere2`) ; fumé contre v0.9.3 —
# tours Nemotron 3 IDENTIQUES (CPU et CUDA, 3 fichiers), texte Qwen3-ASR identique. Le serveur passe
# de 1 à 4 threads par défaut (sans effet mesuré sur nos sorties).
# RUPTURES absorbées lors des bumps précédents : tools/model_manager.py → model_manager_v2.py (spec v1),
# paquet qwen3 `qwen3_asr_1_7b_hf` (snapshot HF f16) → `qwen3_asr_1_7b_q8_0`
# (GGUF Q8, ~1,9 Go au lieu de 3,9) — le serveur sert TOUJOURS un répertoire HF
# fourni directement : les installs antérieures restent servables (le lanceur
# préfère le GGUF s'il existe, sinon retombe sur le répertoire HF).
AUDIOCPP_REPO = "https://github.com/0xShug0/audio.cpp"
AUDIOCPP_PINNED_COMMIT = "488cdc6f4b2e16ce01f000c5d93e717e70c0ff76"
# Archive PRÉCOMPILÉE de la même release (tag du commit épinglé) : `audiocpp_cli` CPU
# « portable » (libggml par génération de processeur, RUNPATH $ORIGIN), 82 Mo, aucune
# chaîne de compilation. C'est la voie par défaut de la diarisation Nemotron 3 (0.4.7) :
# vérifié sur la machine de dev = 31 tours IDENTIQUES au build CUDA local, 73 s d'audio
# en 2 s. Monter de version = nouveau tag + nouveau sha256 (toujours vérifié avant
# extraction — binaire tiers). L'archive CUDA de l'amont ne contient que le serveur.
AUDIOCPP_PREBUILT_TAG = "v0.9.9"
AUDIOCPP_PREBUILT_SHA256 = "a5bd44b4b24f59fd2ad04f9ae9910c53ed6212cfda90ccdf045bad4fc2ad388f"
AUDIOCPP_PREBUILT_MARKER = "PREBUILT"
# Modèle recommandé (Apache-2.0) — id du paquet dans LEUR model_manager_v2 (spec v1).
AUDIOCPP_DEFAULT_MODEL_PACKAGE = "qwen3_asr_1_7b_q8_0"
AUDIOCPP_DEFAULT_MODEL_DIR = "Qwen3-ASR-1.7B-GGUF"


class Runner(Protocol):
    def __call__(self, cmd: list[str], *, cwd: str | None = None) -> None: ...


class AudiocppPhaseError(RuntimeError):
    """Échec de provisionnement du runtime audio.cpp."""


@dataclass(frozen=True)
class AudiocppPlan:
    runtimes_dir: Path
    commit: str = AUDIOCPP_PINNED_COMMIT
    with_model: bool = False
    force: bool = False
    jobs: int = 0  # 0 = nproc
    # « native » = l'arch du GPU de CETTE machine (installeur local). PIÈGE vécu :
    # sans ce réglage, cmake retombait sur 75 → kernels ggml compilés pour compute
    # 7.5 ⇒ SIGABRT (ggml_cuda_error) à la première inférence sur une RTX 3090 (8.6).
    cuda_archs: str = "native"


def resolve_runtimes_dir(default: str | Path = "./runtimes") -> Path:
    """Racine des runtimes servis — surchargeable (Docker : /opt/runtimes)."""
    return Path(os.environ.get("TRANSCRIA_RUNTIMES_DIR") or default)


def audiocpp_home(runtimes_dir: Path) -> Path:
    return runtimes_dir / "audiocpp"


# Binaires livrés : le serveur (moteurs STT servis) et le CLI (diarisation Nemotron 3,
# lancée en sous-process par transcria/stt/nemotron_diarizer.py — aucun port).
AUDIOCPP_BINARIES = ("audiocpp_server", "audiocpp_cli")


def prebuilt_asset_name(tag: str = AUDIOCPP_PREBUILT_TAG) -> str:
    """Nom de l'archive Linux CPU portable d'une release audio.cpp (convention amont)."""
    return f"audio-{tag}-bin-ubuntu-x64-cpu-portable.tar.gz"


def prebuilt_asset_url(tag: str = AUDIOCPP_PREBUILT_TAG) -> str:
    return f"{AUDIOCPP_REPO}/releases/download/{tag}/{prebuilt_asset_name(tag)}"


def prebuilt_home(runtimes_dir: Path) -> Path:
    """Dossier du précompilé — SÉPARÉ de ``bin/`` (build CUDA), cf. nemotron_diarizer."""
    return audiocpp_home(runtimes_dir) / "prebuilt"


def select_prebuilt_members(names: list[str]) -> list[str]:
    """Membres de l'archive à extraire — PUR : ``audiocpp_cli`` et ses ``libggml*.so*``.

    Tout le reste (serveur, outils Python, sources) est ignoré ; un membre hors racine
    (sous-dossier, ``..``) n'est jamais retenu : l'extraction reste à plat.
    """
    kept: list[str] = []
    for name in names:
        base = name[2:] if name.startswith("./") else name
        if "/" in base or base in ("", ".", ".."):
            continue
        if base == "audiocpp_cli" or (base.startswith("libggml") and ".so" in base):
            kept.append(name)
    return kept


def prebuilt_is_complete(home: Path, tag: str = AUDIOCPP_PREBUILT_TAG) -> bool:
    cli = home / "audiocpp_cli"
    marker = home / AUDIOCPP_PREBUILT_MARKER
    return (cli.is_file() and os.access(cli, os.X_OK) and marker.is_file()
            and marker.read_text(encoding="utf-8").strip() == tag)


def sha256_of_file(path: Path, *, chunk: int = 1 << 20) -> str:
    import hashlib

    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


def _urlretrieve(url: str, dest: Path) -> None:
    import urllib.request

    with urllib.request.urlopen(url, timeout=60) as resp, open(dest, "wb") as out:  # noqa: S310 — URL de release GitHub
        shutil.copyfileobj(resp, out)


def install_prebuilt_audiocpp(
    *,
    runtimes_dir: Path,
    console,
    fetch: Callable[[str, Path], None] = _urlretrieve,
    tag: str = AUDIOCPP_PREBUILT_TAG,
    expected_sha256: str = AUDIOCPP_PREBUILT_SHA256,
    force: bool = False,
) -> Path:
    """Télécharge, VÉRIFIE (sha256) et pose ``audiocpp_cli`` précompilé sous ``prebuilt/``.

    Idempotent (marqueur ``PREBUILT`` = tag). ``fetch(url, dest)`` est injectable (tests
    sans réseau). Refuse toute archive dont l'empreinte diffère : binaire tiers.
    Retourne le chemin du binaire.
    """
    import tarfile
    import tempfile

    home = prebuilt_home(runtimes_dir.expanduser().resolve())
    if not force and prebuilt_is_complete(home, tag):
        console.ok(f"audio.cpp précompilé déjà en place : {home} ({tag})")
        return home / "audiocpp_cli"
    if not expected_sha256.strip():
        raise AudiocppPhaseError("refus : archive précompilée sans sha256 à vérifier")

    url = prebuilt_asset_url(tag)
    console.info(f"Téléchargement de {prebuilt_asset_name(tag)} (~82 Mo)…")
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / prebuilt_asset_name(tag)
        try:
            fetch(url, archive)
        except Exception as exc:  # noqa: BLE001 — remonté en erreur typée, lisible par l'installeur
            raise AudiocppPhaseError(f"téléchargement de {url} échoué : {exc}") from exc
        actual = sha256_of_file(archive)
        if actual.lower() != expected_sha256.strip().lower():
            raise AudiocppPhaseError(
                f"sha256 INVALIDE pour {archive.name} (attendu {expected_sha256[:12]}…, "
                f"obtenu {actual[:12]}…) — archive rejetée")
        if home.exists():
            shutil.rmtree(home)
        home.mkdir(parents=True)
        with tarfile.open(archive, "r:gz") as tf:
            wanted = set(select_prebuilt_members([m.name for m in tf.getmembers()]))
            for member in tf.getmembers():
                if member.name not in wanted or not (member.isfile() or member.issym()):
                    continue
                base = member.name[2:] if member.name.startswith("./") else member.name
                if member.issym():
                    # Liens entre versions de libggml (so → so.0 → so.0.12.0) : recréés à plat.
                    (home / base).symlink_to(os.path.basename(member.linkname))
                    continue
                extracted = tf.extractfile(member)
                if extracted is None:
                    continue
                with open(home / base, "wb") as out:
                    shutil.copyfileobj(extracted, out)
    cli = home / "audiocpp_cli"
    if not cli.is_file():
        raise AudiocppPhaseError(f"audiocpp_cli absent de l'archive {prebuilt_asset_name(tag)}")
    cli.chmod(cli.stat().st_mode | 0o755)
    (home / AUDIOCPP_PREBUILT_MARKER).write_text(tag + "\n", encoding="utf-8")
    console.ok(f"audio.cpp précompilé prêt : {cli} ({tag}, CPU)")
    return cli


def audiocpp_is_complete(home: Path, commit: str) -> bool:
    marker = home / "COMMIT"
    return (
        all((home / "bin" / name).is_file() and os.access(home / "bin" / name, os.X_OK)
            for name in AUDIOCPP_BINARIES)
        and marker.is_file()
        and marker.read_text(encoding="utf-8").strip() == commit
    )


def audiocpp_server_config(
    *, port: int, device: int = 0, host: str = "0.0.0.0",
    model_id: str = "qwen3-asr-1.7b",
    model_path: str | Path = "",
    family: str = "qwen3_asr",
    request_options: dict[str, str] | None = None,
) -> dict:
    """Config JSON du serveur audio.cpp — helper PUR et testable (le lanceur bash
    l'appelle via `python -m transcria.installer.audiocpp_phase --emit-config`).

    `device` est un index RELATIF : le lanceur exporte CUDA_VISIBLE_DEVICES=STT_GPU,
    donc le seul GPU visible du serveur est toujours 0. `family` sélectionne le
    loader audio.cpp (underscore obligatoire — « qwen3-asr » est rejeté) :
    `qwen3_asr` par défaut, `nemotron_asr` pour servir Nemotron via audio.cpp
    (~2 s / 5 min au benchmark, le plus rapide du banc).

    `request_options` devient `default_request_options` du modèle : options appliquées à CHAQUE
    requête. C'est la seule voie qui marche sur toutes les versions pour une option de modèle en
    upload multipart (avant v0.9.9 le champ `options` du formulaire est ignoré hors streaming) —
    utilisé pour `return_timestamps` de `cohere_asr2` (mots horodatés)."""
    model: dict = {
        "id": str(model_id),
        "family": str(family),
        "path": str(model_path),
        "task": "asr",
        "mode": "offline",
    }
    if request_options:
        model["default_request_options"] = {str(k): str(v) for k, v in request_options.items()}
    return {
        "host": host,
        "port": int(port),
        "backend": "cuda",
        "device": int(device),
        "models": [model],
    }


def apply_audiocpp(plan: AudiocppPlan, *, console, runner: Runner) -> None:
    # ABSOLU obligatoire (issue #7) : le défaut `./runtimes` donnait des chemins
    # relatifs, et l'appel model_manager (cwd=src) résolvait alors le python du
    # venv outils DEPUIS src → FileNotFoundError après un build CUDA complet.
    home = audiocpp_home(plan.runtimes_dir.expanduser().resolve())
    if not plan.force and audiocpp_is_complete(home, plan.commit):
        console.ok(f"audio.cpp déjà provisionné : {home} (commit {plan.commit[:12]} — --force pour reconstruire)")
        return

    src = home / "src"
    bin_dir = home / "bin"
    venv_dir = home / "venv"
    (home / "etc").mkdir(parents=True, exist_ok=True)
    bin_dir.mkdir(parents=True, exist_ok=True)

    # 1) Sources épinglées (clone frais si le checkout ne correspond pas / --force).
    if plan.force and src.exists():
        # --force reconstruit le RUNTIME, jamais les POIDS : src/models porte les
        # modèles téléchargés via le model_manager (Qwen3 ~3,9 Go, Voxtral ~5,1 Go).
        # Piège vécu : un rmtree(src) nu les supprimait silencieusement.
        models_keep = home / "models.keep"
        if (src / "models").exists():
            if models_keep.exists():
                shutil.rmtree(models_keep)
            shutil.move(str(src / "models"), str(models_keep))
        shutil.rmtree(src)
    if not (src / ".git").exists():
        console.info(f"Clone audio.cpp → {src}")
        try:
            runner(["git", "clone", AUDIOCPP_REPO, str(src)])
        except Exception as exc:  # noqa: BLE001 — remonté en erreur typée
            raise AudiocppPhaseError(f"clone audio.cpp échoué : {exc}") from exc
    try:
        runner(["git", "-C", str(src), "fetch", "origin", plan.commit])
        runner(["git", "-C", str(src), "checkout", plan.commit])
    except Exception as exc:  # noqa: BLE001
        raise AudiocppPhaseError(f"checkout du commit épinglé {plan.commit[:12]} échoué : {exc}") from exc

    # Restaurer les poids préservés par --force (voir plus haut).
    models_keep = home / "models.keep"
    if models_keep.exists():
        target = src / "models"
        target.mkdir(parents=True, exist_ok=True)
        for entry in models_keep.iterdir():
            dest = target / entry.name
            if not dest.exists():
                shutil.move(str(entry), str(dest))
        shutil.rmtree(models_keep, ignore_errors=True)
        console.ok("Modèles préservés à travers --force (src/models restauré)")

    # 2) Compilation CUDA (serveur + CLI — les deux seules cibles utiles ici).
    jobs = plan.jobs or (os.cpu_count() or 4)
    console.info(f"Compilation audio.cpp ({', '.join(AUDIOCPP_BINARIES)} ; CUDA, -j{jobs}) — plusieurs minutes…")
    try:
        # DEPLOYMENT_BUILD=ON : embarque les model_specs/*.json DANS le binaire.
        # Depuis edbdf586, le serveur résout le « spec » par famille ; comme on
        # copie le binaire hors de src/ (bin/, cwd arbitraire ; images Docker : src
        # jeté), la découverte externe model_specs/ échoue → SEUL le catalogue
        # compilé rend le binaire auto-suffisant (qwen3/nemotron safetensors + GGUF).
        runner(["cmake", "-S", str(src), "-B", str(src / "build"),
                "-DCMAKE_BUILD_TYPE=Release", "-DGGML_CUDA=ON",
                "-DAUDIOCPP_DEPLOYMENT_BUILD=ON",
                f"-DCMAKE_CUDA_ARCHITECTURES={plan.cuda_archs}"])
        runner(["cmake", "--build", str(src / "build"), "-j", str(jobs),
                *[arg for name in AUDIOCPP_BINARIES for arg in ("--target", name)]])
    except Exception as exc:  # noqa: BLE001
        raise AudiocppPhaseError(f"compilation audio.cpp échouée : {exc}") from exc
    for name in AUDIOCPP_BINARIES:
        built = src / "build" / "bin" / name
        if not built.is_file():
            raise AudiocppPhaseError(f"binaire absent après compilation : {built}")
        shutil.copy2(built, bin_dir / name)

    # 3) Venv outils (model_manager — torch CPU, jamais le venv projet).
    if not (venv_dir / "bin" / "python").exists():
        console.info("Venv outils audio.cpp (model_manager, torch CPU)…")
        try:
            runner(["python3", "-m", "venv", str(venv_dir)])
            runner([str(venv_dir / "bin" / "pip"), "install", "--quiet",
                    "torch", "--index-url", "https://download.pytorch.org/whl/cpu"])
            # Deps de tools/model_manager.py (pas de requirements.txt en amont —
            # liste relevée sur le commit épinglé : hub + conversion safetensors).
            runner([str(venv_dir / "bin" / "pip"), "install", "--quiet",
                    "huggingface_hub", "safetensors", "numpy", "pyyaml", "tqdm"])
        except Exception as exc:  # noqa: BLE001
            raise AudiocppPhaseError(f"venv outils audio.cpp échoué : {exc}") from exc

    # 4) Modèle recommandé (opt-in --with-model) via LEUR gestionnaire v2 (spec v1 —
    # model_manager.py historique renommé _deprecated à release-0.5.1).
    if plan.with_model:
        console.info(f"Téléchargement du modèle {AUDIOCPP_DEFAULT_MODEL_PACKAGE} (~1,9 Go)…")
        try:
            runner([str(venv_dir / "bin" / "python"), str(src / "tools" / "model_manager_v2.py"),
                    "install", AUDIOCPP_DEFAULT_MODEL_PACKAGE], cwd=str(src))
        except Exception as exc:  # noqa: BLE001
            raise AudiocppPhaseError(f"téléchargement du modèle échoué : {exc}") from exc

    (home / "COMMIT").write_text(plan.commit + "\n", encoding="utf-8")
    if not audiocpp_is_complete(home, plan.commit):
        raise AudiocppPhaseError(f"provisionnement incomplet après build : {home}")
    console.ok(f"audio.cpp prêt : {home} (commit {plan.commit[:12]})")


def _emit_config_main() -> int:
    """Point d'entrée du lanceur bash : émet la config JSON serveur sur stdout."""
    import argparse

    parser = argparse.ArgumentParser(description="Émet la config JSON audiocpp_server.")
    parser.add_argument("--emit-config", action="store_true", required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--model-id", default="qwen3-asr-1.7b")
    parser.add_argument("--model-path", required=True)
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--family", default="qwen3_asr",
                        help="loader audio.cpp (qwen3_asr, nemotron_asr, …)")
    parser.add_argument("--request-option", action="append", default=[], metavar="CLE=VALEUR",
                        help="option de modèle appliquée à chaque requête (répétable)")
    args = parser.parse_args()
    options: dict[str, str] = {}
    for item in args.request_option:
        key, sep, value = item.partition("=")
        if not sep or not key.strip():
            parser.error(f"--request-option attend CLE=VALEUR (reçu : {item!r})")
        options[key.strip()] = value.strip()
    print(json.dumps(audiocpp_server_config(
        port=args.port, model_id=args.model_id, model_path=args.model_path, host=args.host,
        family=args.family, request_options=options,
    ), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(_emit_config_main())
