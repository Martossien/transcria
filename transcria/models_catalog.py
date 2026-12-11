"""Catalogue des modèles requis par l'install (LLM d'arbitrage, STT, diarisation).

Piloté par la config : on ne liste que ce dont CETTE installation a besoin (backend STT/diar
configuré + palier LLM recommandé pour le VRAM). Sert la page « Modèles » : statut présent/absent,
taille sur disque, caractère *gated* (token HF + licence), estimation de taille, place disque.

Pur et sans réseau (le téléchargement vit ailleurs) — à l'exception d'une sonde
loopback du démon Ollama (``/api/tags``, timeout court) quand le backend d'arbitrage
est Ollama : la présence d'un modèle Ollama n'existe nulle part sur disque pour nous.
Réutilise les primitives de ``installer/models_lib`` (cache HF) et ``installer/tiers``
(palier GGUF).
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from transcria.config.local_dirs import resolve_models_dir, resolve_runtimes_dir
from transcria.gpu.arbitrage_endpoint import (
    cloud_view,
    default_base_url,
    is_cloud_backend,
    is_ollama_backend,
    is_remote_arbitrage,
    ollama_model_name,
    ollama_name_matches,
    resolve_arbitrage_endpoint,
)
from transcria.installer.audiocpp_phase import AUDIOCPP_REPO, prebuilt_asset_name
from transcria.installer.models_lib import PYANNOTE_MODEL_ID, find_hf_cache_model
from transcria.installer.tiers import get_tier_metadata, gguf_split_parts, recommend_tier
from transcria.stt.nemotron_diarizer import DEFAULT_MODEL_FILE as NEMOTRON_DIAR_MODEL_FILE
from transcria.stt.nemotron_diarizer import DEFAULT_MODEL_SUBDIR as NEMOTRON_DIAR_MODEL_SUBDIR
from transcria.stt.nemotron_diarizer import find_audiocpp_cli
from transcria.stt.registry import backends as _stt_backends


# Sources HF des backends STT NATIFS — lues du registre (vague C1) : la description
# d'un moteur n'existe que dans son module (DESCRIPTOR.catalog). Un backend sans
# entrée catalogue (cohere_tf5 → modèle de cohere) n'a pas de ligne, comme avant.
def _stt_sources() -> dict[str, dict]:
    return {
        name: {"repo": entry.repo, "gated": entry.gated, "license": entry.license,
               "license_url": entry.license_url, "est_gb": entry.est_gb}
        for name, descriptor in _stt_backends().items()
        if (entry := descriptor.catalog) is not None
    }

# Modèles des MOTEURS STT SERVIS (runtimes C++ — cf. docs/EXTERNAL_STT_RUNTIMES.md), keyés
# par nom de moteur du manifeste `resource_node.engines`. kind "gguf" = fichier unique via
# la machinerie existante ; kind "runtime" = poids gérés par le runtime lui-même
# (audio.cpp model_manager) — présence sondée sous runtimes/, téléchargement délégué.
_SERVED_STT_SOURCES: dict[str, dict] = {
    # kind runtime : target_subdir = chemin RELATIF sous runtimes/ (présence),
    # file = id du paquet dans le model_manager_v2 du runtime (téléchargement délégué).
    "qwen3asr": {
        # release-0.5.1 (2026-08-06) : le paquet HF f16 est remplacé par le GGUF Q8
        # (spec v1). Une install antérieure garde son répertoire HF servable (le
        # lanceur le prend en repli) — cette ligne propose le format ACTUEL.
        "repo": "Qwen/Qwen3-ASR-1.7B-hf", "kind": "runtime",
        "target_subdir": "audiocpp/src/models/Qwen3-ASR-1.7B-GGUF",
        "file": "qwen3_asr_1_7b_q8_0",
        "gated": False, "license": "Apache-2.0",
        "license_url": "https://huggingface.co/Qwen/Qwen3-ASR-1.7B-hf", "est_gb": 1.9,
    },
    "nemotron": {
        "repo": "mudler/parakeet-cpp-gguf", "kind": "gguf",
        "file": "nemotron-3.5-asr-streaming-0.6b-f16.gguf", "target_subdir": "parakeet-cpp",
        "gated": False, "license": "MIT (runtime) / NVIDIA Open Model License (poids)",
        "license_url": "https://huggingface.co/mudler/parakeet-cpp-gguf", "est_gb": 1.4,
    },
    # Voxtral Mini 4B Realtime (Mistral) servi par audio.cpp en GGUF Q8_0 — MÊME
    # runtime/binaire que qwen3asr (famille voxtral_realtime), poids délégués au
    # model_manager_v2 (paquet voxtral_realtime_q8_0 depuis release-0.5.1 ;
    # le répertoire cible est INCHANGÉ — les poids déjà tirés restent vus).
    "voxtralrt": {
        "repo": "audio-cpp/audio.cpp-gguf", "kind": "runtime",
        "target_subdir": "audiocpp/src/models/Voxtral-Mini-4B-Realtime-2602-GGUF",
        "file": "voxtral_realtime_q8_0",
        "gated": False, "license": "Apache-2.0",
        "license_url": "https://huggingface.co/mistralai/Voxtral-Mini-4B-Realtime-2602", "est_gb": 5.1,
    },
    # Cohere Transcribe 2.0 (2B) servi par audio.cpp en GGUF Q8_0 — même runtime, famille
    # cohere_asr2 (audio.cpp ≥ v0.9.8). Non gated, contrairement au Cohere natif.
    "cohere2": {
        "repo": "audio-cpp/audio.cpp-gguf", "kind": "runtime",
        "target_subdir": "audiocpp/src/models/Cohere-Transcribe-2-GGUF",
        "file": "cohere_transcribe_2_q8_0",
        # Chemin du GGUF dans le dépôt HF : téléchargement direct quand le gestionnaire de modèles
        # du runtime est absent (image Docker).
        "hf_path": "Cohere-Transcribe-2-GGUF/cohere-transcribe-2.0-q8_0.gguf",
        "gated": False, "license": "Apache-2.0",
        "license_url": "https://huggingface.co/CohereLabs/cohere-transcribe-2.0", "est_gb": 2.4,
    },
}




def served_stt_weights_present(name: str) -> bool:
    """Les poids du moteur servi ``name`` sont-ils sur disque (sans réseau) — même quand le moteur
    n'est pas encore déclaré dans la config (page Modèles : activation en un clic)."""
    src = _SERVED_STT_SOURCES.get(name)
    if not src:
        return False
    spec = _spec_from_source("stt_served", f"STT servi — {name}", src)
    return bool(model_status(spec, hf_home=resolve_hf_home(), models_dir=resolve_models_dir())["present"])


