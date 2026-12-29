# Runtimes STT servis — audio.cpp & parakeet.cpp comme moteurs de première classe

TranscrIA délègue le service STT à des **runtimes C++ spécialisés**, exactement comme il
délègue la LLM d'arbitrage à llama-server : le produit gère le cycle de vie (démarrage à la
demande, santé, arrêt, admission VRAM), le runtime fait l'inférence. Deux runtimes sont
intégrés, **épinglés sur les commits qualifiés** par notre benchmark de réunions réelles
(`docs/STT_BENCHMARK_REAL_MEETINGS.md`) :

| Backend | Runtime | Modèle recommandé | Mesuré chez nous | Port |
|---|---|---|---|---|
| `qwen3asr` | [audio.cpp](https://github.com/0xShug0/audio.cpp) (0xShug0) | Qwen3-ASR-1.7B (Apache-2.0 ; GGUF Q8 ~1,9 Go depuis release-0.5.1, snapshot HF ~3,9 Go des installs antérieures toujours servable) | **WER 0,421** (0,402 remesuré en v0.9.8), ~11 s/fenêtre de 5 min | 8021 |
| `nemotron` | [parakeet.cpp](https://github.com/mudler/parakeet.cpp) (mudler, MIT) | Nemotron 3.5 ASR 0.6B (GGUF f16, 1,4 Go) | **WER 0,492 — ~2 s/fenêtre de 5 min** | 8022 |
| `voxtralrt` | [audio.cpp](https://github.com/0xShug0/audio.cpp) (0xShug0) | Voxtral-Mini-4B-Realtime (Mistral, Apache-2.0, GGUF Q8_0 ~5,1 Go) | transcription cohérente validée (smoke) — **WER réunions réelles à mesurer** | 8024 |
| `cohere2` | [audio.cpp](https://github.com/0xShug0/audio.cpp) (0xShug0, ≥ v0.9.8) | Cohere Transcribe 2.0 2B (Apache-2.0, **non gated** ; GGUF Q8_0 ~2,4 Go) | **WER 0,377 — 1ᵉʳ du banc entier**, ~6 s/fenêtre de 5 min, ~3,1 Gio de VRAM | 8025 |

Les backends natifs (whisper, cohere, voxtral, kroko, moss…) restent le repli — les
runtimes servis sont **additifs, jamais une dépendance dure**. Depuis 2026-12, `cohere2` est le
moteur **par défaut des installations neuves avec GPU ≥ 12 Go** : `install.sh` (mode express) le
pose par la phase `default-stt`, qui ne bascule qu'après avoir vu le serveur démarrer et garde
le moteur natif en repli (`--no-served-stt` pour s'en passer ; cf. docs/INSTALL.md).

## Installation (une commande par runtime, opt-in)

```bash
# audio.cpp : clone épinglé + build CUDA + venv outils (+ modèle recommandé qwen3)
venv/bin/python -m transcria.installer.cli audiocpp --with-model   # build CUDA (serveur + CLI)
# Diarisation Nemotron 3 seule (audiocpp_cli, sans serveur) : pas besoin de ce build —
#   `installer.cli nemotron-diar` (défaut d'install.sh) pose le PRÉCOMPILÉ CPU de la même
#   release sous runtimes/audiocpp/prebuilt/ ; un build CUDA présent dans bin/ est préféré.
# GGUF Voxtral (facultatif, backend voxtralrt) via le model_manager V2 d'audio.cpp
# (spec v1 depuis release-0.5.1 — l'historique model_manager.py est déprécié) :
#   runtimes/audiocpp/venv/bin/python runtimes/audiocpp/src/tools/model_manager_v2.py \
#       install voxtral_realtime_q8_0   (cwd = runtimes/audiocpp/src ; ou page « Modèles »)
# GGUF Cohere Transcribe 2.0 (facultatif, backend cohere2), même gestionnaire :
#       install cohere_transcribe_2_q8_0     (2B ; le Nano : cohere_transcribe_2_nano_q8_0)

# parakeet.cpp : clone épinglé (submodules ggml) + build CUDA
venv/bin/python -m transcria.installer.cli parakeetcpp
# puis le GGUF Nemotron : page « Modèles » (catalogue) ou
#   hf download mudler/parakeet-cpp-gguf nemotron-3.5-asr-streaming-0.6b-f16.gguf \
#       --local-dir models/parakeet-cpp
```

Les runtimes vivent sous `runtimes/<nom>/{src,bin,COMMIT}` (surchargeable
`TRANSCRIA_RUNTIMES_DIR`). Idempotent : relancer = no-op, `--force` reconstruit le runtime (les modèles
déjà téléchargés sous `src/models` sont préservés).
Le build utilise `CMAKE_CUDA_ARCHITECTURES=native` (l'arch du GPU de la machine —
un défaut inadapté produit des kernels qui plantent à l'inférence).

## Activation en un clic (2026-11-07) — plus de YAML à recopier

Le projet construit ces runtimes lui-même : l'administrateur ne doit pas avoir à recopier les
blocs ci-dessous. Source unique des conventions (port loopback, identifiant servi, lanceur,
repli natif, admission VRAM) : `transcria/stt/served_runtimes.py` (`SERVED_STT`). Trois voies
posent **les mêmes deux fragments** (`inference.stt.backends.<nom>` + `resource_node.engines[]`,
et `inference.mode: hybrid` si la config était `local`), sans jamais écraser ce que l'admin a
déjà réglé (port, carte, URL d'un nœud distant) :

| Voie | Quand | Ce qu'elle fait |
|---|---|---|
| **Installateur** (`installer.cli audiocpp --config config.yaml`, idem `parakeetcpp` ; `install.sh --with-stt-runtimes` le passe) | fin de phase | **déclare** le moteur (route loopback, carte la plus libre) **sans le choisir** comme backend — best-effort, config absente = message |
| **Page Modèles** → carte « Moteurs STT servis » | runtime construit | « Activer (transcription) » ou « Résumé seul » : fragments + `models.stt_backend` / `summary_stt_backend` ; pris en compte au prochain traitement ; poids manquants = avertissement, ligne « STT servi » à télécharger |
| **Réglages** → Backend STT / Backend STT du résumé | moteur servi choisi sans route | auto-configuré à l'enregistrement ; runtime absent = sauvegarde refusée avec la commande à lancer |

Module pur : `transcria/config/served_stt_provisioning.py` (`plan_served_backend` → `apply_in_memory` /
`apply_to_file`, round-trip ruamel : commentaires, mode et propriétaire du fichier conservés). Doctor :
« Moteur STT servi choisi (route ↔ moteur) » — un moteur choisi sans route, une route loopback
sans moteur déclaré, ou deux ports différents sont nommés (éditions YAML à la main). En topologie
**split**, l'URL du nœud reste à saisir dans l'onglet YAML (rien à lancer sur la frontale) : le
doctor ne réclame alors aucun moteur local.

## Configuration

```yaml
models:
  stt_backend: qwen3asr            # ou nemotron
  # OU : garder le pipeline sur cohere et ne servir que la PHASE RÉSUMÉ (lot 2) —
  # bench réunions réelles : qwen3asr = meilleure qualité + ×2,4 vs cohere.
  # Le pré-vol assure AUSSI le moteur du résumé (all-in-one : auto-lancement ;
  # split : /engines/ensure) — mêmes topologies que le backend principal.
  # summary_stt_backend: qwen3asr

inference:
  mode: hybrid                     # STT servi, reste du pipeline local
  stt:
    backends:
      qwen3asr:
        url: "http://127.0.0.1:8021/v1"
        model: "qwen3-asr-1.7b"    # doit matcher l'id servi (cf. lanceur)
        response_format: "json"
        fallback_backend: "whisper"   # repli NATIF si le serveur tombe (sinon erreur explicite)
      nemotron:
        url: "http://127.0.0.1:8022/v1"
        model: "nemotron"
        response_format: "json"
        fallback_backend: "parakeet"
      voxtralrt:                   # Voxtral-Mini-4B-Realtime (Mistral), même runtime audio.cpp
        url: "http://127.0.0.1:8024/v1"
        model: "voxtral-mini-4b-rt"
        response_format: "json"
        fallback_backend: "whisper"
      cohere2:                     # Cohere Transcribe 2.0 (2B), même runtime audio.cpp
        url: "http://127.0.0.1:8025/v1"
        model: "cohere-transcribe-2"
        response_format: "json"
        fallback_backend: "whisper"

resource_node:                     # all-in-one : la machine EST son nœud de ressources
  engines:
    - { name: qwen3asr, script: scripts/launch_stt_qwen3asr.sh, gpu: 5, gpu_mem: 0.25, port: 8021 }
    - { name: nemotron, script: scripts/launch_stt_nemotron.sh, gpu: 5, gpu_mem: 0.10, port: 8022,
        health_path: /health }     # parakeet-server n'a pas de /v1/models
    - { name: voxtralrt, script: scripts/launch_stt_voxtral.sh, gpu: 5, gpu_mem: 0.20, port: 8024 }
    - { name: cohere2, script: scripts/launch_stt_cohere2.sh, gpu: 5, gpu_mem: 0.15, port: 8025 }
```

**Démarrage automatique** : en all-in-one, une URL loopback + un moteur homonyme déclaré
suffit — le pré-vol des jobs **lance le moteur lui-même** (cycle A/B/C du superviseur,
vérifié E2E : moteur éteint au départ → job complet). En topologie split, le nœud de
ressources fait la même chose via `/engines/ensure` (mécanique historique inchangée).
`idle_timeout_s` active l'arrêt sur inactivité. `gpu_mem` ne pilote que l'**admission**
VRAM (ces serveurs ignorent `STT_GPU_MEM`) — calibrer sur la conso mesurée (repères en
tête des scripts de lancement).

## Bon à savoir

- **MP3** : audio.cpp ne le gère pas — sans impact, TranscrIA envoie toujours du WAV
  16 kHz mono (`RemoteTranscriber._materialize_wav`).
- **Langue** : audio.cpp accepte `language` ; parakeet-server le tolère sans l'utiliser
  (Nemotron sort la langue source — surveiller la colonne EN % du protocole de bench sur
  audio très dégradé).
- **Nemotron via audio.cpp** (alternative au parakeet-server, ~4× plus rapide au bench :
  ~2 s / fenêtre de 5 min) : même lanceur avec la famille dédiée —
  `STT_FAMILY=nemotron_asr STT_MODEL=…/nemotron-3.5-asr-streaming-0.6b STT_SERVED_NAME=nemotron
  STT_PORT=8022 ./scripts/launch_stt_qwen3asr.sh` (modèle : `model_manager_v2.py install <paquet nemotron>` — `list` pour l'id exact —
  dans le venv du runtime). L'API expose alors `/v1/models` (pas besoin de `health_path`).
- **Voxtral via audio.cpp** (backend `voxtralrt`) : Voxtral-Mini-4B-Realtime (Mistral,
  Apache-2.0), servi en GGUF Q8_0 par le MÊME binaire audio.cpp (famille `voxtral_realtime`,
  lanceur dédié `scripts/launch_stt_voxtral.sh`, port 8024). Le modèle supporte le mode
  `streaming` en amont — non exploité ici (transcription batch), mais utile pour un futur
  chantier temps réel.
- **Cohere Transcribe 2.0 via audio.cpp** (backend `cohere2`, audio.cpp ≥ v0.9.8) : modèle 2B de
  Cohere (Apache-2.0, **non gated** — aucun token Hugging Face, contrairement au backend natif
  `cohere`), servi en GGUF Q8_0 par le MÊME binaire (famille `cohere_asr2` — le nom `cohere_asr_v2`
  des pré-versions n'existe plus), lanceur `scripts/launch_stt_cohere2.sh`, port 8025. Mesuré le
  2026-12-11 sur nos 8 fenêtres de référence : WER moyen 0,377 (témoin Qwen3-ASR le même jour :
  0,402), ~6 s par fenêtre de 5 min, ~3,1 Gio de VRAM ; le Nano (450M, ~1,2 Gio) fait 0,417 en
  ~3,5 s. **Dans le pipeline (découpage par tours de parole) : 0,443** — entre Whisper (0,437) et
  le Cohere natif (0,460), en 46 s par fenêtre contre ~110 s : l'avance vient du contexte long,
  que les tours courts lui retirent. Sans `language`, la langue est détectée. L'endpoint standard rend le texte seul ; **les mots horodatés** (10 ms, sans score de confiance) viennent de la route enrichie `/v1/audio/transcriptions/details`, que TranscrIA n'appelle que sur demande : `inference.stt.backends.cohere2.word_timestamps: true` (opt-in ; le lanceur pose `return_timestamps` dans `default_request_options` de la config serveur, seule voie lue en upload multipart — `STT_WORD_TIMESTAMPS=0` la retire). **Défaut : texte seul** (issue #16) — mesuré sur une réunion réelle de 2 h à 8 voix, le réalignement mot à mot éparpillait les répliques courtes entre locuteurs en découpage par tours (581 segments ≤ 2 mots contre 168), pour un texte identique. Le serveur compte en échantillons (`start_sample`, `sample_rate`) ; son champ `confidence` vaut 0 faute de score et n'est jamais repris comme probabilité.
- **Spec de modèle (audio.cpp ≥ `edbdf586`)** : le serveur résout un « model spec » par
  famille. Le binaire est donc compilé avec `AUDIOCPP_DEPLOYMENT_BUILD=ON` (specs `.json`
  embarqués) pour rester auto-suffisant une fois copié hors de `src/` (installeur **et** les
  3 Dockerfiles) — sinon `model package spec not found for family '<famille>'` au démarrage.
- **Santé** : `health_path`/`health_mode` par moteur dans le manifeste ; le warning
  `AsrClient.health` (« modèle absent de /models ») est attendu et non bloquant pour
  parakeet-server.
- **Doctor** : `python -m transcria.diagnostics.doctor` vérifie que tout moteur
  `qwen3asr`/`nemotron` déclaré a son runtime provisionné **au commit épinglé**
  (binaire + `COMMIT`) — WARN avec la commande de provisionnement sinon.
- **Épinglage** : les commits qualifiés vivent dans
  `transcria/installer/{audiocpp,parakeetcpp}_phase.py` — monter de version = changer le
  SHA, reconstruire (`--force`), puis un **test de fumée réel** (lancer le moteur,
  transcrire un fichier) avant de pousser. La requalification sur le banc est réservée
  à un changement de MODÈLE, pas à un simple bump du runtime.
- Ces projets évoluent vite (bug de session corrigé en amont le jour de notre
  signalement) : c'est la raison d'être de l'épinglage et du repli natif.
