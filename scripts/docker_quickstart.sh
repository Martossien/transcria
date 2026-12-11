#!/usr/bin/env bash
# Quickstart Docker TranscrIA — de `git clone` à un conteneur qui tourne, en une commande.
#
# Orchestre tout ce qu'un déploiement de test demande, sans étape manuelle :
#   1. prérequis (docker ; GPU : driver + accès GPU Docker via scripts/setup_docker_gpu.sh) ;
#   2. génère `.env` + `config.yaml` s'ils sont absents (secrets aléatoires, profil, backend STT) ;
#   3. choisit l'index PyTorch (CUDA détectée vs CPU) et construit l'image ;
#   4. `docker compose up` (profil gpu = tout-en-un, ou cpu = web+scheduler) ;
#   5. vérifie /health et affiche l'URL + les identifiants.
#
# Usage :
#   scripts/docker_quickstart.sh                 # GPU, tout-en-one (défaut)
#   scripts/docker_quickstart.sh --bundled       # GPU, image à modèles EMBARQUÉS (zéro-download)
#   scripts/docker_quickstart.sh --cpu           # sans GPU (web+scheduler, pas d'inférence locale)
#   scripts/docker_quickstart.sh --down          # arrête et nettoie la stack
#   HF_TOKEN=hf_xxx scripts/docker_quickstart.sh # avec modèle gated (Cohere) ; sinon whisper
#   TRANSCRIA_LLM_BACKEND=cloud scripts/docker_quickstart.sh --cpu
#                                                # LLM d'arbitrage chez un fournisseur cloud :
#                                                # les blocs LLM restent actifs (cf. docs/DOCKER.md)
set -euo pipefail
cd "$(dirname "$0")/.."

MODE="gpu"
ACTION="up"
BUNDLED=0
for arg in "$@"; do
    case "$arg" in
        --cpu) MODE="cpu" ;;
        --gpu) MODE="gpu" ;;
        --bundled) MODE="gpu"; BUNDLED=1 ;;
        --down) ACTION="down" ;;
        -h|--help) grep -E '^#( |$)' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "Argument inconnu : $arg" >&2; exit 2 ;;
    esac
done

log()  { printf '\033[0;34m[INFO]\033[0m %s\n' "$*"; }
ok()   { printf '\033[0;32m[OK]\033[0m   %s\n' "$*"; }
warn() { printf '\033[1;33m[WARN]\033[0m %s\n' "$*"; }
err()  { printf '\033[0;31m[ERROR]\033[0m %s\n' "$*" >&2; }

# Désactive un bloc LLM (workflow.<name>.enabled: true → false) dans config.yaml — utilisé en
# mode CPU sans LLM externe (l'UI grise alors proprement résumé/correction).
disable_llm_block() {
    awk -v blk="$1" '
        $0 ~ "^[[:space:]]*"blk":" {f=1}
        f && /^[[:space:]]*enabled:[[:space:]]*true/ {sub(/true/,"false"); f=0}
        {print}' config.yaml > config.yaml.tmp && mv config.yaml.tmp config.yaml
}