def _declared_engine_names(cfg: dict) -> list[str]:
    engines = ((cfg.get("resource_node", {}) or {}).get("engines") or [])
    return [str(e.get("name")) for e in engines if isinstance(e, dict) and e.get("name")]


def _served_backend_names(cfg: dict) -> list[str]:
    backends = (((cfg.get("inference", {}) or {}).get("stt", {}) or {}).get("backends", {}) or {})
    return [name for name, spec in backends.items()
            if isinstance(spec, dict) and str(spec.get("url") or "").strip()]
_DIAR_SOURCES: dict[str, dict] = {
    "pyannote": {"repo": PYANNOTE_MODEL_ID, "gated": True,
                 "license": "pyannote (token HF + acceptation des conditions)",
                 "license_url": "https://huggingface.co/" + PYANNOTE_MODEL_ID, "est_gb": 0.1},
    "sortformer": {"repo": "nvidia/diar_streaming_sortformer_4spk-v2.1", "gated": False,
                   "license": "NVIDIA Open Model License",
                   "license_url": "https://huggingface.co/nvidia/diar_streaming_sortformer_4spk-v2.1",
                   "est_gb": 0.6},
    # Nemotron 3 (8 locuteurs) : GGUF du runtime audio.cpp, posé sous MODELS_DIR — le
    # diariseur (transcria/stt/nemotron_diarizer.py) le lit au même endroit.
    "nemotron_diar": {"repo": "audio-cpp/Nemotron-3-Diarization-GGUF", "gated": False,
                      "kind": "gguf", "file": NEMOTRON_DIAR_MODEL_FILE,
                      "target_subdir": NEMOTRON_DIAR_MODEL_SUBDIR,
                      "license": "OpenMDW 1.1 (poids NVIDIA)",
                      "license_url": "https://huggingface.co/nvidia/Nemotron-3-Diarization",
                      "est_gb": 0.2},
}
# « auto » (défaut 0.4.7) = Nemotron 3 de 1 à 8 voix : ce sont SES poids que l'installation
# requiert (pyannote n'y est qu'un repli, gated, jamais exigé).
_DIAR_SOURCES["auto"] = _DIAR_SOURCES["nemotron_diar"]
_NEMOTRON_BACKENDS = ("auto", "nemotron_diar")

