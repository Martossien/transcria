"""Paliers LLM llama.cpp — métadonnées partagées install ↔ runtime (vague C6).

Les paliers viennent du CATALOGUE DE DONNÉES (``transcria/data/llm_profiles.yaml``,
engine=llamacpp) : on reconstruit les 3 tables héritées en préservant leurs
conventions de clés (``LLM_TIERS`` = "12".."64" ; ``TIER_VRAM_MB`` /
``TIER_GPU_INDICES`` = "12gb".."64gb"). Consommées par l'installateur
(``installer/arbitrage.py``), le catalogue runtime (``models_catalog``) et
l'entrypoint conteneur (``deploy/entrypoint``).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from transcria.config.llm_profiles import load_llm_profiles


@dataclass(frozen=True)
class LlmTierMetadata:
    tier: str
    repo: str
    file: str
    directory: str
    label: str
    context: int = 0
    est_gb: float = 0.0  # taille déclarée au catalogue ; 0 = heuristique par nom de quant
    ram_gb: float = 0.0  # RAM système tenue par le modèle (table n-gram Qwen4) ; 0 = aucune
    min_llama_build: int = 0      # llama.cpp minimal propre au modèle (0 = seuil général)
    min_llama_semver: str = ""


# GGUF découpé par llama.cpp (gguf-split) : « <nom>-00001-of-00002.gguf ». llama-server
# charge les parties suivantes tout seul à partir de la première — elles doivent toutes
# être présentes. Les paliers Qwen4 en dépendent : la 2ᵉ partie y est la table n-gram.
_GGUF_SPLIT_RE = re.compile(r"^(?P<stem>.*)-(?P<idx>\d{5})-of-(?P<total>\d{5})\.gguf$")


def gguf_split_parts(filename: str) -> list[str]:
    """Toutes les parties d'un GGUF découpé, dans l'ordre ; ``[filename]`` sinon.

    Le préfixe de dossier du dépôt (``UD-Q8_K_XL/…``) est conservé tel quel."""
    match = _GGUF_SPLIT_RE.match(filename)
    if not match:
        return [filename]
    total = match["total"]
    return [f"{match['stem']}-{i:05d}-of-{total}.gguf" for i in range(1, int(total) + 1)]


def _display_stem(file: str) -> str:
    """Nom lisible : sans dossier ni suffixe de partie (« -00001-of-00002 »)."""
    return re.sub(r"-\d{5}-of-\d{5}$", "", Path(file).stem)


def _llamacpp_engine() -> dict:
    return load_llm_profiles()["engines"]["llamacpp"]


def _build_llamacpp_tables() -> tuple[dict[str, int], dict[str, list[int]], dict[str, LlmTierMetadata]]:
    vram: dict[str, int] = {}
    gpu_idx: dict[str, list[int]] = {}
    meta: dict[str, LlmTierMetadata] = {}
    for tier in _llamacpp_engine()["tiers"]:
        tid = str(tier["id"])
        key = f"{tid}gb"
        vram[key] = int(tier["vram_budget_mb"])
        gpu_idx[key] = list(range(int(tier.get("gpus", 1))))
        m = tier["model"]
        ctx = int(tier.get("context", 0))
        min_llama = tier.get("min_llama") or {}
        meta[tid] = LlmTierMetadata(
            tier=tid, repo=m["repo"], file=m["file"], directory=m["dir"],
            label=f"{_display_stem(m['file'])} ({ctx // 1024}K ctx)", context=ctx,
            est_gb=float(m.get("est_gb", 0.0)), ram_gb=float(m.get("ram_gb", 0.0)),
            min_llama_build=int(min_llama.get("build", 0)),
            min_llama_semver=str(min_llama.get("semver", "")),
        )
    return vram, gpu_idx, meta


TIER_VRAM_MB, TIER_GPU_INDICES, LLM_TIERS = _build_llamacpp_tables()


def recommend_tier(total_vram_mb: int) -> str:
    """Recommande un palier LLM depuis la VRAM totale, avec marge de sécurité."""
    if total_vram_mb >= 60000:
        return "64"
    if total_vram_mb >= 46000:
        return "48"
    if total_vram_mb >= 31000:
        return "32"
    if total_vram_mb >= 23000:
        return "24"
    if total_vram_mb >= 15500:
        return "16"
    if total_vram_mb >= 11500:
        return "12"
    if total_vram_mb >= 7500:
        return "8"
    return "0"


def get_tier_metadata(tier: str) -> LlmTierMetadata:
    try:
        return LLM_TIERS[tier]
    except KeyError as exc:
        raise ValueError(f"palier LLM inconnu : {tier}") from exc


def find_tier_profile(profiles_dir: Path, tier: str) -> Path | None:
    """Script de lancement du palier : celui qui charge le modèle du CATALOGUE.

    Un palier peut porter plusieurs scripts (``32gb_*.sh``) : quand son modèle change,
    l'ancien profil RESTE en place pour les installations qui servent encore l'ancien
    modèle (leur wrapper généré l'exécute par chemin absolu). Le profil « du palier » est
    donc celui dont le ``--model`` nomme le fichier du catalogue — pas le premier par ordre
    alphabétique, qui lancerait l'ancien modèle à côté du nouveau fichier téléchargé.
    Repli : premier trouvé (catalogue surchargé, palier hors catalogue). ``None`` si aucun.
    """
    tier_id = tier.removesuffix("gb")
    matches = sorted(Path(profiles_dir).glob(f"{tier_id}gb_*.sh"))
    if not matches:
        return None
    try:
        wanted = get_tier_metadata(tier_id).file
    except ValueError:
        return matches[0]
    for candidate in matches:
        try:
            if wanted in candidate.read_text(encoding="utf-8", errors="ignore"):
                return candidate
        except OSError:
            continue
    return matches[0]