# Backend de la LLM d'arbitrage déclaré dans config.yaml (`services.backend`), sans dépendance
# Python hôte : première clé `backend:` NON commentée du bloc `services:` (script|ollama|http|cloud).
config_llm_backend() {
    awk '
        /^services:/ {in_s=1; next}
        in_s && /^[^[:space:]#]/ {in_s=0}
        in_s && /^[[:space:]]+backend:/ {
            v=$0; sub(/^[[:space:]]+backend:[[:space:]]*/, "", v); sub(/[[:space:]]*#.*$/, "", v)
            gsub(/["\047]/, "", v); print v; exit
        }' "${1:-config.yaml}" 2>/dev/null
}

ENV_FILE=".env.docker"
COMPOSE=(docker compose --env-file "$ENV_FILE")
# Profils alternatifs (à ne pas activer ensemble : web et all-in-one publient :7870) :
#   gpu → all-in-one ; split → web + scheduler. db/migrate sont hors profil.
if [[ "$MODE" == "gpu" ]]; then COMPOSE+=(--profile gpu); else COMPOSE+=(--profile split); fi

# ── Action down : arrêt propre ────────────────────────────────────────────────
if [[ "$ACTION" == "down" ]]; then
    [[ -f "$ENV_FILE" ]] || { err "$ENV_FILE absent — rien à arrêter."; exit 1; }
    # `down` respecte les profils : on les active TOUS pour arrêter la topologie réellement
    # démarrée (split OU gpu), quel que soit le mode passé à cette invocation.
    log "Arrêt de la stack…"
    docker compose --env-file "$ENV_FILE" --profile split --profile gpu down
    ok "Stack arrêtée (volumes conservés ; 'docker compose down -v' pour tout purger)."
    exit 0
fi

# ── 1. Prérequis ──────────────────────────────────────────────────────────────
command -v docker >/dev/null || { err "docker introuvable — installer Docker d'abord."; exit 1; }
docker compose version >/dev/null 2>&1 || { err "'docker compose' (v2) requis."; exit 1; }

if [[ "$MODE" == "gpu" ]]; then
    command -v nvidia-smi >/dev/null || { err "GPU demandé mais nvidia-smi introuvable (driver NVIDIA requis). Sinon : --cpu."; exit 1; }
    # Preflight : compute capability ≥ 7.5 ET VRAM ≥ ~12 Go (cf. docs/DOCKER.md). Échoue ICI avec
    # un message clair plutôt que de laisser un crash CUDA cryptique survenir au 1er job. Module
    # stdlib pur (pas de venv requis côté hôte).
    if command -v python3 >/dev/null; then
        # Seuils VRAM par mode : bundled bake la LLM du palier 12 (≥ ~12 Go) ; slim
        # télécharge et peut servir le palier 8 (≥ ~8 Go).
        _PREFLIGHT_ARGS=()
        [[ "${BUNDLED:-0}" = 1 ]] && _PREFLIGHT_ARGS+=(--bundled)
        if ! python3 -m transcria.deploy.gpu_preflight "${_PREFLIGHT_ARGS[@]}"; then
            err "GPU incompatible (voir ci-dessus). Cartes supportées : compute ≥ 7.5 (Turing/RTX 20xx"
            err "  et plus récent) avec ≥ 12 Go de VRAM — table complète dans docs/DOCKER.md."
            exit 1
        fi
    fi
    if ! scripts/setup_docker_gpu.sh --check >/dev/null 2>&1; then
        warn "Accès GPU Docker non configuré — activation via scripts/setup_docker_gpu.sh…"
        scripts/setup_docker_gpu.sh
    else
        ok "Accès GPU Docker déjà configuré."
    fi
fi

# ── 2. Secrets + .env.docker (généré si absent, jamais écrasé) ────────────────
gen_secret() { python3 -c "import secrets;print(secrets.token_hex(${1:-32}))" 2>/dev/null || openssl rand -hex "${1:-32}"; }

if [[ ! -f "$ENV_FILE" ]]; then
    log "Génération de $ENV_FILE (secrets aléatoires)…"
    umask 077
    {
        echo "POSTGRES_PASSWORD=$(gen_secret 18)"
        echo "HF_CACHE_DIR=${HF_CACHE_DIR:-$HOME/.cache/huggingface}"
        echo "HF_TOKEN=${HF_TOKEN:-}"
    } > "$ENV_FILE"
    chmod 600 "$ENV_FILE"
    ok "$ENV_FILE créé."
else
    ok "$ENV_FILE existant conservé."
fi
# shellcheck disable=SC1090
set -a; . "./$ENV_FILE"; set +a

# Mode BUNDLED : image à modèles EMBARQUÉS + cache HF en VOLUME NOMMÉ (`hfcache`, seedé depuis
# l'image au 1er `up`) au lieu du bind du cache hôte. Zéro-download, supprime le piège « File
# exists ». L'image GHCR `:bundled` est tirée si publiée, sinon construite localement (pull-or-build).
if [[ "$BUNDLED" == "1" ]]; then
    export TRANSCRIA_ALLINONE_IMAGE="${TRANSCRIA_ALLINONE_IMAGE:-ghcr.io/martossien/transcria-allinone:bundled}"
    export TRANSCRIA_HF_SOURCE="hfcache"
    ok "Mode BUNDLED : modèles embarqués (whisper + Nemotron 3 + Sortformer + LLM), zéro-download, cache HF = volume nommé."
fi

# ── 3. config.yaml (généré depuis l'exemple si absent) ────────────────────────
# INTENTION de backend LLM, lue AVANT la génération : une config fraîche (copie de l'exemple)
# ne déclare jamais `services.backend: cloud`, la lire après la copie ne servirait à rien.
LLM_BACKEND_INTENT="${TRANSCRIA_LLM_BACKEND:-}"
# config.example.yaml est une config all-in-one valide ; le DSN PostgreSQL est fourni
# au runtime via TRANSCRIA_DATABASE_URL (compose). Sans token HF → backend whisper
# (non gated) pour un test sans friction.
CONFIG_FRESH=0
if [[ ! -f "config.yaml" ]]; then
    CONFIG_FRESH=1
    log "Génération de config.yaml depuis config.example.yaml…"
    cp config.example.yaml config.yaml
    # Mot de passe admin : AUCUN à générer (issue #11 v2) — la clé reste vide et le
    # portail impose la page de création du compte administrateur à la première
    # visite. L'utilisateur choisit son mot de passe là où il ne peut pas le rater.
    # STT : sans token, défaut NON gated (whisper) → zéro friction. Diarisation : "auto"
    # (défaut de la config) = Nemotron 3 de 1 à 8 voix, non gated — jamais besoin du token ;
    # pyannote (gated) n'y sert qu'au-delà de 8 voix ou pour un comptage exact saisi.
    if [[ -z "${HF_TOKEN:-}" ]]; then
        warn "HF_TOKEN absent → STT 'whisper' (NON gated). Diarisation 'auto' : Nemotron 3 (1 à 8 voix, sans token)."
        warn "  Pour le STT de référence (Cohere) et pyannote au-delà de 8 voix : fournir HF_TOKEN ET"
        warn "  accepter les conditions des DEUX modèles sur huggingface.co."
        sed -i 's/^\(\s*stt_backend:\s*\).*/\1"whisper"/' config.yaml
    else
        ok "HF_TOKEN présent → STT 'cohere' (qualité de référence) ; diarisation 'auto' (Nemotron 3 ≤ 8 voix, pyannote au-delà)."
    fi
    # LLM d'arbitrage : l'image GPU (mode gpu) l'EMBARQUE (llama.cpp + petit GGUF tiré au runtime).
    # En mode cpu/split, l'image n'en embarque pas → sans endpoint externe on désactive résumé +
    # correction (l'UI grise alors proprement ces profils ; transcription + diarisation marchent).
    # Multi-STT ciblé : ON par défaut depuis 0.3.4 (config.example.yaml) — rien à activer ici.
    # L'image BUNDLED embarque son secondaire Voxtral ; ailleurs il est téléchargé au 1ᵉ usage.
    if [[ "$MODE" == "gpu" ]]; then
        # Aligner la réservation VRAM de la LLM sur le palier embarqué (l'exemple vaut 60000 =
        # palier 64 Go multi-GPU). SANS ça, l'admission GPU refuserait le 9B (~10,6 Go) sur une
        # carte 12-24 Go (60000 > VRAM). Mapping palier→budget (cf. install_arbitrage.TIER_VRAM_MB).
        # Palier effectif : MIROIR de la rétrogradation automatique de l'entrypoint
        # (transcria/deploy/entrypoint.py, seuil _TIER12_MIN_VRAM_MB=11500) — sans env,
        # une carte < 12 Go recevra le palier 8, la réservation doit suivre (8000 ≤ VRAM).
        _llm_tier="${TRANSCRIA_LLM_TIER:-}"
        if [[ -z "$_llm_tier" ]]; then
            _llm_tier=12
            _max_vram="$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits 2>/dev/null | sort -rn | head -1 | tr -dc '0-9')"
            if [[ -n "$_max_vram" && "$_max_vram" -lt 11500 ]]; then _llm_tier=8; fi
        fi
        case "$_llm_tier" in
            8)  _llm_vram=8000  ;;
            12) _llm_vram=12000 ;; 16) _llm_vram=16000 ;; 24) _llm_vram=24000 ;;
            32) _llm_vram=32000 ;; 48) _llm_vram=48000 ;; 64) _llm_vram=60000 ;;
            *)  _llm_vram=12000 ;;
        esac
        # UNIQUEMENT si la config vient d'être générée depuis l'exemple (llm_vram_mb
        # au défaut 60000 du palier 64) : ne JAMAIS écraser la calibration d'une
        # config EXISTANTE (vécu 2026-07-19 : quickstart lancé dans un dépôt de dev
        # → calibration bi-GPU réelle écrasée silencieusement).
        if grep -qE "^\s*llm_vram_mb:\s*60000\s*$" config.yaml; then
            sed -i "s/^\(\s*llm_vram_mb:\s*\).*/\1${_llm_vram}/" config.yaml
        else
            ok "Calibration LLM existante conservée (config non générée par ce script)."
        fi
        ok "LLM d'arbitrage embarquée (palier ${_llm_tier} Go, llm_vram_mb=${_llm_vram}) → résumé/correction/qualité actifs."
    elif [[ "$LLM_BACKEND_INTENT" == "cloud" ]]; then
        ok "LLM d'arbitrage : fournisseur cloud (cloud) — clé attendue dans .env (variable du fournisseur)."
        warn "  À compléter dans config.yaml avant le 1er traitement : services.backend: cloud ET le MÊME"
        warn "  <fournisseur>/<modèle> dans workflow.arbitration_llm.model_id ET workflow.summary_llm.model_id."
    elif [[ -n "${TRANSCRIA_ARBITRAGE_LLM_HOST:-}" ]]; then
        ok "LLM d'arbitrage externe déclarée (TRANSCRIA_ARBITRAGE_LLM_HOST=${TRANSCRIA_ARBITRAGE_LLM_HOST})."
    else
        warn "Mode CPU sans LLM d'arbitrage externe → résumé + correction désactivés (profils grisés)."
        warn "  Pour les activer : LLM OpenAI-compatible (:8080) + TRANSCRIA_ARBITRAGE_LLM_HOST"
        warn "  (ou host.docker.internal). Détails : docs/DOCKER.md."
        warn "  Ou LLM cloud : relancer avec TRANSCRIA_LLM_BACKEND=cloud (config à régénérer), ou remettre"
        warn "  enabled: true sur workflow.summary_llm ET workflow.arbitration_llm + services.backend: cloud."
        disable_llm_block summary_llm
        disable_llm_block arbitration_llm
    fi
    ok "config.yaml prêt."