# Le binaire qui sert Nemotron 3 : précompilé CPU de l'amont (sha256 vérifié par
# installer.audiocpp_phase), ou le build CUDA de la phase `audiocpp` s'il existe.
_AUDIOCPP_RUNTIME_SOURCE = {
    "repo": "0xShug0/audio.cpp", "file": prebuilt_asset_name(), "kind": "prebuilt",
    "target_subdir": "audiocpp/prebuilt", "gated": False, "license": "Apache-2.0",
    "license_url": AUDIOCPP_REPO, "est_gb": 0.06,
}


def _spec_from_source(role: str, label: str, src: dict) -> ModelSpec:
    return ModelSpec(
        role=role, label=label, repo_id=src["repo"], file=src.get("file"),
        kind=src.get("kind", "hf_cache"), target_subdir=src.get("target_subdir", ""),
        gated=src["gated"], license=src["license"], license_url=src["license_url"],
        est_gb=src["est_gb"])


def nemotron_diar_specs(*, candidate: bool = False) -> list[ModelSpec]:
    """Les DEUX lignes de la diarisation Nemotron 3 : binaire audio.cpp + GGUF.

    ``candidate=True`` : l'installation n'a pas (encore) choisi ce backend — rôles distincts
    pour ne pas se confondre avec la ligne « diarisation » configurée (fichiers de statut
    de téléchargement séparés), et l'UI les montre comme une recommandation, pas un manque.
    """
    suffix = "_candidate" if candidate else ""
    return [
        _spec_from_source(f"diarization_runtime{suffix}", "Runtime audio.cpp (audiocpp_cli, précompilé CPU)",
                          _AUDIOCPP_RUNTIME_SOURCE),
        _spec_from_source(f"diarization{suffix}",
                          "Diarisation — auto → Nemotron 3 (1 à 8 voix)" if not candidate
                          else "Diarisation — Nemotron 3 (1 à 8 voix, sans token)",
                          _DIAR_SOURCES["nemotron_diar"]),
    ]


def diarization_auto_recommendation(cfg: dict) -> dict | None:
    """Faut-il proposer la diarisation « auto » à CETTE installation (mise à niveau) ?

    Une configuration antérieure à 0.4.7 porte ``pyannote`` ou ``sortformer`` en clair :
    rien ne change chez elle tant que l'admin ne décide pas. On le lui propose (page
    Modèles, bilan d'accueil, doctor) jusqu'à ce qu'il active « auto » ou décline
    (``models.diarization_suggest_auto: false``). Retourne les faits, ou None.
    """
    models = cfg.get("models") or {}
    configured = str(models.get("diarization_backend") or "pyannote").strip().lower()
    if configured not in ("pyannote", "sortformer"):
        return None
    if not bool(models.get("diarization_suggest_auto", True)):
        return None
    return {"configured": configured, "runtime_present": find_audiocpp_cli() is not None,
            "model_present": (resolve_models_dir() / NEMOTRON_DIAR_MODEL_SUBDIR / NEMOTRON_DIAR_MODEL_FILE).is_file()}


