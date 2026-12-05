#!/bin/bash
# ─────────────────────────────────────────────────────────────────────────────
# PROFIL D'ARBITRAGE — palier 64 Go : Qwen4-35B-A3B (UD-Q8_K_XL)
# ─────────────────────────────────────────────────────────────────────────────
# Contrat alias générique `arbitrage` : cf. AGENTS.md. On ne change QUE ce script.
#
# MODÈLE   : Qwen4-35B-A3B (Apache-2.0, archi qwen4exp, 3B actifs), quant UD-Q8_K_XL.
#            Publié en DEUX parties : 00001 = poids (40,5 Go, en VRAM) ; 00002 = table
#            n-gram « Engram » (21,8 Go). llama-server charge la 2ᵉ partie tout seul à
#            partir de la 1ʳᵉ : les deux doivent être dans le même dossier.
# RAM      : la table reste en RAM système (`-ot per_layer_token_embd=CPU --lazy-mode off`
#            = chargée en entier au démarrage, aucun accès disque à l'inférence) :
#            prévoir ~22 Go de RAM en plus de la VRAM. llm_placement refuse ce palier
#            sous 22 + 16 Go de RAM (palier inférieur proposé).
# VRAM     : mesuré @256K KV q8, v1.1.1, sans MTP : 45,6 Gio sur 3 cartes (15,9 max/carte).
# GPU      : palier visant 64 Go ; sur RTX 3090 24 Go → 3 GPU (--tensor-split 1,1,1).
# RUNTIME  : llama.cpp ≥ v1.1.1 (b12969 : « model: qwen4 »). Plus ancien ⇒ « unknown
#            model architecture ». Qualifier : scripts/detect_llama_server.py --min-semver 1.1.1
# MTP      : la tête de prédiction multi-jetons (fichier MTP/, +2 Go de VRAM, +15 à 45 %
#            en génération) n'est PAS activée : qualité avant vitesse, et ses correctifs
#            amont (b13004/b13005) sont postérieurs à v1.1.1.
#
# RAISONNEMENT : le template Qwen4 porte DEUX contrôles (`enable_thinking`,
#   `reasoning_effort`) et refuse leur combinaison contradictoire. `--reasoning auto`
#   laisse le template décider : le chat d'affinage (enable_thinking=false) et opencode
#   (raisonnement actif) passent tous deux. Budget borné comme les autres paliers.
#
# ÉCHANTILLONNAGE — valeurs OFFICIELLES Qwen4, mode raisonnement :
#   temp 1.0 · top_p 0.95 · top_k 20 · min_p 0.0 · presence 0.0 · repeat 1.0
# Source : https://huggingface.co/Qwen/Qwen4-35B-A3B (et la fiche unsloth/Qwen4-35B-A3B-GGUF)
# Qualification (2026-12-05, Q8_K_XL, 3× RTX 3090) : smoke opencode OK, E2E réel 17/17,
# livrables relus (docs/archive/BENCH_LLM_PALIERS.md).
set -euo pipefail

# Binaire llama.cpp recompilé en CUDA 13.1 ; il embarque déjà un RPATH vers ses
# libs (~/.conda/envs/ik_build/lib) → la résolution ne dépend pas de ces exports.
# CUDA_HOME pointe sur la CUDA réelle de la machine (outils annexes, fallback lib).
# CUDA_HOME : la CUDA réelle de la machine (outils annexes, fallback lib).
# En conteneur, la CUDA peut ne pas être à /usr/local/cuda-13.1 — on teste.
if [[ -d /usr/local/cuda-13.1 ]]; then
    export CUDA_HOME=/usr/local/cuda-13.1
elif [[ -d /usr/local/cuda ]]; then
    export CUDA_HOME=/usr/local/cuda
fi
if [[ -n "${CUDA_HOME:-}" ]]; then
    export PATH=$CUDA_HOME/bin:${PATH:-}
    export LD_LIBRARY_PATH=${LLAMA_LD_LIBRARY_PATH:+$LLAMA_LD_LIBRARY_PATH:}$CUDA_HOME/lib64:${LD_LIBRARY_PATH:-}
else
    export LD_LIBRARY_PATH=${LLAMA_LD_LIBRARY_PATH:+$LLAMA_LD_LIBRARY_PATH:}${LD_LIBRARY_PATH:-}
fi

# numactl optionnel : en conteneur, set_mempolicy peut être interdit (seccomp).
# On teste numactl en silence ; s'il échoue, on exécute le binaire directement.
_LLAMA_BIN="${LLAMA_SERVER:-/home/admin_ia/llama.cpp/build/bin/llama-server}"
# Ajouter le répertoire du binaire au LD_LIBRARY_PATH (libs partagées .so à côté
# du binaire ai-dock précompilé — pas de RPATH dans le build précompilé).
_LLAMA_DIR="$(dirname "$_LLAMA_BIN")"
if [[ -d "$_LLAMA_DIR" ]]; then
    export LD_LIBRARY_PATH="$_LLAMA_DIR:${LD_LIBRARY_PATH:-}"
fi
# CUDA runtime : le binaire ai-dock (CUDA 12.8) a besoin des libs CUDA runtime.
# Dans un conteneur sans CUDA toolkit installé, les libs nvidia du venv torch
# (cu126 — compatible, même major 12) fournissent cudart/cublas/cudnn/etc.
# On ajoute tous les sous-répertoires nvidia/*/lib au LD_LIBRARY_PATH.
for _NVIDIA_LIB_DIR in /app/venv/lib/python*/site-packages/nvidia/*/lib; do
    if [[ -d "$_NVIDIA_LIB_DIR" ]]; then
        export LD_LIBRARY_PATH="$_NVIDIA_LIB_DIR:${LD_LIBRARY_PATH:-}"
    fi
done
# Repli : libs CUDA du système si présentes (hôte avec toolkit installé).
if [[ -d /usr/local/cuda/lib64 ]]; then
    export LD_LIBRARY_PATH="/usr/local/cuda/lib64:${LD_LIBRARY_PATH:-}"
fi
if command -v numactl >/dev/null 2>&1 && numactl --interleave=all true 2>/dev/null; then
    _LLAMA_RUNNER=(numactl --interleave=all "$_LLAMA_BIN")
else
    _LLAMA_RUNNER=("$_LLAMA_BIN")
fi
"${_LLAMA_RUNNER[@]}" \
--model "${MODELS_DIR:-/home/admin_ia/models}/Qwen4-35B-A3B-GGUF/UD-Q8_K_XL/Qwen4-35B-A3B-UD-Q8_K_XL-00001-of-00002.gguf" \
--alias arbitrage \
--host 0.0.0.0 --port 8080 \
--ctx-size 262144 \
--n-predict 81920 \
--threads 44 --threads-batch 88 \
--batch-size 2048 --ubatch-size 1024 \
--parallel 1 \
--flash-attn on \
--jinja \
--reasoning auto \
--reasoning-budget 20480 \
--reasoning-budget-message "OK, I have thought enough. Let me provide the answer now." \
--no-prefill-assistant \
--verbose \
--n-gpu-layers all \
--split-mode layer \
--tensor-split 1,1,1 \
--numa distribute \
--cache-type-k q8_0 \
--cache-type-v q8_0 \
--lazy-mode off \
-ot per_layer_token_embd=CPU \
--temp 1.0 \
--top-p 0.95 \
--top-k 20 \
--min-p 0.0 \
--presence-penalty 0.0 \
--repeat-penalty 1.0 \
--fit on \
--fit-target 4000,4000,4000