else
    ok "config.yaml existant conservé."
    if [[ "$(config_llm_backend config.yaml)" == "cloud" ]]; then
        ok "LLM d'arbitrage : fournisseur cloud (cloud) — clé attendue dans .env (variable du fournisseur)."
    fi
fi

# Secret Flask dans .env applicatif (monté) — INDÉPENDANT de la (re)génération de config.yaml :
# garantit qu'un .env existant mais sans secret en reçoit un (sinon session éphémère).
touch .env  # .env est monté en lecture seule par le compose ; doit exister
# `.+` : une ligne `TRANSCRIA_SECRET=` VIDE ne compte pas comme un secret présent.
if ! grep -Eq '^TRANSCRIA_SECRET=.+' .env 2>/dev/null; then
    umask 077; echo "TRANSCRIA_SECRET=$(gen_secret 32)" >> .env
    ok "TRANSCRIA_SECRET généré dans .env."
fi
# Permissions 600 à chaque exécution (même .env préexistant). Échec → on AVERTIT (fichiers
# de secrets) sans bloquer : un .env monté/possédé par un autre utilisateur peut refuser chmod.
if ! chmod 600 .env "$ENV_FILE" 2>/dev/null; then
    warn "Impossible d'appliquer chmod 600 sur .env / $ENV_FILE — vérifier manuellement les"
    warn "  droits de ces fichiers (secret Flask, mot de passe PostgreSQL, token HF)."