@dataclass(frozen=True)
class ModelSpec:
    role: str            # arbitrage_llm | stt | diarization
    label: str
    repo_id: str
    file: str | None     # fichier unique (GGUF) ou None = snapshot complet
    kind: str            # gguf (→ models_dir) | hf_cache (→ HF_HOME) | runtime (→ runtimes/) | ollama (→ démon)
                         # | cloud (fournisseur externe : information seule, rien à télécharger)
                         # | prebuilt (binaire audio.cpp précompilé → runtimes/audiocpp/prebuilt/)
    target_subdir: str   # gguf : sous-dossier de models_dir
    gated: bool
    license: str
    license_url: str
    est_gb: float
    tier: str = ""   # LLM d'arbitrage uniquement : palier VRAM (ex. "64") → profil de bascule


def resolve_hf_home() -> Path:
    return Path(os.environ.get("HF_HOME") or (Path.home() / ".cache" / "huggingface"))


def build_catalog(cfg: dict, *, total_vram_mb: int | None = None) -> list[ModelSpec]:
    """Modèles nécessaires à CETTE install (STT + diarisation configurés + palier LLM VRAM)."""
    models = cfg.get("models", {}) or {}
    specs: list[ModelSpec] = []

    # LLM d'arbitrage — backend Ollama : montrer le modèle CONFIGURÉ (celui que le
    # workflow utilisera), jamais le GGUF du palier — llm_profiles.yaml déclare
    # `download: ollama_pull` mais la page proposait un GGUF qu'Ollama n'utilisera
    # jamais (constat analyse installation 2026-08-06).
    if is_ollama_backend(cfg):
        model = ollama_model_name(cfg)
        if model:
            specs.append(ModelSpec(
                role="arbitrage_llm", label=f"LLM d'arbitrage (Ollama : {model})",
                repo_id=model, file=None, kind="ollama", target_subdir="",
                gated=False, license="selon le modèle (registre Ollama)",
                license_url=f"https://ollama.com/library/{model.split(':')[0]}",
                est_gb=0.0,
            ))
    # LLM d'arbitrage chez un fournisseur EXTERNE : ligne d'INFORMATION (rien à télécharger ni
    # à activer, jamais un manque) — le GGUF du palier n'est pas proposé.
    elif is_cloud_backend(cfg):
        view = cloud_view(cfg)
        specs.append(ModelSpec(
            role="arbitrage_llm", label=f"LLM d'arbitrage (cloud : {view.provider or '?'} / {view.model or '?'})",
            repo_id=f"{view.provider}/{view.model}", file=None, kind="cloud", target_subdir="",
            gated=False, license="selon le fournisseur", license_url="", est_gb=0.0,
        ))
    # Serveur de l'organisation DÉCLARÉ (backend http) : même traitement que le cloud côté
    # catalogue — information seule, aucun GGUF à télécharger ni à activer ici.
    elif is_remote_arbitrage(cfg):
        specs.append(ModelSpec(
            role="arbitrage_llm", label=f"LLM d'arbitrage (serveur de l'organisation : {default_base_url(cfg)})",
            repo_id="organisation/arbitrage", file=None, kind="cloud", target_subdir="",
            gated=False, license="selon le serveur de l'organisation", license_url="", est_gb=0.0,
        ))
    # LLM d'arbitrage : palier GGUF recommandé pour le VRAM (best-effort).
    elif total_vram_mb:
        try:
            tier = recommend_tier(total_vram_mb)
            meta = get_tier_metadata(tier)
            specs.append(ModelSpec(
                role="arbitrage_llm", label=f"LLM d'arbitrage ({Path(meta.file).name})",
                repo_id=meta.repo, file=meta.file, kind="gguf", target_subdir=meta.directory,
                gated=False, license="Apache-2.0 / MIT (quantifications unsloth)",
                license_url="https://huggingface.co/" + meta.repo,
                # est_gb du catalogue s'il est déclaré (ex. palier 8 : un 2,6B en Q8 —
                # l'heuristique par nom « q8 ⇒ 38 Go » est calibrée pour le 35B) ;
                # sinon l'heuristique historique.
                est_gb=meta.est_gb or _gguf_est_gb(meta.file),
                tier=tier,
            ))
        except Exception:  # noqa: BLE001 — pas de palier résoluble ⇒ on n'ajoute pas la ligne LLM
            pass

    stt = _stt_sources().get(str(models.get("stt_backend") or "cohere"))
    if stt:
        specs.append(ModelSpec(
            role="stt", label=f"STT — {models.get('stt_backend')}", repo_id=stt["repo"],
            file=None, kind="hf_cache", target_subdir="", gated=stt["gated"],
            license=stt["license"], license_url=stt["license_url"], est_gb=stt["est_gb"]))

    diar_backend = str(models.get("diarization_backend") or "pyannote").strip().lower()
    if diar_backend in _NEMOTRON_BACKENDS:
        specs.extend(nemotron_diar_specs())
    else:
        diar = _DIAR_SOURCES.get(diar_backend)
        if diar:
            specs.append(_spec_from_source("diarization", f"Diarisation — {diar_backend}", diar))
        if diarization_auto_recommendation(cfg):
            specs.extend(nemotron_diar_specs(candidate=True))

    # Moteurs STT SERVIS : une ligne par moteur déclaré (manifeste) ou backend routé,
    # dont le modèle est connu du catalogue — dédupliqué, sans doubler le backend principal.
    seen = {s.repo_id for s in specs}
    for engine_name in dict.fromkeys(_declared_engine_names(cfg) + _served_backend_names(cfg)):
        served = _SERVED_STT_SOURCES.get(engine_name)
        if not served or served["repo"] in seen:
            continue
        seen.add(served["repo"])
        specs.append(ModelSpec(
            role="stt_served", label=f"STT servi — {engine_name}", repo_id=served["repo"],
            file=served.get("file"), kind=served["kind"],
            target_subdir=served.get("target_subdir", ""), gated=served["gated"],
            license=served["license"], license_url=served["license_url"], est_gb=served["est_gb"]))
    return specs


