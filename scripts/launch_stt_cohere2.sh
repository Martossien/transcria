#!/usr/bin/env bash
# Lance le runtime STT servi audio.cpp avec Cohere Transcribe 2.0 (backend `cohere2`),
# API compatible OpenAI (/v1/audio/transcriptions, accepte `language` ; sans `language`
# la langue est détectée).
#
# Modèle : CohereLabs/cohere-transcribe-2.0 (Apache-2.0, NON gated — aucun token HF),
# GGUF du dépôt audio-cpp/audio.cpp-gguf. MÊME runtime/binaire que qwen3asr — seuls la
# famille du loader (`cohere_asr2`, audio.cpp ≥ v0.9.8) et le modèle changent.
#
# PRÉREQUIS (une fois) :
#   venv/bin/python -m transcria.installer.cli audiocpp
#   runtimes/audiocpp/venv/bin/python runtimes/audiocpp/src/tools/model_manager_v2.py \
#       install cohere_transcribe_2_q8_0        # (cwd = runtimes/audiocpp/src) ou page « Modèles »
#
# USAGE
#   ./scripts/launch_stt_cohere2.sh
#   STT_GPU=0 STT_PORT=8025 ./scripts/launch_stt_cohere2.sh
#   scripts/stop_stt.sh --port 8025                        # pour arrêter
#
# PARAMÈTRES (variables d'env, défauts)
#   STT_GPU=0            GPU dédié (CUDA_VISIBLE_DEVICES — index RELATIF côté serveur)
#   STT_PORT=8025        port HTTP (hors llm_cleanup_ports ; distinct des autres moteurs servis)
#   STT_MODEL            chemin du GGUF (défaut : le 2B Q8_0 ; le Nano
#                        cohere-transcribe-2.0-nano-q8_0.gguf se sert de la même façon)
#   STT_SERVED_NAME=cohere-transcribe-2   id servi (doit matcher inference.stt.backends.cohere2.model)
#   STT_WORD_TIMESTAMPS=1   mots horodatés (option `return_timestamps` du modèle, posée dans la
#                        config serveur) ; 0 = texte seul. Rendus par /v1/audio/transcriptions/details.
#
# BON À SAVOIR
#   - Mesuré sur RTX 3090 (2B Q8_0, audio.cpp v0.9.8) : ~3,1 Gio de VRAM, 73 s d'audio en 2 s.
#   - STT_GPU_MEM est IGNORÉ par audiocpp_server : la fraction du manifeste ne sert qu'à l'admission.
#   - L'endpoint standard rend le texte seul ; la route /details rend en plus les mots horodatés
#     (10 ms, sans score de confiance). Les tours viennent de la diarisation du pipeline.
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
source "$SCRIPT_DIR/_stt_serve_lib.sh"

RUNTIMES_DIR="${TRANSCRIA_RUNTIMES_DIR:-$REPO_ROOT/runtimes}"
AUDIOCPP_HOME="$RUNTIMES_DIR/audiocpp"

STT_LABEL="stt-cohere2"
STT_ENGINE="custom"
STT_GPU="$(_stt_default STT_GPU VLLM_GPU 0)"
STT_PORT="$(_stt_default STT_PORT VLLM_PORT 8025)"
STT_HOST="${STT_HOST:-0.0.0.0}"
STT_MODEL="${STT_MODEL:-$AUDIOCPP_HOME/src/models/Cohere-Transcribe-2-GGUF/cohere-transcribe-2.0-q8_0.gguf}"
# Image Docker : pas de sources audio.cpp, les poids vivent dans MODELS_DIR (volume persistant).
_ALT_MODEL="${MODELS_DIR:-$REPO_ROOT/models}/Cohere-Transcribe-2-GGUF/cohere-transcribe-2.0-q8_0.gguf"
if [[ ! -e "$STT_MODEL" && -e "$_ALT_MODEL" ]]; then STT_MODEL="$_ALT_MODEL"; fi
STT_SERVED_NAME="${STT_SERVED_NAME:-cohere-transcribe-2}"
STT_FAMILY="${STT_FAMILY:-cohere_asr2}"
STT_REQUEST_OPTIONS=()
if [[ "${STT_WORD_TIMESTAMPS:-1}" != "0" ]]; then
    STT_REQUEST_OPTIONS=(--request-option return_timestamps=true)
fi

if [[ ! -x "$AUDIOCPP_HOME/bin/audiocpp_server" ]]; then
    echo "[$STT_LABEL] ERREUR : $AUDIOCPP_HOME/bin/audiocpp_server absent." >&2
    echo "[$STT_LABEL] Provisionner : venv/bin/python -m transcria.installer.cli audiocpp" >&2
    exit 1
fi
if [[ ! -e "$STT_MODEL" ]]; then
    echo "[$STT_LABEL] ERREUR : modèle absent ($STT_MODEL)." >&2
    echo "[$STT_LABEL] Télécharger : paquet cohere_transcribe_2_q8_0 (model_manager) ou page « Modèles »." >&2
    exit 1
fi

CFG_JSON="$AUDIOCPP_HOME/etc/server_${STT_PORT}.json"
mkdir -p "$AUDIOCPP_HOME/etc"
if ! "$REPO_ROOT/venv/bin/python" -m transcria.installer.audiocpp_phase \
    --emit-config --port "$STT_PORT" --host "$STT_HOST" \
    --model-id "$STT_SERVED_NAME" --model-path "$STT_MODEL" \
    --family "$STT_FAMILY" "${STT_REQUEST_OPTIONS[@]}" > "$CFG_JSON"; then
    echo "[$STT_LABEL] ERREUR : émission de la config serveur échouée (venv/import ?)." >&2
    rm -f "$CFG_JSON"
    exit 1
fi

STT_SERVE_CMD=("$AUDIOCPP_HOME/bin/audiocpp_server" --config "$CFG_JSON")
STT_RESERVE_PORTS=("$STT_PORT")

stt_serve