fi

# ── 4. Image : pull (si publiée) ou build ─────────────────────────────────────
if [[ "$MODE" == "gpu" ]]; then
    # Image GPU dédiée (CUDA 12.6 figée, llama.cpp compilé, NeMo/Sortformer) via
    # Dockerfile.allinone-gpu. Si TRANSCRIA_ALLINONE_IMAGE pointe sur un registre (ex. GHCR
    # publiée) et répond → pull ; sinon build local (logique pull-or-build).
    ALLINONE_IMAGE="${TRANSCRIA_ALLINONE_IMAGE:-transcria-allinone:latest}"
    export TRANSCRIA_ALLINONE_IMAGE="$ALLINONE_IMAGE"
    if docker image inspect "$ALLINONE_IMAGE" >/dev/null 2>&1; then
        ok "Image GPU déjà présente localement : $ALLINONE_IMAGE."
    elif [[ "$ALLINONE_IMAGE" == *"/"*"/"* || "$ALLINONE_IMAGE" == *.*/* ]] && docker pull "$ALLINONE_IMAGE" 2>/dev/null; then
        ok "Image GPU récupérée : $ALLINONE_IMAGE (pull)."
    elif [[ "$BUNDLED" == "1" ]]; then
        # Repli build BUNDLED : compose pointe sur Dockerfile.allinone-gpu (slim) → on construit
        # explicitement Dockerfile.allinone-bundled et on le tague comme l'image attendue (utilisée
        # aussi par migrate-gpu). `up` réutilisera l'image présente sans reconstruire le slim.
        log "Build local de l'image BUNDLED (CUDA 12.6 + llama.cpp + modèles embarqués) — long…"
        docker build -f Dockerfile.allinone-bundled -t "$ALLINONE_IMAGE" .
        ok "Image BUNDLED construite : $ALLINONE_IMAGE."
    else
        log "Build local de l'image GPU (CUDA 12.6, compilation llama.cpp + venv) — peut être long…"
        "${COMPOSE[@]}" build
        ok "Image GPU construite."
    fi
else
    # Image CPU (web+scheduler) : index torch CPU (override : TORCH_INDEX_URL).
    TORCH_INDEX_URL="${TORCH_INDEX_URL:-https://download.pytorch.org/whl/cpu}"
    log "Build de l'image transcria:latest (CPU, TORCH_INDEX_URL=$TORCH_INDEX_URL)…"
    docker build --build-arg "TORCH_INDEX_URL=$TORCH_INDEX_URL" -t transcria:latest .
    ok "Image construite."
fi

# ── 4-bis. Pré-téléchargement du modèle d'arbitrage (mode gpu, une fois) ───────
# Le GGUF (~6 Go, palier ${TRANSCRIA_LLM_TIER:-12} Go) n'est PAS dans l'image (build hermétique).
# On le tire AVANT `up`, dans le volume `models` (persistant), pour un démarrage rapide et une
# progression visible. Idempotent (l'entrypoint --provision-only saute si déjà présent).
if [[ "$MODE" == "gpu" ]]; then
    log "Pré-téléchargement du modèle LLM d'arbitrage (une fois, ~6 Go)…"
    if ! "${COMPOSE[@]}" run --rm --no-deps all-in-one --provision-only; then
        warn "Pré-téléchargement du modèle échoué — nouvel essai au premier démarrage du conteneur."
    fi
fi

# ── 4-ter. Moteur de transcription servi par défaut (mode gpu, config NEUVE seulement) ──
# Même phase que install.sh (`default-stt`) : poids Cohere Transcribe 2.0 (~2,4 Go, non gated) tirés
# dans le volume `models`, serveur audio.cpp de l'image LANCÉ pour vérifier qu'il démarre sur cette
# machine, puis seulement bascule de models.stt_backend (le backend ci-dessus devient le repli).
# Tout échec laisse config.yaml intact. Jamais sur une config existante ni en BUNDLED (zéro-download).
# S'en passer : TRANSCRIA_SERVED_STT=0. Le dépôt est monté en /work : config.yaml est en lecture
# seule dans le service, et son remplacement atomique exige le dossier, pas le fichier.
if [[ "$MODE" == "gpu" && "$CONFIG_FRESH" == "1" && "$BUNDLED" != "1" && "${TRANSCRIA_SERVED_STT:-1}" != "0" ]]; then
    _max_vram=$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits 2>/dev/null | sort -n | tail -1)
    if [[ "${_max_vram:-0}" -ge 11500 ]]; then
        log "Transcription : mise en place du moteur servi cohere2 (poids ~2,4 Go, une fois)…"
        if "${COMPOSE[@]}" run --rm --no-deps -v "$PWD:/work" --entrypoint /app/venv/bin/python all-in-one \
                -m transcria.installer.cli default-stt --config /work/config.yaml --runtimes-dir /opt/runtimes; then
            ok "Transcription : cohere2 (Cohere Transcribe 2.0) par défaut."
        else
            warn "Moteur cohere2 non posé — la transcription garde le backend déjà configuré."
        fi
    fi
fi

# ── 5. Démarrage + vérification ───────────────────────────────────────────────
# Le profil (gpu|split) sélectionne les services applicatifs ; db/migrate démarrent selon
# le profil. gpu → all-in-one (+ migrate-gpu) ; split → web + scheduler (+ migrate).
log "Démarrage de la stack ($MODE)…"
"${COMPOSE[@]}" up -d

log "Attente de /health (boot gunicorn/torch)…"
url="http://localhost:7870/health"
for i in $(seq 1 60); do
    if curl -fsS -o /dev/null "$url" 2>/dev/null; then
        echo
        # Première connexion (issue #11 v2) : sans mot de passe configuré, le portail
        # impose la page de création du compte à la première visite — rien à retenir,
        # rien à chercher dans les logs. Une valeur configurée reste respectée.
        _admin_user=$(sed -nE 's/^\s*first_admin_username:\s*"?([^"#]*[^"# ])"?.*/\1/p' config.yaml | head -1)
        _admin_pw=$(sed -nE 's/^\s*first_admin_password:\s*"?([^"#]*[^"# ])"?.*/\1/p' config.yaml | head -1)
        case "${_admin_pw:-}" in
            ""|CHANGE-ME|admin-change-me)
                ok "TranscrIA est prêt → http://localhost:7870"
                ok "Première visite : le portail vous demande de CRÉER le compte administrateur." ;;
            *)
                ok "TranscrIA est prêt → http://localhost:7870  (identifiant : ${_admin_user:-admin}, mot de passe : celui de config.yaml)" ;;
        esac
        ok "Logs : ${COMPOSE[*]} logs -f   |   Arrêt : scripts/docker_quickstart.sh --down"
        if [[ "$MODE" == "gpu" ]]; then
            ok "Tout-en-un : STT + diarisation + LLM d'arbitrage (résumé/correction/relecture) tournent"
            ok "  DANS le conteneur, sur le GPU (séquencés par l'autonomie VRAM). Workflow complet."
            if [[ "$BUNDLED" == "1" ]]; then
                ok "Image BUNDLED : modèles embarqués → aucun téléchargement, cache HF en volume nommé."
            fi
            if [[ -z "${HF_TOKEN:-}" ]]; then
                warn "Mode sans token : STT whisper ; diarisation 'auto' = Nemotron 3 (1 à 8 voix, sans token)."
                warn "  Pour le STT de référence (Cohere) et pyannote au-delà de 8 voix : HF_TOKEN + conditions HF des 2 modèles."
            fi
        fi
        exit 0
    fi
    sleep 3
done
err "/health n'a pas répondu à temps. Inspecter : ${COMPOSE[*]} logs"
exit 1