def _gguf_est_gb(filename: str) -> float:
    """Estimation grossière de taille GGUF depuis la quantification du nom (pour le check espace)."""
    name = filename.lower()
    for token, gb in (("q8", 38.0), ("q6", 29.0), ("q5", 25.0), ("iq4", 20.0), ("q4", 20.0)):
        if token in name:
            return gb
    return 20.0


def served_llm_gguf(cfg: dict) -> Path | None:
    """Chemin GGUF RÉELLEMENT servi = ``--model`` du script de lancement d'arbitrage.

    C'est la source la plus fiable pour la LLM : le programme charge exactement ce chemin.
    Gère la valeur littérale (script déployé) et le templating ``${MODELS_DIR:-…}`` (wrapper généré)."""
    script = (cfg.get("services", {}) or {}).get("arbitrage_script") or "./scripts/launch_arbitrage.sh"
    path = Path(script) if Path(script).is_absolute() else Path.cwd() / script
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None
    match = re.search(r'--model\s+"?([^"\s\\]+\.gguf)', text)
    if not match:
        return None
    raw = re.sub(r"\$\{MODELS_DIR(?::-[^}]*)?\}", str(resolve_models_dir()), match.group(1))
    return Path(raw)


def _served_other_model(served: Path | None, spec: ModelSpec) -> str | None:
    """Nom du GGUF réellement servi s'il existe sur disque et diffère de celui du palier."""
    if served is None or (spec.file and served.name == Path(spec.file).name):
        return None
    try:
        return served.name if served.is_file() else None
    except OSError:
        return None


def _candidate_hf_hubs(hf_home: Path) -> list[Path]:
    """Répertoires ``hub/`` de cache HF à sonder (là où transformers/HF chargent les modèles)."""
    hubs, seen = [], set()
    for base in (hf_home, Path.home() / ".cache" / "huggingface", Path("/root/.cache/huggingface")):
        hub = Path(base) / "hub"
        if str(hub) not in seen:
            seen.add(str(hub))
            hubs.append(hub)
    transformers_cache = os.environ.get("TRANSFORMERS_CACHE")
    if transformers_cache and str(Path(transformers_cache)) not in seen:
        hubs.append(Path(transformers_cache))  # peut déjà pointer un hub
    return hubs


def _candidate_model_roots(models_dir: Path, extra: tuple[Path, ...]) -> list[Path]:
    """Racines où un GGUF peut vivre (MODELS_DIR, /root/models, ~/models, ./models, + hints)."""
    roots, seen = [], set()
    for root in (models_dir, Path("/root/models"), Path.home() / "models", Path("./models"), *extra):
        resolved = str(Path(root))
        if resolved not in seen:
            seen.add(resolved)
            roots.append(Path(root))
    return roots


def _present(path: Path) -> dict:
    return {"present": True, "path": str(path), "size_bytes": path.stat().st_size}


def _present_with_parts(first: Path, part_names: list[str]) -> dict | None:
    """Présence de la 1ʳᵉ partie ET de ses sœurs (même dossier) ; None si une manque."""
    try:
        parts = [first.parent / name for name in part_names]
        if not all(p.is_file() for p in parts):
            return None
        return {"present": True, "path": str(first), "size_bytes": sum(p.stat().st_size for p in parts)}
    except OSError:
        return None


def model_status(
    spec: ModelSpec,
    *,
    hf_home: Path,
    models_dir: Path,
    served_path: Path | None = None,
    extra_roots: tuple[Path, ...] = (),
    ollama_tags: list[dict] | None = None,
) -> dict:
    """Présence + taille sur disque, en cherchant à PLUSIEURS endroits (aucun réseau).

    GGUF : le ``--model`` réellement servi d'abord, puis le fichier cherché sous plusieurs racines
    (le sous-dossier peut différer de l'attendu). HF cache : plusieurs répertoires ``hub/``.
    Résilient aux dossiers non lisibles (ex. ``/root/models`` pour un process non-root).

    Ollama : la présence vient de ``ollama_tags`` (réponse ``/api/tags`` fournie par
    l'appelant, ``None`` = démon injoignable → ``daemon_up: False`` pour que l'UI
    distingue « pas tiré » de « Ollama arrêté »)."""
    if spec.kind == "ollama":
        if ollama_tags is None:
            return {"present": False, "path": None, "size_bytes": 0, "daemon_up": False}
        for m in ollama_tags:
            if ollama_name_matches(str(m.get("name") or ""), spec.repo_id):
                return {"present": True, "path": None,
                        "size_bytes": int(m.get("size") or 0), "daemon_up": True}
        return {"present": False, "path": None, "size_bytes": 0, "daemon_up": True}
    if spec.kind == "cloud":
        # Servie par le fournisseur externe : rien sur disque, jamais « absente ».
        return {"present": True, "path": None, "size_bytes": 0}
    if spec.kind == "prebuilt":
        # Binaire audiocpp_cli : build CUDA (bin/) OU précompilé (prebuilt/) — l'un ou l'autre
        # suffit, le diariseur préfère le premier (cf. nemotron_diarizer.find_audiocpp_cli).
        cli = find_audiocpp_cli()
        if cli is not None:
            try:
                return {"present": True, "path": str(cli), "size_bytes": cli.stat().st_size}
            except OSError:
                pass
        return {"present": False, "path": None, "size_bytes": 0}
    if spec.kind == "runtime":
        # Poids gérés par un runtime servi (audio.cpp…) : présence = dossier non vide
        # sous runtimes/<target_subdir> (aucun réseau, comme le reste du statut).
        # Second emplacement : MODELS_DIR/<dossier> — là où ils sont tirés quand le runtime n'a pas
        # son gestionnaire de modèles (image Docker : binaires seuls, MODELS_DIR = volume persistant).
        for target in (resolve_runtimes_dir() / spec.target_subdir, models_dir / Path(spec.target_subdir).name):
            try:
                if target.is_dir() and any(target.iterdir()):
                    return {"present": True, "path": str(target), "size_bytes": _dir_size(target)}
            except OSError:
                pass
        return {"present": False, "path": None, "size_bytes": 0}
    if spec.kind == "gguf" and spec.file:
        # GGUF découpé : présent seulement si TOUTES ses parties sont à côté de la première
        # (llama-server les charge depuis le même dossier) ; taille = leur somme.
        sibling_names = [Path(p).name for p in gguf_split_parts(spec.file)]
        if served_path is not None and served_path.name == Path(spec.file).name:
            found_served = _present_with_parts(served_path, sibling_names)
            if found_served is not None:
                return found_served
        for root in _candidate_model_roots(models_dir, extra_roots):
            try:
                direct = _present_with_parts(root / spec.target_subdir / spec.file, sibling_names)
                if direct is not None:
                    return direct
                for found in root.glob(f"**/{spec.file}"):  # le fichier où qu'il soit sous la racine
                    hit = _present_with_parts(found, sibling_names)
                    if hit is not None:
                        return hit
            except OSError:
                continue  # racine non lisible / absente → on passe à la suivante
    else:  # hf_cache
        for hub in _candidate_hf_hubs(hf_home):
            cached = find_hf_cache_model(hub, spec.repo_id)
            if cached is not None:
                return {"present": True, "path": str(cached), "size_bytes": _dir_size(cached)}
    return {"present": False, "path": None, "size_bytes": 0}


def _dir_size(path: Path) -> int:
    total = 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            with contextlib.suppress(OSError):
                total += (Path(root) / name).stat().st_size
    return total


def disk_free_bytes(path: Path) -> int:
    """Espace libre du système de fichiers contenant ``path`` (remonte au 1er parent existant)."""
    probe = path
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    return shutil.disk_usage(probe).free


def fetch_ollama_tags(cfg: dict, *, timeout: float = 2.0) -> list[dict] | None:
    """Modèles tirés du démon Ollama (``/api/tags``), ``None`` si injoignable.

    Seule sonde réseau du module (loopback, timeout court) — la présence d'un modèle
    Ollama ne se lit nulle part ailleurs. Endpoint résolu par la source unique."""
    host, port = resolve_arbitrage_endpoint(cfg)
    try:
        with urllib.request.urlopen(f"http://{host}:{port}/api/tags", timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return list(data.get("models") or [])
    except Exception:  # noqa: BLE001 — démon arrêté/injoignable : statut honnête, pas d'erreur
        return None


def catalog_with_status(cfg: dict, *, total_vram_mb: int | None = None) -> dict:
    """Vue complète pour l'UI : modèles + statut + place disque des deux cibles."""
    hf_home, models_dir = resolve_hf_home(), resolve_models_dir()
    served = served_llm_gguf(cfg)                              # GGUF réellement servi (script de lancement)
    extra_roots = (served.parent,) if served else ()          # + son dossier comme racine de recherche
    specs = build_catalog(cfg, total_vram_mb=total_vram_mb)
    tags = fetch_ollama_tags(cfg) if any(s.kind == "ollama" for s in specs) else None
    items = []
    for spec in specs:
        status = model_status(spec, hf_home=hf_home, models_dir=models_dir,
                              served_path=served, extra_roots=extra_roots, ollama_tags=tags)
        if spec.role == "arbitrage_llm" and spec.kind == "gguf" and not status["present"]:
            other = _served_other_model(served, spec)
            if other:
                # La LLM du palier manque, mais l'installation en SERT une autre (palier dont
                # le modèle recommandé a changé depuis l'installation, choix manuel…) : ce
                # n'est pas un manque, c'est une recommandation — l'UI et le bilan de premier
                # démarrage ne doivent pas crier « absent » sur une LLM qui fonctionne.
                status["served_instead"] = other
        if spec.kind == "cloud":
            # Information seule : jamais compté comme un manque, aucun bouton.
            status["optional"] = True
        if spec.role.endswith("_candidate"):
            # Recommandation (diarisation « auto » proposée à une install antérieure) :
            # jamais un manque pour le bilan d'accueil, un badge « recommandé » dans l'UI.
            status["optional"] = True
        items.append({"spec": spec, **status})
    return {
        "items": items,
        "hf_home": str(hf_home),
        "models_dir": str(models_dir),
        "hf_free_gb": round(disk_free_bytes(hf_home) / 1e9, 1),
        "models_free_gb": round(disk_free_bytes(models_dir) / 1e9, 1),
        # None = pas de ligne ollama (ou démon injoignable) ; réutilisé par la liste de
        # bascule pour ne pas sonder /api/tags une seconde fois.
        "ollama_tags": tags,
    }


def ollama_model_choices(
    cfg: dict,
    tags: list[dict] | None,
    *,
    gpu_count: int,
    per_card_vram_mb: int,
    total_vram_mb: int,
) -> list[dict]:
    """Modèles Ollama proposables : paliers du catalogue ATTEIGNABLES + modèles déjà tirés.

    Alimente le bloc « changer de modèle » de la page Modèles (backend Ollama) —
    symétrique du « Activer (servir) » des GGUF. L'atteignabilité et la recommandation
    viennent de la MÊME source (``llm_profiles.reachable_tiers``/``select_profile``) :
    la liste ne peut pas proposer un palier que la recommandation jugerait intenable.

    Chaque entrée : ``{model, context, pulled, size_bytes, recommended, active}``.
    Les modèles tirés hors catalogue sont proposés aussi (l'opérateur les a voulus).
    """
    # Différé §8.3(c) : tire PyYAML — inutile pour les backends non-Ollama.
    from transcria.config.llm_profiles import load_llm_profiles, reachable_tiers, select_profile

    profiles = load_llm_profiles(cfg)
    hw = {"gpu_count": gpu_count, "per_card_vram_mb": per_card_vram_mb, "total_vram_mb": total_vram_mb}
    rec = select_profile(profiles, "ollama", **hw)
    recommended = str(rec.model) if rec else ""
    active = ollama_model_name(cfg)
    pulled = {str(m.get("name") or ""): int(m.get("size") or 0) for m in (tags or [])}

    def _pulled_size(model: str) -> tuple[bool, int]:
        for name, size in pulled.items():
            if ollama_name_matches(name, model):
                return True, size
        return False, 0

    choices: list[dict] = []
    seen: set[str] = set()
    for tier in reachable_tiers(profiles, "ollama", **hw):
        model = str(tier.get("model") or "")
        if not model or model in seen:
            continue  # 12/16 Go partagent le même modèle : une seule ligne
        seen.add(model)
        is_pulled, size = _pulled_size(model)
        choices.append({
            "model": model, "context": int(tier.get("context", 0)),
            "pulled": is_pulled, "size_bytes": size,
            "recommended": model == recommended, "active": model == active,
        })
    for name, size in pulled.items():
        if not name or any(ollama_name_matches(name, c["model"]) for c in choices):
            continue
        choices.append({"model": name, "context": 0, "pulled": True, "size_bytes": size,
                        "recommended": False, "active": name == active or ollama_name_matches(name, active)})
    return choices
