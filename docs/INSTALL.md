# Guide d'installation et de configuration de TranscrIA

> 🇬🇧 English readers: a condensed English guide covers the paths people actually take —
> [INSTALL.en.md](INSTALL.en.md). This French document remains the exhaustive reference.

Ce guide détaille l'installation complète de TranscrIA, de la machine nue jusqu'au premier transcodage.

---

## Table des matières

1. [Prérequis matériels et logiciels](#1-prérequis-matériels-et-logiciels)
2. [Script d'installation automatique (install.sh)](#2-script-dinstallation-automatique-installsh)
3. [Installation du système](#3-installation-du-système)
4. [Environnement Python (venv)](#4-environnement-python-venv)
5. [Installation de TranscrIA](#5-installation-de-transcria)
6. [Modèles IA](#6-modèles-ia)
7. [Configuration](#7-configuration)
8. [Services externes](#8-services-externes)
9. [Vérification de l'installation](#9-vérification-de-linstallation)
10. [Lancement](#10-lancement)
11. [Service systemd](#11-service-systemd)
12. [Dépannage](#12-dépannage)
13. [Déploiement distribué (frontale + nœud de ressources)](#13-déploiement-distribué-frontale--nœud-de-ressources)
14. [Reprendre le projet sur une AUTRE machine](#14-reprendre-le-projet-sur-une-autre-machine--ce-que-git-ne-transporte-pas)

---

> **Deux topologies de déploiement.** Les sections 1 à 12 décrivent l'installation
> **tout-en-un** (web + GPU sur la même machine). Si vous voulez séparer la frontale
> (web/CPU) d'un **nœud de ressources** GPU distant, lisez d'abord 1→12 puis la
> **section 13** qui ne décrit que les différences. Conception : `docs/SERVICE_RESSOURCES_GPU.md`.

> **Déploiement Docker.** Ce guide couvre l'installation **native**. Pour un déploiement
> **conteneurisé** (image, compose, GPU via CDI, quickstart en une commande), voir
> `docs/DOCKER.md`. Les primitives `--skip-deps` / `--pg-existing` d'`install.sh` (§2)
> servent aussi aux couches de build et aux bases provisionnées en amont.

---

## 1. Prérequis matériels et logiciels

### Matériel

| Composant | Minimum | Recommandé |
|---|---|---|
| CPU | 8 cœurs | 16+ cœurs |
| RAM | 32 Go | 64 Go |
| GPU | 1× NVIDIA **8 Go** VRAM (compute ≥ 7.5) | 1-2× NVIDIA 24+ Go (ex: RTX 3090/4090/5090) |
| Disque | 100 Go SSD | 500+ Go NVMe |

> **Note GPU** : depuis la 0.4.2, le **workflow complet** (STT + diarisation + résumé/
> correction LLM) tourne dès **8 Go de VRAM** sur un seul GPU : l'autonomie VRAM
> charge/décharge les modèles séquentiellement et le palier LLM est choisi selon la
> carte (8/12/16/24/32/48/64 Go). Plus de VRAM = paliers LLM plus grands et moins de
> rechargements. Sans GPU compatible, le profil CPU (Kroko) assure la transcription.
> RTX 50xx (Blackwell) : driver ≥ 580 requis.

### Logiciels système

| Logiciel | Version | Installation |
|---|---|---|
| Ubuntu / Debian | 22.04+ | — |
| Python | 3.11+ | `apt install python3.11` |
| Module venv (`ensurepip`) | — | `apt install python3-venv` — **requis** pour créer le venv ; sur Debian/Ubuntu c'est un paquet séparé de `python3`, sans lui `python -m venv` échoue |
| CUDA Toolkit | 12.x | Voir [docs.nvidia.com/cuda](https://docs.nvidia.com/cuda) |
| NVIDIA Driver | 535+ | `apt install nvidia-driver-535` |
| ffmpeg / ffprobe | 4.4+ | `apt install ffmpeg` / `dnf install ffmpeg-free` — **l'installateur propose de le faire** s'il manque |
| curl | — | `apt install curl` — utilisé pour télécharger opencode (LLM d'arbitrage) ; sinon repli vers une commande manuelle |
| lsof | — | `apt install lsof` — utilisé par `start.sh` / `stop.sh` |
| PostgreSQL *(principal hors dev)* | 13+ | `apt install postgresql` — requis en production/split/Docker ; SQLite seulement dev local ou demande explicite |

> `install.sh` **vérifie ces prérequis en amont** et s'arrête avec un message clair si un binaire requis (Python 3.11+, module venv, ffmpeg/ffprobe) manque — pas de plantage silencieux. `curl` et `lsof` sont signalés en avertissement.

> Les pilotes Python de base de données (`psycopg`, `alembic`) sont installés par
> `pip install -r requirements.txt`. Seul le **serveur** PostgreSQL est un paquet
> système. PostgreSQL est le choix normal pour une installation durable ; SQLite
> reste un repli de développement local mono-process ou un choix explicite de
> l'utilisateur.

### Vérification GPU

```bash
nvidia-smi
# Doit afficher vos GPU avec CUDA 12.x
```

---

## 2. Script d'installation automatique (install.sh)

**C'est la méthode recommandée** pour toute installation fraîche. Le script gère l'ensemble de la chaîne en une seule commande et guide interactivement les valeurs qui ne peuvent pas être auto-détectées.

```bash
git clone https://github.com/Martossien/transcria.git
cd transcria
./install.sh
```

### Mode express (défaut interactif)

Sans drapeau, sur un terminal, le profil `all-in-one` passe en **mode express** : le
script détecte tout (matériel → palier LLM par placement réel, `psql` + sudo + **serveur
qui répond à `pg_isready`** → PostgreSQL local avec mot de passe généré, token HF →
choix des modèles), affiche **un récapitulatif « voilà ce que je vais faire »**, pose
**une seule confirmation**, puis déroule le chemin non-interactif existant. Trois
décisions propres à l'express :

- **Si PostgreSQL manque, l'installateur le propose** — avant le récapitulatif, pour que
  celui-ci dise la vérité sur la base réellement utilisée. Deux situations, deux
  questions : *aucun `psql`* → proposer de l'installer (`apt-get install postgresql` ou
  `dnf install postgresql-server postgresql` + `postgresql-setup --initdb`, selon la
  famille déclarée par `/etc/os-release`) ; *serveur installé mais muet* → proposer
  seulement de le démarrer. Rien n'est installé sans un « o » explicite ; refus, absence
  de droits (ni root ni sudo) ou non-interactif ⇒ SQLite, comme avant. Après l'opération,
  c'est la **sonde rejouée** (`psql` + `pg_isready`) qui tranche, jamais le code retour
  du gestionnaire de paquets.

- **Avec un GPU ≥ 12 Go, sur une config fraîche** (mode express ou `-y`), la transcription par défaut est
  **Cohere Transcribe 2.0** servi par audio.cpp (backend `cohere2` : non gated, ~3 Gio de VRAM,
  lancé à la demande). L'installateur compile audio.cpp en CUDA (plusieurs minutes ; il faut
  `git`, `cmake`, un compilateur C++ et `nvcc`), télécharge ~2,4 Go de poids, **vérifie que le
  serveur démarre**, puis seulement choisit ce moteur. Si une étape échoue — ou s'il manque de
  quoi compiler — rien n'est changé : le moteur natif décrit ci-dessous reste en place, et il
  sert de repli au moteur servi. `--no-served-stt` pour s'en passer ; à poser plus tard :
  `venv/bin/python -m transcria.installer.cli default-stt --config config.yaml`. Sans GPU ou sur
  une petite carte, ce moteur n'est pas proposé (l'archive CPU d'audio.cpp n'a pas de serveur).
- **Sans token HF, sur une config fraîche**, le STT natif est le moteur non-gated choisi
  selon le matériel : **whisper** avec un GPU ≥ 12 Go (même choix que le quickstart
  Docker) ; **Kroko (STT CPU)** sur un GPU < 12 Go — le GPU entier reste à la LLM du
  palier 8 — ainsi que **sans GPU**. La diarisation est **« auto »** dans tous les cas
  (défaut depuis 0.4.7) : Nemotron 3 de 1 à 8 voix, non gated, sur CPU dès l'upload —
  `install.sh` pose son binaire précompilé (55 Mo) et ses poids (199 Mo) sur les profils qui
  diarisent localement (all-in-one, scheduler ; `--no-nemotron-diar` pour s'en passer) ; pyannote n'intervient qu'au-delà de 8 voix ou pour
  un comptage exact saisi. Le STT de référence Cohere reste activable ensuite depuis
  *Administration → Modèles* avec un token. Une `config.yaml` existante n'est **jamais**
  retouchée.
- Aucun mot de passe admin n'est demandé en express : à la **première visite du
  portail**, une page vous demandera de créer le compte administrateur (identifiant +
  mot de passe de votre choix) — le résumé final le rappelle.

`./install.sh --expert` restaure le pas-à-pas historique (une question par choix) ;
`--non-interactive` reste le mode CI sans aucun prompt. Répondre `n` au récapitulatif
sort proprement **avant toute mutation**.

### Ce que fait install.sh

| Étape | Action |
|---|---|
| Prérequis | Vérifie Python 3.11+, module venv (`ensurepip`), nvidia-smi, ffmpeg/ffprobe, curl, lsof |
| Venv | Crée ou réutilise `venv/`, met pip à jour |
| PyTorch | Détecte la version CUDA (`nvidia-smi`) et installe le wheel correspondant (`cu121`/`cu124`/`cu126`, `cu130` dès un driver CUDA 13 — requis pour les RTX 50xx) |
| Dépendances | Installe `requirements.txt` + `accelerate` + `python-dotenv` |
| Répertoires | Crée `jobs/`, `models/`, `instance/` |
| Config | Génère `config.yaml` via `scripts/bootstrap_config.py` (auto-détection des binaires et chemins) |
| Base de données | PostgreSQL si `psql` + droits + serveur qui répond ; **sinon l'installateur propose de l'installer ou de le démarrer** (une question, jamais en douce) ; refus ⇒ SQLite, dont le schéma est créé sur place (`alembic upgrade head`) |
| Modèles IA | Vérifie Cohere ASR (répertoire local **ou cache HF** par repo id), cache pyannote HF, modèle LLM local configuré — affiche un tableau OK/MANQUANT |
| Config interactive | Demande mot de passe admin, chemin Cohere si absent (propose téléchargement), HF_TOKEN pour pyannote |
| opencode | Détecte dans PATH / `~/.opencode/bin/` (v1 **ou v2**, jamais écrasé) ; sinon **propose l'installation (interactif) ou l'installe automatiquement (`--non-interactive`, profils LLM)** d'une **copie privée épinglée** sous `~/.transcria/opencode/` (HOME du service) (rien sur le PATH) + génère `opencode.json` |
| **LLM d'arbitrage** | **Détecte les GPU, recommande le palier plaçable (12/16/24/32/48/64 Go, placement par carte), propose de télécharger le GGUF adapté et l'active** (cf. § dédié ci-dessous) |
| Imports | Vérifie torch, flask, transformers, accelerate, pyannote |
| Service systemd | Adapte les chemins dans `transcria.service` et installe via sudo |
| Validation | Lance `venv/bin/python scripts/doctor.py --config config.yaml --profile <profil>` et affiche le résultat dans le résumé |
| Résumé | Bilan clair OK/MANQUANT pour chaque modèle et les valeurs restantes à corriger |

### Options

```bash
./install.sh --help                # Afficher toutes les options
./install.sh --profile all-in-one  # Défaut : app + scheduler + worker sur une machine
./install.sh --profile web         # Frontale Gunicorn seule (PostgreSQL requis)
./install.sh --profile scheduler   # Ordonnanceur/worker unique (PostgreSQL requis)
./install.sh --profile resource-node # Nœud GPU inference_service seul
./install.sh --profile migrate     # Service one-shot Alembic seul
./install.sh --profile web --plan  # Afficher le plan sans créer venv/config/.env/service
./install.sh --no-service          # Sauter l'installation systemd
./install.sh --no-torch            # PyTorch déjà installé (évite la réinstallation)
./install.sh --skip-deps           # Venv/dépendances déjà fournis (couche build Docker, venv existant) : ne touche pas à pip (implique --no-torch)
./install.sh --cuda cu124          # Forcer la version CUDA (cu121 / cu124 / cu126 / cu130)
./install.sh --user monuser        # Utilisateur pour le service systemd (défaut: $USER)
./install.sh --install-dir /opt/x  # Répertoire d'installation (défaut : répertoire courant)
./install.sh --hf-token hf_xxx     # Token HuggingFace (pour pyannote, sauvegardé dans .env)
./install.sh --force-config        # Régénérer config.yaml même s'il existe déjà
./install.sh --non-interactive     # Mode CI/automatisation (pas de prompts ; installe opencode automatiquement si le profil requiert le LLM)
./install.sh --expert              # Pas-à-pas historique (une question par choix) — sinon, TTY all-in-one = mode express (cf. § ci-dessus)
./install.sh --skip-doctor         # Sauter explicitement la validation post-install doctor
./install.sh --strict-doctor       # Validation post-install stricte (warnings doctor = échec)
./install.sh --locale en           # Langue (fr|en) : interface, livrables ET sortie de l'installateur

# PostgreSQL
./install.sh --postgres             # PostgreSQL local : crée rôle/base, écrit DSN, applique alembic
./install.sh --postgres --pg-migrate # + migre les données SQLite existantes
./install.sh --sqlite-dev           # SQLite explicite, dev local mono-process uniquement
# --no-postgres reste accepté comme alias historique de --sqlite-dev
```

### Langue (français / anglais)

TranscrIA est **bilingue FR/EN**. La langue est **la toute première question** de l'installation
interactive (ou `--locale fr|en`, ou l'env `TRANSCRIA_DEFAULT_LOCALE=en`). Le choix :

- écrit `i18n.default_locale` dans `config.yaml` (langue par défaut de l'interface web) ;
- pilote **toute la sortie de l'installateur et du `doctor`** (français ou anglais) ;
- sert de défaut ; chaque utilisateur peut ensuite changer via le **sélecteur de langue** de la
  barre de navigation (préférence persistée dans `users.locale`), et la **langue des livrables**
  (compte-rendu, corrections) se règle **par job** à l'étape Contexte.

Le défaut est `fr` (comportement inchangé). `available_locales` (`config.yaml`) liste les langues
proposées (`["fr", "en"]`). En Docker/CI non interactif, passer `TRANSCRIA_DEFAULT_LOCALE=en`.

```bash
./install.sh --pg-host 127.0.0.1 --pg-port 5432 --pg-db transcria --pg-user transcria --pg-password "mon_mot_de_passe" --pg-migrate
# PostgreSQL distant : créer d'abord rôle/base côté serveur, puis fournir --pg-host/--pg-user/--pg-password.
./install.sh --postgres --pg-existing --pg-host db --pg-user transcria --pg-password "..."  # Base déjà provisionnée (Docker, base distante, migrate) : écrit DSN + alembic, sans bootstrap privilégié
./install.sh --postgres --pg-defer  # Écrit le DSN SANS se connecter ni migrer (build d'image hermétique ; le schéma est appliqué au runtime par le job migrate)

# Nœud de ressources GPU
./install.sh --inference-service    # Installer le nœud de ressources GPU seul (ne PAS installer le service web)
```

> Si PostgreSQL est demandé explicitement (`--postgres` ou réponse interactive positive),
> l'installation échoue en cas d'erreur au lieu de poursuivre silencieusement en SQLite.
> SQLite reste réservé au développement local ou à une demande explicite
> (`--sqlite-dev` / alias historique `--no-postgres`).

> **Conteneurs / orchestration.** `--skip-deps` et `--pg-existing` sont les primitives
> prévues pour Docker et les déploiements où l'environnement est provisionné en amont :
> les dépendances Python sont installées en couche *build* (`--skip-deps` évite tout
> `pip` à l'exécution), et PostgreSQL est un service/conteneur séparé dont le rôle et la
> base existent déjà (`--pg-existing` écrit le DSN puis applique Alembic, sans tenter de
> bootstrap privilégié via `sudo postgres`). C'est aussi le mode naturel du profil
> `migrate`. Ces deux chemins sont couverts de bout en bout par `tests/test_install_e2e.py`
> (install réelle des profils `web`/`scheduler` en bac à sable + barrière doctor).

### Ce que install.sh ne fait pas

- Installer les pilotes NVIDIA ou le CUDA Toolkit (section 3)
- Compiler **llama.cpp** (le binaire `llama-server` ≥ b9630 est à fournir ; install.sh le détecte **et le qualifie** — version réelle via l'arbre git, résolution des `.so`, build CUDA — cf. `scripts/detect_llama_server.py`)
- Télécharger les poids **STT (Cohere)** et le cache **pyannote** automatiquement (l'install les vérifie et propose Cohere ; pyannote nécessite `HF_TOKEN` + acceptation des conditions)

Ces étapes sont documentées dans les sections suivantes.

> **Téléchargements accélérés** : les poids Hugging Face sont récupérés via
> `hf_transfer` (multi-flux Rust, dans `requirements.txt`) avec **repli
> automatique** sur la voie Python classique en cas d'échec — aucun réglage
> requis. Pour forcer la voie classique (proxy capricieux, débogage) :
> `TRANSCRIA_NO_HF_TRANSFER=1`. Le résumé final d'installation affiche la
> **durée totale** (métrique « time-to-first-job »).

### Choix du backend LLM (Ollama / llama.cpp / vLLM)

Depuis la v0.1.0-beta.7, la LLM d'arbitrage est **multi-backend**, et le choix « palier VRAM →
modèle » vit dans un **catalogue de données unique** `transcria/data/llm_profiles.yaml` (aucune
taille en dur ; surchargeable via `workflow.arbitration_llm.profiles_file`). En all-in-one,
`install.sh` **propose le backend** (flag `--llm-backend {ollama|llamacpp}` en non-interactif) :

- **Ollama** — voie « facile » : `curl … | sh` auto-suffisant (runtime CUDA embarqué, **aucune
  compilation, aucun `nvcc`, aucun token HF**), modèle tiré par `ollama pull` selon le matériel.
  Sur multi-GPU, `OLLAMA_SCHED_SPREAD` répartit un gros modèle.
- **llama.cpp** — voie « contrôle » (quantifications fines, KV `q8_0`, tensor-split) ; **recommandé
  pour les petits paliers (12/16/24 Go)**. Le binaire CUDA suit une échelle : détecter un
  `llama-server` existant → **binaire précompilé ai-dock** (opt-in, build épinglé, sha256 vérifié —
  auto-téléchargé en non-interactif si absent) → compiler si `nvcc` présent → échec propre.
- **vLLM** — topologie split (frontale + nœud), FP8, tensor-parallel.

La **réservation VRAM** (`gpu.llm_vram_mb`) est **dérivée de la taille RÉELLE du modèle** (poids +
KV calculé) puis **recalée par la mesure au 1ᵉʳ chargement**. Détails et recommandation par palier :
**[docs/LLM_BACKENDS.md](LLM_BACKENDS.md)** ; validation E2E : **[docs/archive/LLM_PROFILS_VALIDATION.md](archive/LLM_PROFILS_VALIDATION.md)**.

### Sélection automatique du palier llama.cpp selon la VRAM

Pour le backend **llama.cpp**, install.sh **détecte les GPU** (`nvidia-smi`) et **recommande le plus grand palier réellement plaçable** sur la topologie — par **placement réel carte par carte** (module `transcria/gpu/llm_placement.py`), et non sur la simple VRAM totale. Il **télécharge le GGUF** correspondant (client `hf`, repli `huggingface-cli` ; **automatique en non-interactif**) puis **bascule** dessus automatiquement. On peut choisir un autre palier, et le répertoire de téléchargement (défaut `~/models`) est demandé.

| Seuil¹ | Palier | Modèle (validé en Phase A/B) | Repo HF | Contexte |
|---|---|---|---|---|
| < 8 Go | — | *transcription brute* (pas de LLM de correction/résumé) | — | — |
| ≥ 8 Go | 8 | Qwen3.5-4B **Q5_K_M** ² | `unsloth/Qwen3.5-4B-GGUF` | 128K |
| ≥ 12 Go | 12 | Qwen3.5-9B **Q5_K_M** | `unsloth/Qwen3.5-9B-GGUF` | 192K |
| ≥ 16 Go | 16 | Qwen3.5-9B Q6_K | `unsloth/Qwen3.5-9B-GGUF` | 256K |
| ≥ 24 Go | 24 | Qwen3.6-35B-A3B **UD-IQ4_NL_XL** | `unsloth/Qwen3.6-35B-A3B-GGUF` | 256K |
| ≥ 32 Go | 32 | Qwen3.8-27B **UD-Q5_K_M** | `unsloth/Qwen3.8-27B-GGUF` | 192K |
| ≥ 48 Go | 48 | Qwen4-35B-A3B **UD-Q6_K_XL** ³ | `unsloth/Qwen4-35B-A3B-GGUF` | 256K |
| ≥ 64 Go | 64 | Qwen4-35B-A3B **UD-Q8_K_XL** ³ | `unsloth/Qwen4-35B-A3B-GGUF` | 256K |

> ¹ La sélection se fait par **placement réel**, pas sur la VRAM totale : un palier **mono-GPU** (8/12/16/24) exige **une** carte ≥ l'empreinte du modèle ; un palier **splité** (32/48/64) exige **N** cartes tenant chacune leur part (+ marge). La somme seule ne suffit pas — *2× 8 Go ≠ palier 16* (le placement retombe au palier **8** mono), et *2× 5090 (64 Go)* donne le palier **48** (profil 2 cartes), pas 64 (profil 3 cartes). Le départage des modèles par palier (lecture humaine, fidélité de correction) est détaillé dans [BENCH_LLM_PALIERS.md](archive/BENCH_LLM_PALIERS.md) ; les paliers 12 et 32 Go sont calés à **192K** pour garder ≥1 Go de VRAM libre (mesuré).
>
> ² **Palier 8 Go (cartes gaming, 2026-08)** : Qwen3.5-4B Q5_K_M — même famille que la référence du palier 12 — mesuré **6 378 Mio à 131 072 de contexte (KV Q8)**, ~1,8 Go de marge sur une carte de 8 Go (le natif 262K déborde : 9 194 Mio). E2E réel (test2.mp3) : **17/17, correction conforme**. Sur ce palier, l'installation express choisit **Kroko (STT CPU)** pour laisser le GPU entier à la LLM. (Candidat LFM2.5-2.6B écarté : VRAM royale mais structure SRT cassée à la correction.)
>
> ³ **Paliers 48/64 Go (Qwen4-35B-A3B, depuis 0.4.8)** : GGUF en **deux parties** (poids + table n-gram de 21,8 Go gardée en RAM système : l'installateur vérifie la RAM) ; llama.cpp ≥ v1.1.1 requis. Les profils Qwen3.6 restent disponibles pour les installations existantes.


**Portabilité des profils** : les scripts `scripts/arbitrage_profiles/<palier>_*.sh` référencent leurs chemins via `${MODELS_DIR:-…}` et `${LLAMA_SERVER:-…}`. install.sh écrit les bons défauts pour votre machine (répertoire des modèles choisi, binaire `llama-server` détecté), puis `scripts/switch_arbitrage_llm.sh <palier>` recopie le profil sur `launch_arbitrage.sh`. **La calibration VRAM par carte** (`gpu.llm_vram_mb` / `llm_gpu_indices` / `llm_vram_mb_per_gpu`) est ensuite écrite par le planner selon le placement **réel** de la machine (`scripts/plan_llm_placement.py … --apply`, round-trip non destructif) — elle remplace les valeurs de banc du `switch`. Pour changer de palier après coup : télécharger le modèle, `scripts/switch_arbitrage_llm.sh <palier>`, puis **re-mesurer** avec `scripts/check_arbitrage_llm.sh` (compare la VRAM réelle par carte au déclaré : dérive, marge critique, débordement ; et **qualifie le binaire `llama-server`** : version réelle ≥ b9630 résolue via l'arbre git — le numéro de `--version` étant non fiable —, résolution des `.so` et build CUDA).

### Modes d'installation

TranscrIA propose **3 topologies de déploiement**.

---

#### 1. Tout-en-un (`role=all`) — défaut

La frontale HTTP et les moteurs GPU tournent sur la même machine.  C'est le mode classique pour un poste isolé ou une charge modérée.

```bash
./install.sh --postgres
```

---

#### 2. Déployer un nœud de ressources GPU **seul**

Installe uniquement le service `inference_service` (Flask) qui expose :
- `/infer/diarize` — diarisation pyannote
- `/infer/voice-embed` — empreintes vocales  
- `/engines/ensure` — lancement à la demande des moteurs STT
- `/capabilities` — inventaire GPU/mémoire/libre

Le nœud n'a **pas** de service web TranscrIA.  Il est contrôlé par une frontale distante via `config.yaml` (`inference.nodes[].url`).

```bash
./install.sh --profile resource-node   # Port 8002, n'installe PAS transcria.service
# Alias historique équivalent :
./install.sh --inference-service
```

> **Particularités du nœud :**
> - N'utilise pas PostgreSQL (pas de base locale)
> - N'installe pas `transcria.service`
> - Les modèles GPU doivent être téléchargés comme sur une install classique
> - La clé `.env` pour la sécurité des endpoints `/infer/*` et `/engines/*` est
>   `TRANSCRIA_INFERENCE_API_KEY`. `install.sh --inference-service` la génère si elle
>   est absente.
> - Le service systemd charge explicitement `.env` via `EnvironmentFile`.
> - `venv/bin/python scripts/doctor.py --profile resource-node` vérifie la clé API
>   et le manifeste `resource_node.engines` (ports, doublons, scripts STT).
> - Lors de la génération initiale de `config.yaml`, `--profile resource-node`
>   ajoute un manifeste `resource_node.engines` pour Cohere et Whisper si des GPU
>   et les scripts `scripts/launch_stt_*.sh` sont détectés. Une config existante
>   n'est pas modifiée automatiquement.
> - Smoke de plan de contrôle, sans chargement GPU :
>   `TRANSCRIA_INFERENCE_API_KEY=... venv/bin/python scripts/smoke_resource_node.py --url http://127.0.0.1:8002 --api-key-env TRANSCRIA_INFERENCE_API_KEY`.

Rotation de la clé API du nœud :

```bash
# Sur le nœud GPU : écrit .env atomiquement, crée .env.bak, n'affiche pas le secret par défaut
venv/bin/python scripts/rotate_resource_node_key.py --print-key
sudo systemctl restart transcria-inference

# Vérification locale du nœud
venv/bin/python scripts/smoke_resource_node.py \
  --url http://127.0.0.1:8002 \
  --api-key-env TRANSCRIA_INFERENCE_API_KEY
```

Reporter ensuite la nouvelle valeur sur la frontale (`TRANSCRIA_INFERENCE_API_KEY`
ou `inference.auth.api_key`) puis redémarrer le service web/scheduler concerné.

---

#### 3. Phase B : Web multi-worker + ordonnanceur unique (séparation des rôles)

Pour encaisser plus de trafic web, on sépare le tier HTTP (`role=web`, N workers gunicorn) de l'ordonnanceur unique (`role=scheduler`, 1 process, GPU). Nécessite PostgreSQL.

```bash
# Installer la frontale (sur machine 1, ou sur la même machine que le scheduler)
./install.sh --profile web --postgres
# installe transcria-migrate.service + transcria-web.service

# Installer l'ordonnanceur (sur machine 2, ou sur la même machine)
./install.sh --profile scheduler --postgres
# installe transcria-migrate.service + transcria-scheduler.service
```

`--profile web` et `--profile scheduler` écrivent aussi `runtime.role` dans
`config.yaml` et `TRANSCRIA_ROLE` dans `.env`. Ils refusent `--no-postgres`, car le
split de production dépend de PostgreSQL pour les verrous, la queue et le stockage
partagé éventuel.

Si la frontale utilise un STT distant (`inference.stt.backends.<backend>.url`),
déclarez aussi le nœud de contrôle (`inference.url` ou `inference.nodes[]`, port
8002 par défaut). C'est ce nœud qui expose `/capabilities` et `/engines/ensure`
pour lancer/réutiliser les moteurs avant les jobs.

`doctor --profile ...` signale aussi les conflits systemd connus. Par exemple, en
profil `web` ou `scheduler`, un `transcria.service` legacy encore actif/activé est
un avertissement : désactivez-le avant de démarrer les services split.

Les profils sont aussi appliqués aux étapes lourdes de l'installateur :
- `web` et `migrate` ne vérifient pas les modèles GPU locaux et ne configurent pas
  opencode / LLM d'arbitrage ; leur vérification d'imports reste centrée sur
  Flask/Gunicorn, SQLAlchemy/Alembic et PostgreSQL ;
- `resource-node` vérifie les modèles GPU utiles au nœud, mais ne configure pas
  opencode / LLM d'arbitrage ; sa vérification d'imports couvre Flask/Gunicorn,
  torch et la pile audio/diarisation ;
- `all-in-one` et `scheduler` gardent le chemin complet, car ils peuvent exécuter
  les phases LLM localement, et conservent donc les contrôles ASR/LLM complets.

Avant d'appliquer une installation, utilisez `--plan` (`--dry-run` est un alias) :
le script affiche le profil, les services systemd prévus, PostgreSQL, les étapes
modèles/LLM et le profil doctor, puis sort sans effet de bord.

> ⚠️ **Fichiers de jobs (deux machines)** : la frontale et l'ordonnanceur doivent voir les
> **mêmes fichiers** (`storage.jobs_dir`) — audio uploadé, contexte, SRT, livrables. Sur
> deux machines **sans montage partagé**, configurez `storage.shared_backend: pg` des deux
> côtés : les fichiers sont alors **répliqués via PostgreSQL** (aucun NFS à opérer,
> intégrité sha256, purge automatique de l'audio en fin de traitement). Sur une seule
> machine (ou avec un NFS existant), gardez le défaut `fs`. Détails et garanties :
> [`STOCKAGE_PARTAGE_JOBS.md`](STOCKAGE_PARTAGE_JOBS.md). `transcria doctor` signale une
> topologie split sans backend adapté.

Voir §11 pour les unités systemd dédiées (`transcria-web.service`, `transcria-scheduler.service`).

---

## 3. Installation du système

### Ubuntu 22.04/24.04

```bash
# Pilotes NVIDIA
sudo apt update
sudo apt install -y nvidia-driver-535 cuda-toolkit-12-4
sudo reboot

# Après redémarrage, vérifier
nvidia-smi

# Outils système (python3-venv : module venv/ensurepip requis pour créer le venv)
sudo apt install -y python3-venv ffmpeg curl lsof build-essential git

# PostgreSQL — choix principal hors développement local
sudo apt install -y postgresql && sudo systemctl enable --now postgresql
```

### Vérifier ffmpeg

```bash
ffmpeg -version
ffprobe -version
```

---

## 4. Environnement Python (venv)

TranscrIA utilise un **virtualenv Python** (`venv/`) pour isoler toutes les dépendances, y compris PyTorch avec CUDA et pyannote. C'est la méthode recommandée — simple, reproductible, sans conflit système.

### Pourquoi un venv et pas conda ?

- Le venv est dans le répertoire du projet (`venv/`), pas besoin de conda ou de configurer le PATH
- Il contient **tout** ce qu'il faut : PyTorch CUDA, transformers, pyannote, accelerate, librosa, Flask...
- Pas de risque de conflit avec d'autres projets ou de Python système cassé
- Les scripts de lancement (`start.sh`, tests, app.py) utilisent `venv/bin/python` directement

### Prérequis

- Python 3.11+ installé sur le système (`python3 --version`)
- Module venv / `ensurepip` (`apt install python3-venv`) — sur Debian/Ubuntu c'est un paquet séparé de `python3` ; sans lui `python3 -m venv venv` échoue avec « ensurepip is not available »
- pip à jour (`pip install --upgrade pip`)
- CUDA Toolkit 12.x installé (`nvidia-smi` doit afficher la version CUDA)
- ffmpeg installé (`apt install ffmpeg`)

### Créer le venv et installer les dépendances

```bash
cd /chemin/vers/transcria

# Créer le venv
python3 -m venv venv

# Activer le venv
source venv/bin/activate

# Mettre pip à jour
pip install --upgrade pip

# Installer PyTorch avec CUDA (ADAPTER la version CUDA à votre driver)
# Vérifiez votre version CUDA : nvidia-smi | grep "CUDA Version"
# Pour CUDA 12.6 :
pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu126
# Pour CUDA 12.4 :
# pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu124

# Installer les dépendances du projet
pip install -r requirements.txt

# Installer accelerate (requis par Cohere ASR pour device_map)
pip install accelerate

# Installer les dépendances de développement (tests)
pip install -r requirements-dev.txt

# Générer une première config préremplie
python scripts/bootstrap_config.py --output config.yaml
```

### Contenu du venv — ce qui est installé

Le venv contient **tous les composants nécessaires** au pipeline complet :

| Composant | Package | Rôle |
|---|---|---|
| ASR | `torch`, `transformers`, `accelerate`, `faster-whisper` | Cohere Transcribe + Whisper large-v3 qualité/fallback |
| Diarisation | `pyannote.audio`, `speechbrain` | Détection de locuteurs pyannote (~2 Go VRAM) — backend par défaut |
| Diarisation alt. | `nemo_toolkit[asr]` | Diarisation Sortformer NVIDIA (~3.5 Go VRAM) — optionnel |
| Audio | `librosa`, `soundfile`, `torchaudio`, `demucs` | Chargement/conversion audio, séparation de sources + alignement CTC optionnel |
| LLM | `opencode` (CLI externe) | LLM d'arbitrage résumé/correction via backend OpenAI-compatible |
| Web | `flask`, `flask-login`, `flask-sqlalchemy` | Serveur web + auth |
| Config | `pyyaml` | Lecture config.yaml |
| Qualité | `numpy`, `scikit-learn` (via pyannote) | Rapport qualité |

### Vérifier l'installation

```bash
source venv/bin/activate

# Vérifier PyTorch + CUDA
python -c "import torch; print(f'PyTorch {torch.__version__}, CUDA {torch.version.cuda}, GPUs: {torch.cuda.device_count()}')"
# Attendu : PyTorch avec CUDA disponible et le nombre de GPUs attendu

# Vérifier tous les composants du pipeline
python -c "
from transcria.stt.cohere_transcriber import CohereTranscriber
from transcria.stt.diarizer_factory import create_diarizer, list_available_backends
from transcria.stt.whisper_transcriber import WhisperTranscriber

t = CohereTranscriber()
print(f'Cohere ASR disponible : {t.available}')
print(f'Cohere device          : {t.device}')

w = WhisperTranscriber(model_size='large-v3')
print(f'Whisper disponible    : {w.available}')

ds = create_diarizer({}, device='cpu')
print(f'Pyannote disponible    : {ds.available}')
print(f'Backends diarisation  : {list_available_backends()}')

import flask, transformers, pyannote.audio
print(f'Flask {flask.__version__}')
print(f'Transformers {transformers.__version__}')
print(f'pyannote.audio {pyannote.audio.__version__}')
"
# Attendu :
# Cohere ASR disponible : True
# Cohere device          : cuda:0
# Whisper disponible     : True
# Pyannote disponible    : True
# Backends diarisation  : ['pyannote', 'sortformer']
# Flask 3.x
# Transformers 4.x ou 5.x
# pyannote.audio 4.x
```

Une fois `config.yaml` rempli (étape suivante), lancez aussi le préflight
**`transcria doctor`** — il valide la config, le schéma de base, le script/serveur
LLM, opencode et les dossiers de travail sans toucher au GPU (voir [§12 Dépannage](#12-dépannage)) :

```bash
venv/bin/python scripts/doctor.py
venv/bin/python scripts/doctor.py --profile all-in-one
venv/bin/python scripts/doctor.py --profile web
venv/bin/python scripts/doctor.py --profile scheduler
venv/bin/python scripts/doctor.py --profile resource-node
```

### Pièges connus lors de l'installation

#### 1. `ModuleNotFoundError: No module named 'transformers'`

Vous n'êtes pas dans le venv. Toujours activer avant de lancer :
```bash
source venv/bin/activate
```
Ou utiliser le binaire directement :
```bash
venv/bin/python app.py
venv/bin/python -m pytest tests/ -q
```

#### 2. `Using a device_map requires accelerate`

Le package `accelerate` est nécessaire pour que Cohere ASR utilise `device_map`. Sans lui, le modèle ne se charge pas sur GPU :
```bash
pip install accelerate
```

#### 3. `ValueError: Unable to compare versions for numpy`

Si vous avez un `numpy-*.dist-info` corrompu (fichiers METADATA vides) dans votre venv :
```bash
# Trouver et supprimer les dist-info corrompus
find venv/lib/python*/site-packages/ -name "numpy-*.dist-info" -exec ls -la {}/METADATA \;
# Si METADATA fait 0 octets, supprimer le dist-info en question
rm -rf venv/lib/python*/site-packages/numpy-2.2.5.dist-info  # si corrompu
pip install --force-reinstall numpy
```

#### 4. torchcodec / FFmpeg

Torchaudio peut afficher des warnings `torchcodec is not installed correctly` — c'est non bloquant, il utilise soundfile/librosa en fallback. Pour corriger complètement :
```bash
sudo apt install ffmpeg libavutil-dev libavcodec-dev libavformat-dev libswresample-dev
```

#### 5. Ne PAS utiliser le Python système

Le Python système (`/usr/bin/python3`) n'a pas les dépendances CUDA. **Toujours** utiliser le venv :
```bash
# BON
source venv/bin/activate
python app.py

# OU directement
venv/bin/python app.py

# MAUVAIS — il manque torch, pyannote, etc.
python app.py
```

---

## 5. Installation de TranscrIA

### Cloner le dépôt

```bash
git clone https://github.com/Martossien/transcria.git
cd transcria
```

### Installer les dépendances Python

```bash
# Activer le venv
source venv/bin/activate

# Si le venv n'existe pas encore, le créer (voir section 3)
# pip install -r requirements.txt
# pip install accelerate
```

| Package | Version requise | Notes |
|---|---|---|
| `torch` | >=2.1, <3.0 | Installer via `--index-url` avec CUDA (voir section 3) |
| `torchaudio` | >=2.1, <3.0 | Installer avec PyTorch (même version) |
| `transformers` | >=4.40 | Cohere ASR + pyannote |
| `accelerate` | >=0.24 | Requis pour device_map dans Cohere ASR |
| `faster-whisper` | >=1.2, <2.0 | Whisper large-v3, VAD Silero, timestamps mot-à-mot |
| `pyannote.audio` | >=4.0, <5.0 | Diarisation (nécessite HF_TOKEN, voir section 5) |
| `numpy` | >=1.26, <3.0 | Compatible pyannote 4.x et torch 2.x |
| `librosa` | >=0.10, <0.12 | Traitement audio |
| `soundfile` | >=0.12, <1.0 | Lecture/écriture WAV |
| `demucs` | >=4.0, <5.0 | Séparation de sources vocales optionnelle |
| `flask` | >=3.0, <4.0 | Serveur web |
| `flask-login` | >=0.6, <1.0 | Authentification |
| `flask-sqlalchemy` | >=3.1, <4.0 | ORM |
| `sqlalchemy` | >=2.0, <3.0 | Moteur DB |
| `werkzeug` | >=3.0, <4.0 | Utilitaires WSGI |
| `pyyaml` | >=6.0, <7.0 | Configuration YAML |
| `requests` | >=2.31, <3.0 | Appels HTTP |

> **Important** : PyTorch doit être installé **avec CUDA** (voir section 3). L'installation pip classique installe la version CPU-only par défaut. Utilisez toujours `--index-url https://download.pytorch.org/whl/cu12X`.

### Installer opencode CLI (moteur LLM)

opencode est l'orchestrateur qui pilote la LLM d'arbitrage pour le résumé et la correction SRT. La configuration ci-dessous utilise Qwen comme exemple historique local ; vous pouvez utiliser un autre modèle si le provider expose une API compatible et si `workflow.*.model_id` est aligné.

```bash
# Installer opencode (ligne v2, recommandée) via l'installateur officiel (gère arch, libc musl,
# variante AVX2, extraction et PATH) — installe dans $HOME/.opencode/bin/opencode
curl -fsSL https://opencode.ai/v2/install | bash

# Vérifier
$HOME/.opencode/bin/opencode --version
```

> **Pourquoi la v2 ?** Avec un fournisseur cloud, la ligne v1 (`opencode.ai/install`) refuse le flux
> d'appels d'outil de certains modèles non natifs du fournisseur (vécu : GLM servi par Mistral) — à
> chaque appel. La v2 le lit. `install.sh` épingle désormais la v2 pour sa copie privée ; un opencode
> déjà présent n'est jamais écrasé (une v1 trouvée est avertie), et l'écran « LLM d'arbitrage »
> propose « Installer opencode v2 » + « Tester la LLM maintenant ».

> opencode peut aussi être installé autrement (`npm i -g opencode-ai`, `bun add -g opencode-ai`,
> `brew install anomalyco/tap/opencode`, `paru -S opencode`). Voir <https://opencode.ai/download>.
> **Deux lignes coexistent depuis 2026-09** : la v1 (`opencode-ai`) et la v2 (`@opencode/cli`,
> `curl -fsSL https://opencode.ai/v2/install | bash`), sous le même nom de binaire et non
> installables côte à côte. TranscrIA s'adapte à celle qu'il trouve (`opencode --version` lu à
> chaque lancement : la v2 est appelée en `--standalone`, sans `--dir`) ; le doctor affiche la
> ligne détectée. Sa propre copie, installée seulement en l'absence de tout opencode, reste une
> v1 épinglée.
> `install.sh` et `scripts/setup_opencode.py` cherchent le binaire dans PATH, `~/.opencode/bin`,
> les emplacements npm-global et brew — quel que soit le mode d'install. Si introuvable,
> renseignez `workflow.arbitration_llm.opencode_bin` dans `config.yaml`.
>
> ⚠️ Ne téléchargez plus un binaire « nu » depuis les *releases* GitHub : l'asset est désormais
> une archive versionnée par cible (`opencode-linux-x64.tar.gz`, variantes `-musl` / `-baseline`),
> un lien direct vers `opencode-linux-x64` renvoie 404.

Configurer le provider `local` dans `$HOME/.config/opencode/opencode.json`. **Méthode
recommandée** (idempotente, ne casse pas une config existante, format correct garanti) :

```bash
# Lit l'URL/le modèle depuis config.yaml ; --base-url pour pointer ailleurs (ex. nœud distant)
venv/bin/python scripts/setup_opencode.py
# Topologie distribuée : la LLM est sur le nœud → pointer vers lui :
venv/bin/python scripts/setup_opencode.py --base-url http://NODE_IP:8080/v1
```

> Sans le provider `local`, opencode ne résout pas `local/<model>` et le résumé/
> correction échouent **silencieusement** (`summary.md` garde le placeholder).
>
> `scripts/setup_opencode.py` écrit AUSSI une politique de permission `external_directory`
> déterministe (`allow` sur l'arbre de travail des agents, `deny` ailleurs). En mode **headless**
> (`opencode run`), toute permission qui se résout en `ask` SUSPEND le run (personne pour
> répondre) : un agent qui explore son scratch via `glob`/`grep` déclencherait sinon le défaut
> `external_directory: ask` → sortie jamais écrite. **Si vous écrivez `opencode.json` à la main**,
> ajoutez ce bloc `permission` (préférez `setup_opencode.py`, qui le pose pour vous) — en
> gardant l'ordre des clés : opencode applique la **dernière** règle qui correspond, donc le
> `"*": "deny"` s'écrit avant l'`allow` de l'arbre de travail.

Pour référence, le fichier produit (équivalent à une écriture manuelle dans
`$HOME/.config/opencode/opencode.json`) :

```bash
mkdir -p $HOME/.config/opencode
```

```json
{
  "$schema": "https://opencode.ai/config.json",
  "share": "manual",
  "provider": {
    "local": {
      "npm": "@ai-sdk/openai-compatible",
      "name": "Qwen 3.6 35B Arbitrage llama.cpp (Local)",
      "options": {
        "baseURL": "http://127.0.0.1:8080/v1",
        "apiKey": "dummy-key",
        "timeout": 9999999
      },
      "models": {
        "arbitrage": {
          "name": "LLM d'arbitrage (local, alias générique)",
          "limit": {
            "context": 262144,
            "output": 81920
          }
        }
      }
    }
  },
  "permission": {
    "edit": { "*": "allow" },
    "bash": "allow",
    "read": "allow",
    "write": "allow",
    "glob": "allow",
    "grep": "allow"
  }
}
```

> **Points clés** :
> - `baseURL` doit correspondre à `services.arbitrage_llm_port` dans `config.yaml` (défaut 8080)
> - `npm: "@ai-sdk/openai-compatible"` est requis — c'est le driver OpenAI-compatible d'opencode
> - `timeout: 9999999` évite les timeouts sur les longues générations
> - `limit.context: 263144` correspond au `--ctx-size` de llama-server
> - `limit.output: 81920` correspond au `--n-predict` de llama-server
> - Les permissions `allow` sont nécessaires pour que l'agent puisse lire/écrire les fichiers SRT et contexte

Le chemin du binaire est configurable via `config.yaml` (`workflow.arbitration_llm.opencode_bin`) ou la variable d'environnement `TRANSCRIA_OPENCODE_BIN`. Si `opencode` est dans le PATH (ex: `$HOME/.opencode/bin/opencode`), il sera trouvé automatiquement.

---

## 6. Modèles IA

### Cohere Transcribe (ASR, modèle 2B Fast-Conformer)

Télécharger le modèle (~6 Go) :

```bash
# Depuis la racine du projet
mkdir -p models/cohere-asr

# Depuis HuggingFace (nécessite accès au modèle CohereLabs)
hf download CohereLabs/cohere-transcribe-03-2026 \
    --local-dir models/cohere-asr/cohere-transcribe-03-2026
```

Source : [huggingface.co/CohereLabs/cohere-transcribe-03-2026](https://huggingface.co/CohereLabs/cohere-transcribe-03-2026)

Le chemin dans `config.yaml` doit correspondre :
```yaml
models:
  cohere_model_path: "./models/cohere-asr/cohere-transcribe-03-2026"
```

> **Note** : L'application force `HF_HUB_OFFLINE=1` au démarrage. Les modèles doivent être pré-téléchargés.

### pyannote (diarisation, version 4.x)

```bash
# Nécessite un token HuggingFace (https://huggingface.co/settings/tokens)
export HF_TOKEN=votre_token_huggingface

# Accepter les conditions d'utilisation avant de télécharger :
# https://huggingface.co/pyannote/speaker-diarization-community-1

# Pré-télécharger le modèle (~2 Go) :
python -c "
from pyannote.audio import Pipeline
Pipeline.from_pretrained('pyannote/speaker-diarization-community-1', use_auth_token='$HF_TOKEN')
print('Modèle pyannote téléchargé')
"
```

Source : [huggingface.co/pyannote/speaker-diarization-community-1](https://huggingface.co/pyannote/speaker-diarization-community-1)

> **Note** : pyannote.audio **4.x** est requis (version majeure avec breaking changes par rapport à 3.x). Vous devez accepter les conditions d'utilisation sur la page HuggingFace avant de pouvoir télécharger le modèle.

### LLM locale d'arbitrage (résumé/correction, llama.cpp par défaut)

Le modèle local d'arbitrage est servi par **llama.cpp** (llama-server) via le script d'arbitrage fourni. D'autres backends OpenAI-compatibles sont possibles si la config pointe vers le bon port et les bons scripts.
Les références Qwen ci-dessous correspondent au modèle d'exemple historique du dépôt ; elles ne sont pas une obligation applicative. Les noms `qwen_*` restants sont des compatibilités anciennes versions.

Pré-requis :
- **llama.cpp** compilé avec support CUDA (binaire `llama-server`)
- Modèle GGUF local configuré via un wrapper généré dans `scripts/generated/`
- L'API doit être exposée sur `services.arbitrage_llm_port` (défaut 8080 dans `config.yaml`)

#### Installer llama.cpp

```bash
# Compiler avec support CUDA
git clone https://github.com/ggerganov/llama.cpp.git
cd llama.cpp
mkdir build && cd build
cmake .. -DGGML_CUDA=ON -DCMAKE_BUILD_TYPE=Release
cmake --build . --config Release -j$(nproc)
# Le binaire llama-server sera dans build/bin/
```

Source : [github.com/ggerganov/llama.cpp](https://github.com/ggerganov/llama.cpp)

#### Télécharger le modèle Qwen

```bash
# Depuis la racine du projet
mkdir -p models/qwen3-35b-arbitrage/UD-Q8_K_XL

# Depuis HuggingFace (bartowski — quantification UD-Q8_K_XL)
hf download bartowski/Qwen3.6-35B-A3B-GGUF \
    UD-Q8_K_XL/Qwen3.6-35B-A3B-UD-Q8_K_XL.gguf \
    --local-dir models/qwen3-35b-arbitrage
```

Source : [huggingface.co/bartowski/Qwen3.6-35B-A3B-GGUF](https://huggingface.co/bartowski/Qwen3.6-35B-A3B-GGUF)

> **Note** : D'autres quantifications GGUF sont disponibles sur cette page (Q4_K_M, Q5_K_M, etc.). La variante UD-Q8_K_XL offre la meilleure qualité mais nécessite ~48 Go de VRAM sur 2 GPUs.

#### Scripts d'arbitrage (fournis dans le dépôt)

TranscrIA incluye des scripts prêts à l'emploi dans le répertoire `scripts/` :

| Script | Description |
|---|---|
| `scripts/launch_arbitrage.sh` | Exemple historique machine mainteneur, conservé comme compatibilité |
| `scripts/switch_arbitrage_llm.sh` | Génère `scripts/generated/launch_arbitrage.local.sh` et met `services.arbitrage_script` à jour |
| `scripts/stop_llm_backend.sh` | Arrêt générique par port, PID file ou pattern explicite |
| `scripts/stop_arbitrage_llm.sh` | Wrapper configuré pour la LLM d'arbitrage |
| `scripts/stop_qwen.sh` | Wrapper de compatibilité ancienne version vers `stop_arbitrage_llm.sh` |
| `scripts/stop_qwen_vllm.sh` | Wrapper legacy pour un ancien déploiement vLLM spécifique |

> **`launch_arbitrage.sh` est un EXEMPLE, pas un script générique.** Le fichier livré
> est celui du mainteneur : chemins (`llama-server`, modèle GGUF), `CUDA_HOME`, et
> tuning matériel (`--threads 44`, `--tensor-split 1,1,1` pour 3 GPUs…) sont **figés
> pour sa machine**. Ne l'éditez pas comme configuration locale durable : il est
> versionné et peut changer lors d'une mise à jour.
>
> Utilisez `scripts/switch_arbitrage_llm.sh <palier>` ou écrivez votre propre script
> local non versionné, puis pointez `services.arbitrage_script` dessus. **Seul compte
> le CONTRAT** : exposer une API
> **OpenAI-compatible** sur `services.arbitrage_llm_port` (défaut 8080), servant un
> modèle dont l'alias = `services.arbitrage_api_model_id`. Le backend peut être
> llama.cpp, vLLM, SGLang, ik_llama.cpp… (voir « Backends LLM alternatifs » plus bas).

`scripts/switch_arbitrage_llm.sh` ne recopie plus de profil dans `scripts/launch_arbitrage.sh`
et ne modifie plus les profils versionnés. Il génère :

```text
scripts/generated/launch_arbitrage.local.sh
```

Ce wrapper local exporte les défauts détectés (`MODELS_DIR`, `LLAMA_SERVER`,
`ARBITRAGE_GPU`), appelle le profil versionné correspondant dans
`scripts/arbitrage_profiles/`, met à jour `services.arbitrage_script`, puis calibre
`gpu.llm_vram_mb`, `gpu.llm_gpu_indices` et `gpu.llm_vram_mb_per_gpu`.

Exemple :

```bash
MODELS_DIR=/srv/models \
LLAMA_SERVER=/opt/llama.cpp/build/bin/llama-server \
./scripts/switch_arbitrage_llm.sh 48gb
```

Le script d'exemple historique lance llama-server avec des paramètres optimisés :
contexte 263K, tensor-split 1,1,1 (3 GPUs), flash-attn, cache q8_0, numactl.
**Options à revoir dans un profil ou script local pour votre machine :**
> - `--threads` / `--threads-batch` : nombre de cœurs CPU (actuellement 44/88)
> - `--tensor-split 1,1,1` : répartition entre GPUs (actuellement 33/33/33 pour 3 GPUs identiques ; mettre `1` pour 1 seul GPU)
> - `--n-gpu-layers all` : conserver `all` pour charger tout le modèle sur GPU, ou un nombre entier si VRAM limitée
> - `--ctx-size` : taille du contexte (263144 = max du modèle, réduire si VRAM limitée)
> - `--numa distribute` / `numactl` : retirer si votre serveur n'a pas d'architecture NUMA
> - `--split-mode layer` : mode de répartition multi-GPU (`layer` ou `row`)
> - `CUDA_HOME` : chemin du toolkit CUDA (actuellement `/usr/local/cuda`)

Configuration dans `config.yaml` :
```yaml
services:
  arbitrage_script: "/chemin/absolu/transcria/scripts/generated/launch_arbitrage.local.sh"
  stop_script: "./scripts/stop_arbitrage_llm.sh"
  arbitrage_llm_port: 8080
  llm_cleanup_ports:
    - 8000
```

#### Backends LLM alternatifs

TranscrIA attend une API OpenAI-compatible. Le backend peut être llama.cpp, SGLang, vLLM, ik_llama.cpp ou autre. Adaptez `arbitrage_script`, `stop_script`, `arbitrage_llm_port` et `llm_cleanup_ports` au backend réellement utilisé.

### LLM d'arbitrage chez un fournisseur cloud (opt-in)

Alternative à la LLM locale : le résumé, la correction, la relecture finale et l'affinage sont
confiés à un fournisseur d'inférence que **l'administrateur a choisi, contracté et surveille**.
TranscrIA est un **passe-plat** : il transmet les prompts et reçoit les réponses (plan et
décisions : [LLM_CLOUD.md](LLM_CLOUD.md)). Ce mode est **désactivé par défaut** et ne s'active
jamais seul.

**Ce qui part chez le fournisseur** : la transcription intégrale, le brief d'invitation, le texte
extrait des documents joints, le lexique filtré, les noms et fonctions des participants et le
contexte de la réunion. **Ne part jamais** : l'audio et les empreintes vocales. Le STT, la
diarisation, les empreintes vocales et la qualification du son restent locaux. Les coûts, la
consommation et la disponibilité du fournisseur relèvent de l'administrateur.

**Mise en place** (à la main, ou par `install.sh --llm-cloud` — voir plus bas) :

1. **La clé d'API, dans `.env` uniquement** (jamais dans `config.yaml`, `opencode.json`, un log
   ou une sauvegarde lisible), valeur entre **guillemets simples** : `start.sh` source ce
   fichier, un `$` ou un espace non protégé altérerait la clé. Une clé mal formée est refusée
   (espaces, retour à la ligne) et le doctor le dit sans jamais afficher la valeur. Variable du
   fournisseur, imposée par la table `transcria/data/llm_providers.yaml` :

   | Fournisseur (id) | Variable de `.env` | URL de base (appels directs) |
   |---|---|---|
   | `mistral` | `MISTRAL_API_KEY` | `https://api.mistral.ai/v1` |
   | `ollama-cloud` | `OLLAMA_API_KEY` | `https://ollama.com/v1` |
   | `openrouter` | `OPENROUTER_API_KEY` | `https://openrouter.ai/api/v1` |
   | `opencode` | `OPENCODE_API_KEY` | `https://opencode.ai/inference/openai/v1` |

   ```bash
   echo "MISTRAL_API_KEY='…'" >> .env && chmod 600 .env
   ```

2. **`config.yaml`** — les **deux** `model_id` doivent être identiques et s'écrire
   `<fournisseur>/<modèle>` (identifiants du catalogue opencode ; un mélange local/cloud est
   refusé par la validation) :

   ```yaml
   services:
     backend: cloud
   workflow:
     summary_llm:     { enabled: true, model_id: "mistral/mistral-large-4" }
     arbitration_llm: { enabled: true, model_id: "mistral/mistral-large-4" }
     # llm_cloud:
     #   extra_request_fields: { reasoning_effort: none }   # appels directs seulement
   ```

   `extra_request_fields` est fusionné dans le corps des seuls **appels directs** (chat
   d'affinage, arbitrage multi-STT, extraction des champs de type) — ex. `reasoning_effort: none`
   chez Ollama cloud, `zdr: true` chez OpenRouter. **Fournisseur absent de la table** : s'il est
   dans le catalogue models.dev d'opencode (cache `~/.cache/opencode/models.json` du compte de
   service — DeepSeek, NVIDIA, Moonshot… 192 fournisseurs), l'URL et la variable de clé en
   sont dérivées, rien d'autre à configurer (la clé va **dans la variable que models.dev publie**,
   `api_key_env` est refusé), mais TranscrIA ne l'a **pas qualifié** (hébergement, conservation et
   conditions à vérifier par vous-même avant la validation). Sinon (hors catalogue)
   : `api_base` (`workflow.arbitration_llm.api_base`, en `https://`) et `workflow.llm_cloud.api_key_env`
   (nom de la variable portant la clé). Référence des clés : [CONFIG_REFERENCE.md](CONFIG_REFERENCE.md).

3. **Redémarrer le service** : la bascule local ↔ cloud est capturée au démarrage (en split,
   l'ordonnanceur est un autre process : le redémarrer aussi). La clé doit être présente sur le
   **worker** (rôle `scheduler`/`all`) ; le rôle `web` n'a besoin que de la base.

4. **Valider dans Administration → LLM cloud** (`/admin/llm-cloud`, permission de configuration).
   L'écran affiche le fournisseur, le modèle, l'hébergement et les faits de la table (vérifiés à
   une date, à confirmer sur les conditions du fournisseur) et le périmètre exact de ce qui part.
   **Tant que l'administrateur n'a pas validé, tous les traitements LLM sont refusés** (message
   qui guide) ; si le texte d'information change dans une version ultérieure, la validation
   devient **caduque** et doit être refaite. Une case, décochée par défaut, autorise aussi les
   réunions captées par connecteurs et bots (personne ne peut être averti à ce moment-là). La
   validation est inscrite en base et auditée.

**Gouvernance** : un **bandeau permanent** (accueil, upload, wizard, page résultat) rappelle à
tous que cette instance confie les transcriptions au fournisseur ; la case « LLM cloud interdite »
d'un groupe (Administration → Groupes) l'interdit à tous ses membres (refus à la soumission **et**
au worker) ; chaque job garde sa **provenance** dans `metadata/llm_provenance.json` (fournisseur,
modèle, phases confiées), rappelée au pied de page du DOCX.

**Comportement** : aucune VRAM réservée, aucun lancement ni arrêt local, verrou LLM sans effet,
chien de garde d'inactivité d'opencode désactivé (seul le plafond absolu de 7200 s s'applique).
Une panne du fournisseur ou une clé révoquée donne **une reprise automatique** puis un **échec
explicite et relançable** (jamais une attente VRAM). Les bascules Ollama/GGUF de la page Modèles
sont refusées en cloud. `share: disabled` est posé dans `opencode.json` : une session d'agent ne
part jamais vers le service en ligne d'opencode.

**Vérifier** : `venv/bin/python scripts/doctor.py` — le check « LLM d'arbitrage cloud » contrôle
le fournisseur et les deux `model_id`, la présence et la forme de la clé (la variable est
nommée, jamais la valeur), `opencode.json`, l'absence d'identifiant stocké qui primerait, la
présence du modèle dans le catalogue d'opencode puis chez le fournisseur (`GET /models`, seul
appel réseau du doctor) et une validation non caduque. Ce que cette sonde **prouve** est
**mesuré** à chaque passage (un second appel sans clé) : si la liste exige la clé (Mistral), un
succès vaut « clé acceptée » ; si elle est **publique** (Ollama cloud, OpenRouter), le doctor
écrit « clé présente mais NON vérifiée » (la clé n'est contrôlée qu'à l'inférence : `--llm-smoke`) ;
sans liste (fournisseur d'opencode), rien n'est vérifiable avant le premier appel. Un fournisseur
du catalogue opencode est rappelé « NON qualifié ». Les checks de la LLM locale (script,
placement, GPU) sont « sans objet ». `--llm-smoke` y est un **appel payant**, annoncé avant le
lancement.

**Palier zéro GPU** : LLM cloud + STT CPU (Kroko) + diarisation Nemotron 3 sur CPU
(`audiocpp_cli` précompilé) = installation complète sans carte graphique ; l'accueil admin ne
signale alors aucun manque de GPU. Limites : le STT CPU est plus lent et moins précis que
Cohere/Whisper sur GPU, aucune LLM locale n'existe en secours, et au-delà de 8 locuteurs la
diarisation retombe sur pyannote (jeton HF requis).

**`install.sh --llm-cloud`** (opt-in, jamais par défaut) : phase `llm-cloud` de l'installateur
(`python -m transcria.installer.cli llm-cloud`) qui retrouve les fournisseurs déjà connectés à
opencode sous le compte du service, écrit la variable dans `.env` (0600, valeur entre
guillemets simples, **jamais affichée**), règle les deux `model_id` et `services.backend:
cloud`. Elle **n'écrit pas la validation** (étape 4 ci-dessus, par un administrateur connecté).
Options exactes : voir l'aide de la commande (`install.sh --help`). En non interactif,
`--llm-cloud-provider <id> --llm-cloud-model <modèle>` sont requis et la clé passe par
`--llm-cloud-key-env VAR` (nom d'une variable exportée, jamais la clé en argument) ; **`sudo`
retire cette variable de l'environnement** : `sudo --preserve-env=VAR ./install.sh …`. Un
fournisseur du **catalogue opencode** se demande explicitement (`--llm-cloud-provider <id>` ; en
interactif il est listé « catalogue opencode, non qualifié » s'il a une clé dans opencode) et
n'est jamais choisi en silence ; `--llm-cloud-key-env` doit alors être la variable publiée par
models.dev. Un fournisseur **hors table et hors catalogue** (OpenAI-compatible,
`https://` non local) ne passe pas par `install.sh` : `venv/bin/python -m transcria.installer.cli llm-cloud --config config.yaml
--env-file .env --user-home <HOME du service> --provider <id> --key-env VAR --model <modèle>
--api-base https://…/v1`.

### Qualification du son (SQUIM / DNSMOS)

La caractérisation acoustique du préflight (`workflow.audio_preflight.{squim,dnsmos,acoustic}`, active par défaut) utilise deux modèles :

- **SQUIM** (STOI/PESQ/SI-SDR) est téléchargé **automatiquement via `torch.hub`** au premier usage (poids torchaudio, CC-BY-4.0). Contrairement aux modèles ASR, ce téléchargement **n'est pas couvert par `HF_HUB_OFFLINE`** : sur une machine **hors-ligne**, lancer une fois le pipeline (ou un import torchaudio SQUIM) sur une machine connectée pour peupler le cache `~/.cache/torch/hub/`, puis recopier ce cache. Sinon, désactiver `workflow.audio_preflight.squim`.
- **DNSMOS** (SIG/BAK/OVRL) est **embarqué dans le dépôt** (`transcria/audio/models/dnsmos_sig_bak_ovr.onnx`, ONNX, CC-BY-4.0) : aucun téléchargement, fonctionne hors-ligne. Nécessite `onnxruntime` (dans `requirements.txt`).

Attribution des poids : voir `THIRD_PARTY_NOTICES.md`.

### Réseau d'entreprise : proxy et modèles

Sur un réseau d'entreprise, la sortie internet directe est souvent **bloquée ou —
pire — silencieusement absorbée** (la connexion s'établit puis ne reçoit jamais
rien). Tout téléchargement de modèle tenté au runtime échoue alors… ou **pend
indéfiniment** et fige le job. Trois règles :

**1. Déclarer le proxy dans `.env`** — pas seulement dans le shell. Le service
systemd n'hérite **pas** de l'environnement du shell ; `.env` est lu à la fois par
systemd (`EnvironmentFile`) et par le mode dev (`python-dotenv`) :

```bash
# .env
http_proxy=http://proxy.exemple.interne:3128
https_proxy=http://proxy.exemple.interne:3128
# IMPORTANT : exclure le trafic local/interne (LLM port 8080, PostgreSQL,
# nœuds de ressources inference.nodes…) sinon il passerait par le proxy.
no_proxy=127.0.0.1,localhost
```

`install.sh` détecte un proxy présent dans l'environnement de l'installeur et
propose de le persister dans `.env` automatiquement.

**2. Pré-télécharger les modèles** depuis une session qui a le réseau (proxy
exporté), plutôt que de compter sur le téléchargement au premier job :

| Modèle | Cache | Commande |
|---|---|---|
| Cohere ASR / Granite / Parakeet / Sortformer | `$HF_HOME/hub` | `hf download <model_id>` |
| Voxtral Mini 3B (Apache-2.0, non-gated) | `$HF_HOME/hub` (ou `models/voxtral-mini-3b-2507/`) | `hf download mistralai/Voxtral-Mini-3B-2507` — aussi téléchargeable depuis la page « Modèles » de l'UI |
| Kroko-ASR (CC-BY-SA community, non-gated) — **backend CPU, aucun GPU requis** | `$HF_HOME/hub` (ou `models/kroko/`) | `hf download Banafo/Kroko-ASR` (les 10 langues, ~3,2 Go) — aussi téléchargeable depuis la page « Modèles » ; à défaut, le fichier de la langue du job (~155 Mo) est récupéré à la demande |
| Qwen3-ASR-1.7B (Apache-2.0) — runtime servi audio.cpp | `runtimes/audiocpp/src/models/` | `venv/bin/python -m transcria.installer.cli audiocpp --with-model` (build épinglé + modèle) — aussi via la page « Modèles » |
| Nemotron 3.5 ASR GGUF (NVIDIA OML) — runtime servi parakeet.cpp | `models/parakeet-cpp/` | `venv/bin/python -m transcria.installer.cli parakeetcpp` puis GGUF via la page « Modèles » ou `hf download mudler/parakeet-cpp-gguf nemotron-3.5-asr-streaming-0.6b-f16.gguf --local-dir models/parakeet-cpp` |
| MOSS-Transcribe-Diarize (Apache-2.0, non-gated) — une passe ASR+locuteurs | `$HF_HOME/hub` | `hf download OpenMOSS-Team/MOSS-Transcribe-Diarize` (~3,7 Go) — aussi téléchargeable depuis la page « Modèles » ; nécessite AUSSI le site isolé Transformers 5 : `venv/bin/python -m transcria.installer.cli moss-site --dir ./runtimes/moss_site` |
| pyannote (diarisation + empreintes) | `$HF_HOME/hub` | `hf download pyannote/speaker-diarization-community-1` (HF_TOKEN requis) |
| Whisper (faster-whisper) | `$HF_HOME/hub` | `hf download Systran/faster-whisper-large-v3` |
| SQUIM (préflight) | `~/.cache/torch/hub/torchaudio/models/` | `curl -o ~/.cache/torch/hub/torchaudio/models/squim_objective_dns2020.pth https://download.pytorch.org/torchaudio/models/squim_objective_dns2020.pth` |
| LLM d'arbitrage (GGUF) | chemin du script de lancement | `hf download <repo_gguf>` puis adapter `scripts/launch_arbitrage.sh` |

### Runtimes STT servis (opt-in, 0.3.6)

Deux runtimes C++ peuvent servir le STT avec un cycle de vie géré par TranscrIA
(démarrage à la demande avant les jobs, santé, admission VRAM) :

```bash
venv/bin/python -m transcria.installer.cli audiocpp --with-model   # qwen3asr (port 8021)
venv/bin/python -m transcria.installer.cli parakeetcpp             # nemotron (port 8022)
```

Ou en une fois à l'installation : `./install.sh … --with-stt-runtimes` (opt-in, profils GPU).

Le seul **`audiocpp_cli`** (diarisation Nemotron 3, sans serveur) n'exige pas ce build : la
phase `nemotron-diar` (jouée par défaut par `install.sh`) pose le **précompilé CPU** de la même
release sous `runtimes/audiocpp/prebuilt/` (55 Mo, sha256 vérifié, `installer.cli audiocpp
--prebuilt` pour le binaire seul) ; un build CUDA présent dans `bin/` lui est préféré.

Builds **épinglés** et idempotents (`--force` pour reconstruire), binaires sous
`runtimes/` (`TRANSCRIA_RUNTIMES_DIR`). Configuration complète (backends, manifeste
`resource_node.engines`, démarrage automatique, santé par moteur) :
**`docs/EXTERNAL_STT_RUNTIMES.md`**.

**3. Vérifier avant le premier job** : `venv/bin/python scripts/doctor.py` comporte
un check « Modèles locaux (cache) » qui liste, selon la config active, les modèles
absents du cache local (sans réseau ni GPU). `install.sh` affiche le même état dans
son tableau récapitulatif. Garde-fou runtime : le chargement SQUIM est borné par un
timeout socket — sur un réseau muet il échoue proprement en ~30 s (préflight
poursuivi sans SQUIM) au lieu de pendre.

---

## 7. Configuration

### Fichier config.yaml

```bash
python scripts/bootstrap_config.py --output config.yaml
```

Le bootstrap fusionne `config.example.yaml` avec les chemins et binaires détectés.
`config.example.yaml` reste la référence complète. L'extrait ci-dessous ne montre
que les valeurs généralement modifiées à l'installation ; les sections avancées
(`audio_preflight`, `audio_denoise`, `source_separation`, `transcription_cleanup`,
`pyannote_chunking`, etc.) sont générées avec leurs valeurs par défaut.

```yaml
server:
  host: "0.0.0.0"
  port: 7870
  debug: false

storage:
  jobs_dir: "./jobs"
  database_url: "sqlite:///transcrIA.db"
  # agent_work_dir : optionnel. Scratch de travail des agents LLM opencode, qui DOIT
  # être HORS de l'arbre du dépôt (sinon opencode y charge AGENTS.md ~95 Ko et ancre ses
  # outils sur la racine git → l'agent déraille). Défaut si absent :
  # <tempdir système>/transcria-agent-work (le service tournant en root → sous le tempdir
  # de root). En Docker, pointez un volume dédié, p.ex. /var/lib/transcria/agent-work.
  # Créé automatiquement au premier usage ; nettoyé après chaque phase et à la
  # suppression du job.
  # agent_work_dir: "/var/lib/transcria/agent-work"

auth:
  enabled: true
  first_admin_username: "admin"
  first_admin_password: "VOTRE_MOT_DE_PASSE_ADMIN"

services:
  arbitrage_script: "./scripts/launch_arbitrage.sh"
  stop_script: "./scripts/stop_arbitrage_llm.sh"
  arbitrage_llm_port: 8080
  llm_cleanup_ports:
    - 8000

models:
  stt_backend: "cohere"                     # ou "whisper", "voxtral" (Apache-2.0), "granite", "parakeet", "kroko" (CPU pur, sans GPU), "moss" (une passe ASR+locuteurs), "qwen3asr"/"nemotron" (runtimes servis — cf. docs/EXTERNAL_STT_RUNTIMES.md)
  default_stt_model: "cohere-transcribe-03-2026"
  cohere_model_path: "./models/cohere-asr/cohere-transcribe-03-2026"
  pyannote_model: "pyannote/speaker-diarization-community-1"
whisper:
  model_size: "large-v3"
  word_timestamps: true
  condition_on_previous_text: false
  collapse_repetition_loops: true
  forced_alignment:
    enabled: false
    backend: "torchaudio_ctc"

gpu:
  cohere_vram_mb: 6000                     # VRAM réservée pour Cohere ASR
  pyannote_vram_mb: 2000                   # VRAM réservée pour pyannote
  llm_vram_mb: 60000                       # VRAM réservée pour le LLM
  min_free_vram_mb: 4000                   # VRAM libre minimale à garder

workflow:
  enable_quick_summary: true
  enable_speaker_detection: true
  enable_quality_mode: true
  audio_quality:
    force_quality_backend: true
    degraded_levels: ["degrade"]
  quality_transcription:
    force_stt_backend:
    enabled_for_modes: []
    force_on_degraded_summary: false
  vad:
    enabled_summary: true
    enabled_final: false
    adaptive: true
  speaker_realignment:
    enabled: true
  summary_llm:
    enabled: true
    model_id: "local/votre-modele-llm-ici"
    api_base: "http://127.0.0.1:8080/v1"
    timeout_seconds: 1800
  arbitration_llm:
    enabled: false
    model_id: "local/votre-modele-llm-ici"
    api_base: "http://127.0.0.1:8080/v1"
    timeout_seconds: 7200
    opencode_bin: "opencode"

voice_enrollment:
  enabled: false
  storage_dir: "./voices"
  delete_source_audio_after_embedding: true

security:
  retention_days: 365
  allow_job_delete: true
  max_upload_size_mb: 1024
  allowed_upload_extensions:
    - ".mp3"
    - ".wav"
    - ".m4a"
    - ".mp4"
    - ".flac"
    - ".ogg"
```

### Variables d'environnement

Les variables d'environnement remplacent les valeurs de `config.yaml` pour les chemins systèmes :

| Variable | Description | Défaut |
|---|---|---|
| `TRANSCRIA_CONFIG` | Chemin vers le fichier config.yaml | `config.yaml` |
| `TRANSCRIA_SECRET` | Clé secrète Flask sessions | Aléatoire |
| `TRANSCRIA_PORT` | Port du serveur | `7870` |
| `TRANSCRIA_HOST` | Hôte d'écoute | `0.0.0.0` |
| `TRANSCRIA_DEBUG` | Mode debug | `false` |
| `HF_TOKEN` | Token HuggingFace (pyannote) | — |
| `TRANSCRIA_ARBITRAGE_SCRIPT` | Script de lancement LLM (surcharge config) | Valeur de config |
| `TRANSCRIA_STOP_SCRIPT` | Script d'arrêt LLM (surcharge config) | Valeur de config |
| `TRANSCRIA_OPENCODE_BIN` | Chemin vers opencode | `opencode` (dans le PATH) |

### Base de données (PostgreSQL recommandé en production)

SQLite (`sqlite:///transcrIA.db`, défaut) convient au dev ou à un poste isolé. En
production multi-utilisateurs, utilisez **PostgreSQL** : il encaisse la charge
concurrente (la queue et le service de ressources sollicitent la base en parallèle)
là où SQLite sérialise les écritures.

> **Voie automatique locale (recommandée).** `install.sh` prend tout en charge quand PostgreSQL est sur la même machine :
> ```bash
> ./install.sh --postgres                 # crée le rôle/la base, écrit le DSN, applique alembic
> ./install.sh --postgres --pg-migrate    # + migre les données SQLite existantes
> ```
> Options : `--pg-host/--pg-port/--pg-db/--pg-user/--pg-password` (mot de passe généré si
> omis). Sans `--postgres` ni `--no-postgres`, l'installeur pose la question. PostgreSQL
> doit être installé au préalable (le script l'indique sinon).
> Si `--pg-host` pointe vers un serveur distant, le rôle et la base doivent déjà exister :
> l'installeur vérifie la connexion, écrit le DSN et applique Alembic, mais ne crée pas d'objets
> administratifs sur le serveur distant.
>
> **Comportement intelligent en cas de réinstallation :**
> - Si la base PostgreSQL n'existe pas → création + `alembic upgrade head`
> - Si la base existe avec le schéma mais **vide** → `alembic upgrade head` (ou reconstruction si corrompu)
> - Si la base existe **avec des données** → conservation, aucune migration SQLite proposée
>
> **Migration SQLite partielle.** Si la base SQLite ne contient pas toutes les tables du schéma
> (par exemple, uniquement `users` et `jobs` sans `groups`, `audit_logs`, etc.), le script
> de migration saute les tables manquantes et copie celles qui existent.
>
> **Sécurité.** Le mot de passe est généré aléatoirement (32 caractères) et stocké dans
> `.env` avec `chmod 600`. Le rôle est créé/re-créé de manière idempotente (même nom =
> ALTER ROLE).
>
> **Relance idempotente.** Si la base est **déjà provisionnée et joignable** avec les
> identifiants applicatifs, `install.sh` **saute tout le bootstrap privilégié** (réécriture
> `pg_hba.conf`, création rôle/base) — relancer l'installation ne déclenche donc plus
> d'erreur de permission `pg_hba`. `--pg-existing` reste utile pour forcer ce chemin
> (base distante / conteneur) sans même tenter la détection locale.

**1. Créer le rôle et la base** (PostgreSQL ≥ 13) :

```bash
sudo -u postgres psql <<'SQL'
CREATE ROLE transcria LOGIN PASSWORD 'CHANGEZ_MOI';
CREATE DATABASE transcria OWNER transcria ENCODING 'UTF8' TEMPLATE template0;
SQL
sudo systemctl enable --now postgresql
```

> **`ENCODING 'UTF8' TEMPLATE template0` n'est pas optionnel.** Sans cette clause, la base
> hérite de l'encodage de `template1` — sur un cluster initialisé sans locale (conteneur
> minimal, `initdb` en locale `C`), c'est `SQL_ASCII` : le texte est stocké **sans aucune
> validation d'encodage** et psycopg3 renvoie les colonnes texte en `bytes`. Si la locale du
> cluster est incompatible avec UTF8, ajoutez `LC_COLLATE 'C' LC_CTYPE 'C'` à la commande.
> Voir la section [Encodage de la base](#encodage-de-la-base-utf8-requis) pour migrer une
> base existante au mauvais encodage.

**2. Renseigner le DSN** dans `.env` (le mot de passe reste hors de la config versionnée) :

```bash
# .env
TRANSCRIA_DATABASE_URL=postgresql+psycopg://transcria:CHANGEZ_MOI@127.0.0.1:5432/transcria
```

`TRANSCRIA_DATABASE_URL` est prioritaire sur `storage.database_url` de `config.yaml`.

**3. Créer le schéma** (Alembic) :

```bash
alembic upgrade head          # lancé aussi automatiquement par start.sh à chaque démarrage
```

**4. (Optionnel) Migrer des données SQLite existantes** vers la base PostgreSQL fraîchement créée :

```bash
TRANSCRIA_DATABASE_URL=postgresql+psycopg://transcria:CHANGEZ_MOI@127.0.0.1:5432/transcria \
    python scripts/migrate_sqlite_to_postgres.py --source sqlite:///instance/transcrIA.db
```

Le script copie toutes les tables dans l'ordre des dépendances, préserve les instants
(datetimes en UTC) et réaligne les séquences. La cible doit être vide (`--truncate` sinon).

Le script gère aussi les bases SQLite partielles : si une table n'existe pas en SQLite
(par exemple la base ne contient que `users` et `jobs`), la table est automatiquement
sautée et le reste est copié sans erreur.

> **Limites de la migration SQLite → PostgreSQL.**
> - Les tables inexistantes en SQLite sont ignorées silencieusement (log INFO).
> - Les tables cibles non vides sont ignorées sans `--truncate` (log WARNING).
> - Les BLOBs SQLite sont copiés tels quels dans les colonnes `BYTEA` PostgreSQL.
> - Les vues, triggers et procédures stockées SQLite ne sont pas migrés.
> - La migration inverse (PostgreSQL → SQLite) n'est pas supportée.
> - Un backup automatique du fichier SQLite est créé dans `backups/` avant migration.

> **Évolutions de schéma.** Après modification d'un modèle : `alembic revision --autogenerate -m "…"`,
> relire la migration générée, puis `alembic upgrade head`. Le test `tests/test_alembic_migrations.py`
> garantit que migrations et modèles ne divergent pas.

### Encodage de la base (UTF8 requis)

La base PostgreSQL de TranscrIA doit être en encodage **UTF8**. Une base en `SQL_ASCII`
(héritée d'un `initdb` sans locale — fréquent sur les conteneurs minimaux) stocke les octets
sans validation : aucune protection contre un client mal encodé, fonctions texte serveur
byte-wise (`lower()`, `ILIKE`, tri), et tout client qui ne force pas `client_encoding`
reçoit des `bytes` au lieu de `str` (psycopg3).

Défenses en place dans le projet :

- `install.sh` crée la base avec `ENCODING 'UTF8' TEMPLATE template0` et avertit si une base
  existante a un autre encodage ;
- l'application force `client_encoding=utf8` sur toutes ses connexions et logue un WARNING
  au démarrage si le serveur n'est pas en UTF8 ;
- `scripts/doctor.py` comporte un check « Base de données (encodage) » (WARN, échec en `--strict`) ;
- la suite de tests force `PGCLIENTENCODING=UTF8` (indépendante du cluster hôte).

**Migrer une base existante au mauvais encodage** (quelques minutes, service arrêté) :

```bash
sudo systemctl stop transcria.service

# 1. Dump logique (les données écrites par TranscrIA sont déjà de l'UTF-8 valide)
sudo -u postgres pg_dump --encoding=UTF8 transcria > /tmp/transcria_utf8.sql

# 2. Recréer la base en UTF8 (l'ancienne est conservée sous un autre nom, par sécurité)
sudo -u postgres psql <<'SQL'
ALTER DATABASE transcria RENAME TO transcria_old_encoding;
CREATE DATABASE transcria OWNER transcria ENCODING 'UTF8' TEMPLATE template0;
SQL

# 3. Restaurer — la restauration VALIDE chaque octet : une erreur d'encodage ici
#    signale une donnée corrompue à corriger dans le dump avant de poursuivre.
sudo -u postgres psql -v ON_ERROR_STOP=1 -d transcria < /tmp/transcria_utf8.sql

sudo systemctl start transcria.service
venv/bin/python scripts/doctor.py        # le check encodage doit passer en OK
# Après quelques jours de fonctionnement vérifié :
#   sudo -u postgres psql -c 'DROP DATABASE transcria_old_encoding;'
```

> Si le cluster entier est en `SQL_ASCII` (vérifier : `psql -l`), pensez aussi à recréer
> `template1` en UTF8 pour que toute future base naisse correcte, ou spécifiez toujours
> `ENCODING 'UTF8' TEMPLATE template0` à la création.

### Créer le répertoire des jobs

```bash
mkdir -p jobs
```

### Voix enregistrées

La feature `voice_enrollment` est désactivée par défaut. Si elle est activée, prévoir un stockage local protégé pour `voices/` :

```bash
mkdir -p voices
chmod 700 voices
```

Le menu **Voix enregistrées** est réservé aux admins globaux et admins de groupe. Le formulaire vierge est téléchargeable depuis `/admin/voices/consent-form.pdf`; seule la preuve signée uploadée est conservée et consultable par les admins autorisés. Le genre renseigné dans la fiche voix est considéré comme validé par l'utilisateur et peut remplacer l'estimation acoustique lors du matching. Les audios de référence sont supprimés par défaut après génération de l'empreinte.

---

## 8. Services externes

### Monitoring GPU et éditeur SRT (désormais intégrés)

L'état des GPUs (mémoire, disponibilité) est lu **localement** via NVML/torch et psutil — voir la page **Système** (`/system`). Le « Dashboard LLM » externe (`dashboard_llm_url`) a été **retiré en 0.2.0** ; sa clé de config est ignorée si présente.

La correction manuelle des transcriptions se fait dans l'**éditeur SRT intégré** (`/jobs/<id>/editor`, livré en beta.9) — plus aucun outil externe. Les anciennes clés `srt_editor_easy_url` / `enable_external_srt_editor_link` sont obsolètes et ignorées.

### Scripts d'arbitrage LLM

TranscrIA lance et arrête la LLM d'arbitrage via des scripts shell configurables dans `config.yaml` :

**`scripts/launch_arbitrage.sh`** — lance llama-server avec :
1. Configuration CUDA (`CUDA_HOME`)
2. `numactl --interleave=all` pour la performance NUMA
3. Modèle GGUF sur 3 GPUs (`--tensor-split 1,1,1`, `--split-mode layer`)
4. API OpenAI-compatible sur le port configuré (`--port 8080`)

**`scripts/stop_arbitrage_llm.sh`** — arrête proprement :
1. SIGTERM sur les processus du port
2. Attente max 60s
3. SIGKILL en fallback

`scripts/stop_llm_backend.sh` est le script générique utilisé en dessous : il peut cibler un port, un PID file ou un pattern explicite. `scripts/stop_qwen.sh` reste un wrapper de compatibilité.

Variables configurables : `ARBITRAGE_LLM_PORT`, `ARBITRAGE_LLM_PID_FILE`, `ARBITRAGE_LLM_STOP_PATTERN`, `MODEL_PATH`, `LLAMA_BIN`, `CUDA_HOME`.

---

## 9. Vérification de l'installation

### Vérifier les dépendances Python

```bash
source venv/bin/activate

# Vérification de base
python -c "
import flask; print(f'Flask {flask.__version__}')
import torch; print(f'PyTorch {torch.__version__}, CUDA {torch.version.cuda}')
import transformers; print(f'Transformers {transformers.__version__}')
import soundfile; print(f'soundfile OK')
import numpy; print(f'NumPy {numpy.__version__}')
import accelerate; print(f'accelerate {accelerate.__version__}')
"

# Vérification complète du pipeline
python -c "
from transcria.stt.cohere_transcriber import CohereTranscriber
from transcria.stt.diarizer_factory import create_diarizer, list_available_backends

print('=== Vérification du pipeline TranscrIA ===')
print()

t = CohereTranscriber()
print(f'Cohere ASR disponible : {t.available}')
print(f'Cohere device          : {t.device}')
print()

ds = create_diarizer({}, device='cpu')
print(f'Pyannote disponible    : {ds.available}')
print(f'Backends diarisation  : {list_available_backends()}')
print()

import torch
print(f'GPUs détectés          : {torch.cuda.device_count()}')
for i in range(torch.cuda.device_count()):
    print(f'  GPU {i}: {torch.cuda.get_device_name(i)}, {torch.cuda.get_device_properties(i).total_mem / 1e9:.1f} Go')
"
# Attendu :
# Cohere ASR disponible : True
# Cohere device          : cuda:0
# Whisper disponible     : True
# Pyannote disponible    : True
# GPUs détectés          : 8
#   GPU 0: NVIDIA GeForce RTX 3090, 24.6 Go
#   ...
```

Si `Cohere ASR disponible : False`, vérifiez que `accelerate` est installé.
Si `Pyannote disponible : False`, vérifiez que `pyannote.audio` est installé et que `HF_TOKEN` est configuré.

### Vérifier GPU

```bash
nvidia-smi
# Doit afficher vos GPU avec CUDA 12.x
```

### Lancer les tests unitaires

```bash
source venv/bin/activate
python -m pytest tests/ -q
# Résultat attendu : suite pytest collectée et exécutée, GPU non requis pour la plupart
```

Le test d'intégration Demucs est ignoré si le package n'est pas importable dans
l'environnement courant. Pour rendre cette vérification stricte :

```bash
TRANSCRIA_REQUIRE_DEMUCS_TEST=1 python -m pytest tests/test_audio.py::TestSourceSeparationService::test_separate_with_demucs_installed -q
```

### Lancer le test E2E complet (avec GPU)

```bash
# Toujours utiliser venv/bin/python (pyannote et Cohere ne sont disponibles que dans le venv)
venv/bin/python tests/test_e2e_workflow.py                          # run complet
venv/bin/python tests/test_e2e_workflow.py --skip-llm               # sans LLM (plus rapide)
venv/bin/python tests/test_e2e_workflow.py --keep                   # conserve le job après le test
venv/bin/python tests/test_e2e_workflow.py --audio tests/test2.mp3  # autre fichier audio
# Voir tests/E2E_README.md pour la liste complète des options
```

### Vérifier ffmpeg

```bash
ffmpeg -version | head -1
ffprobe -version | head -1
```

### Vérifier la configuration

```bash
source venv/bin/activate
python -c "
from transcria.config import load_config
cfg = load_config()
print(f'Serveur   : {cfg[\"server\"][\"host\"]}:{cfg[\"server\"][\"port\"]}')
print(f'Jobs dir  : {cfg[\"storage\"][\"jobs_dir\"]}')
print(f'Cohere    : {cfg[\"models\"][\"cohere_model_path\"]}')
print(f'LLM port  : {cfg[\"services\"].get(\"arbitrage_llm_port\")}')
print(f'Script    : {cfg[\"services\"][\"arbitrage_script\"]}')
"
```

---

## 10. Lancement

### Mode développement

```bash
source venv/bin/activate
python app.py --debug
```

### Mode production avec start.sh

```bash
# Lancer (le venv ./venv du dossier d'installation est trouvé tout seul)
./start.sh --port 7870

# Statut
./status.sh

# Arrêter
./stop.sh
```

> **Note** : `start.sh` utilise le venv `./venv` posé à côté de lui (celui de l'installateur), et l'unité systemd lui passe le sien. Ne définissez `VENV` que si votre venv est **ailleurs** dans l'arborescence.

### Variables d'environnement pour start.sh

```bash
export PORT=7870
export HOST=0.0.0.0
export DEBUG=false
export LOG_FILE=/var/log/transcrIA.log
export PID_FILE=/run/transcrIA.pid
export VENV=/chemin/absolu/vers/transcria/venv   # optionnel : venv hors du dossier d'installation
```

> **Chargement de `.env`.** `start.sh` charge automatiquement le fichier `.env` du répertoire
> d'installation (s'il existe) avant d'exécuter `alembic upgrade head`. Cela garantit que le
> DSN PostgreSQL et les secrets sont visibles pour les migrations et l'application.

---

## 11. Service systemd

Le fichier `transcria.service` est fourni pour un lancement automatique.

```bash
# Adapter les chemins dans transcria.service
sudo sed -i "s|/home/admin_ia/transcria|$(pwd)|g" transcria.service
sudo sed -i "s|User=root|User=$USER|g" transcria.service

# Installer le service
sudo cp transcria.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable transcria
sudo systemctl start transcria

# Vérifier
sudo systemctl status transcria

# Logs
sudo journalctl -u transcria -f
```

### Endpoints de supervision

Le service expose trois endpoints publics utiles pour la supervision locale ou un reverse proxy :

```text
GET /health   -> JSON simple, 200 si l'application et la base de données répondent
GET /ready    -> JSON simple, 200 si le worker interne est prêt
GET /metrics  -> texte Prometheus, métriques de base du service et des jobs
```

Exemple :

```bash
curl http://127.0.0.1:7870/health
curl http://127.0.0.1:7870/ready
curl http://127.0.0.1:7870/metrics
```

### Variables d'environnement pour systemd

Le service utilise les mêmes variables que `start.sh`. Modifier le fichier `.service` selon votre configuration :

```ini
Environment=PORT=7870
Environment=HOST=0.0.0.0
Environment=DEBUG=false
Environment=LOG_FILE=/var/log/transcrIA.log
Environment=PID_FILE=/run/transcrIA.pid
Environment=VENV=/chemin/absolu/vers/transcria/venv
```

### 🚨 Points critiques pour le service systemd

Lorsque le service tourne sous un utilisateur différent de celui qui a installé les modèles (ex: `root`), les erreurs suivantes sont fréquentes :

#### 1. Modèles IA introuvables

L'application force `HF_HUB_OFFLINE=1`. Si le service tourne en `root` mais les modèles sont dans le cache de l'utilisateur, ajouter les variables d'environnement :

```ini
Environment=HF_HOME=/home/<votre_user>/.cache/huggingface
Environment=TRANSFORMERS_CACHE=/home/<votre_user>/.cache/huggingface/hub
```

#### 2. Configuration opencode manquante pour le service

L'orchestrateur LLM (`opencode`) cherche sa configuration dans `$HOME/.config/opencode/opencode.json`. Si le service tourne sous un autre utilisateur, copier la configuration :

```bash
sudo mkdir -p /root/.config/opencode
sudo cp $HOME/.config/opencode/opencode.json /root/.config/opencode/opencode.json
```

#### 3. Permissions du venv et des répertoires

```bash
sudo chown -R $USER:$USER venv/ jobs/ instance/
```

#### 4. PID file accessible

Si l'utilisateur du service n'a pas les droits d'écriture sur `/run/`, changer le `PID_FILE` :

```ini
Environment=PID_FILE=/tmp/transcrIA.pid
```

#### 5. `TRANSCRIA_DATABASE_URL` absent (passage PostgreSQL)

Si `install.sh` a créé un DSN PostgreSQL dans `.env` mais que le service systemd utilise un autre utilisateur (ex: `root`), le fichier `.env` du répertoire d'installation n'est pas lu. Le service retombe alors sur SQLite.

**Solution** : ajouter la variable directement dans le fichier `transcria.service` :

```ini
Environment=TRANSCRIA_DATABASE_URL=postgresql+psycopg://transcria:VOTRE_MDP@127.0.0.1:5432/transcria
```

Ou copier le `.env` vers le home de l'utilisateur du service et le charger via :

```ini
Environment="TRANSCRIA_DATABASE_URL=postgresql+psycopg://transcria:VOTRE_MDP@127.0.0.1:5432/transcria"
```

`start.sh` charge automatiquement le `.env` du répertoire courant, mais uniquement s'il est situé dans le dossier du projet.

Par défaut, `transcria.service` lance **un seul process** (`role=all`) : il sert le web
*et* exécute la file. Cela suffit pour un poste isolé ou une charge modérée.

Pour **encaisser plus de trafic web**, on sépare deux rôles (nécessite **PostgreSQL** —
voir §7) :

- **`web`** : tier HTTP **sans état**, servi par **gunicorn** avec N workers. Il ne touche
  ni au GPU ni à la file ; il peut seulement *enfiler* des jobs. Scalable horizontalement.
- **`scheduler`** : **un seul** process qui draine la file et exécute les jobs (GPU). Un
  **verrou consultatif PostgreSQL** garantit l'unicité : un second `--role scheduler`
  refuse de démarrer (`exit 1`).

Le rôle est choisi par la variable d'environnement `TRANSCRIA_ROLE` (ou `runtime.role`
dans `config.yaml`, ou `python app.py --role …`).

**Fichiers de jobs en split multi-machines** : les deux rôles partagent la base, mais les
fichiers (`storage.jobs_dir`) restent locaux à chaque machine. Deux machines sans montage
commun ⇒ `storage.shared_backend: pg` des deux côtés (réplication des fichiers via
PostgreSQL — cf. [`STOCKAGE_PARTAGE_JOBS.md`](STOCKAGE_PARTAGE_JOBS.md)). Même machine ou
NFS ⇒ `fs` (défaut).

Unités systemd fournies dans `deploy/` (migration oneshot + web + scheduler) :

```bash
# Adapter chemins / User / nombre de workers dans les 3 fichiers
for unit in transcria-migrate transcria-web transcria-scheduler; do
    sudo sed -i "s|/home/admin_ia/transcria|$(pwd)|g; s|User=admin_ia|User=$USER|g" deploy/$unit.service
    sudo cp deploy/$unit.service /etc/systemd/system/
done
sudo systemctl daemon-reload
sudo systemctl enable --now transcria-migrate.service     # alembic upgrade head (une fois)
sudo systemctl enable --now transcria-scheduler.service   # orchestrateur unique
sudo systemctl enable --now transcria-web.service         # gunicorn (N workers)
```

> ⚠️ Ne pas activer `transcria.service` (mode `all`) **en même temps** que la paire
> web/scheduler : ce serait un orchestrateur de trop (le verrou consultatif le ferait
> simplement renoncer à drainer, mais c'est inutile et trompeur). Choisir l'un **ou** l'autre.

Placer le tier web derrière **nginx** (TLS, statique, gros uploads) :
`deploy/nginx-transcria.conf.example`. Régler `--workers` (~`2×cœurs+1`) et
`client_max_body_size` = `security.max_upload_size_mb`. `gunicorn` est dans
`requirements.txt` (`pip install -r requirements.txt`).

**Options de la montée en charge distribuée :**

- **Réveil instantané** (`workflow.queue.use_listen_notify: true`) : un worker `web` qui
  enfile un job réveille immédiatement l'ordonnanceur via PostgreSQL `LISTEN/NOTIFY`, au lieu
  d'attendre le prochain *poll* (`poll_interval_s`, défaut 5 s). Le polling reste le filet de
  sûreté ; n'activer que si la latence de prise en file gêne.
- **Haute disponibilité du nœud de ressources** (`inference.nodes`) : déclarer une liste
  ordonnée `[{url, priority}]`. La frontale vise le premier nœud joignable et **bascule
  automatiquement** vers le suivant si le principal tombe (failover actif/passif) ; aucune
  coordination VRAM inter-hôtes. Un `inference.url` seul reste accepté (un seul nœud).

Référence complète : [`CONCURRENCE_ET_CHARGE_PHASE_B.md`](archive/CONCURRENCE_ET_CHARGE_PHASE_B.md).

---

## 12. Dépannage

### Préflight automatique : `transcria doctor`

Avant de débugger à la main, lancez le **préflight de diagnostic**. Il vérifie en
quelques secondes, **sans GPU et sans effet de bord**, les causes les plus
fréquentes d'un job qui échoue sans message clair :

```bash
venv/bin/python scripts/doctor.py
# ou : venv/bin/python -m transcria.diagnostics.doctor
```

Les vérifications sont **conscientes du profil** (`--profile`) : `all-in-one` et
`scheduler` lancent tout ; `web` (frontale) saute les checks LLM/opencode locaux (elle
délègue le GPU) ; `resource-node` ne lance que les checks du nœud ; `migrate` ne vérifie
que la base.

| Vérification | Détecte |
|---|---|
| Configuration | `config.yaml` illisible (YAML cassé) — court-circuite le reste |
| Base de données (schéma) | **schéma dérivé** — table/colonne attendue par les modèles absente de la base (base créée hors Alembic, ou `alembic upgrade head` oublié après un `git pull`) |
| Base de données (encodage) | PostgreSQL pas en UTF8 (texte stocké sans validation d'encodage) |
| Script de lancement LLM d'arbitrage | `services.arbitrage_script` introuvable ou non exécutable |
| LLM d'arbitrage (serveur) | aucun serveur sur le port (rappelle le log à consulter) ; modèle actif ≠ `arbitrage_api_model_id` |
| Binaire opencode (phases LLM) | `opencode` introuvable alors qu'une phase LLM est activée |
| Résolution du modèle opencode | le provider `local` / le `model_id` ne se résout pas dans la config opencode |
| Production LLM (smoke) | **opt-in `--llm-smoke`** : opencode produit bien du texte (attrape « exit 0, 0 texte ») |
| Dossiers de travail (inscriptibles) | `storage.jobs_dir` / `voice_enrollment.storage_dir` non inscriptibles |
| Espace disque (dossier des jobs) | disque bas (< 10 Go = WARN, < 2 Go = FAIL) |
| Modèles locaux (cache) | poids/cache STT ou diarisation attendus mais absents |
| Stockage des fichiers de jobs (split) | backend `pg` mal configuré (frontale/worker sans filesystem partagé) |
| Profil de déploiement | incohérence entre le profil demandé et la config (rôle/DB/ressources) |
| Services systemd (profil) | conflits d'unités systemd connus pour le profil |
| Nœud(s) de ressources distant(s) | en mode `remote`/`hybrid`, nœud de ressources injoignable |
| Cohérence STT distant / nœud de contrôle | plan de contrôle STT distant incohérent/injoignable |
| GPU des nœuds de ressources distants | GPU annoncés par le nœud absents/insuffisants |
| Nœud de ressources (auth API / moteurs STT / ports STT) | profil `resource-node` : clé API, moteurs servis et ports attendus |

Options : `--config <fichier>`, `--json` (pour l'outillage/CI), `--strict` (les
avertissements deviennent des échecs). Code de sortie **0** si aucun échec bloquant,
**1** sinon — utilisable dans un script de déploiement (« ne démarre pas si rouge »).
Chaque ligne en `WARN`/`FAIL` affiche une piste de correction (`↳`).

**Test approfondi de production LLM** — `--llm-smoke` (opt-in) lance *réellement*
opencode contre la LLM d'arbitrage avec une consigne triviale et vérifie qu'elle
**produit du texte**. Il attrape la panne « opencode exit 0 mais 0 texte » (résumé
silencieusement vide). Il **pré-sonde** d'abord le serveur LLM : si celui-ci ne répond
pas, le test échoue **immédiatement** (« LLM injoignable sur le port N — lancez-la
d'abord ») sans attendre le timeout opencode. Contrairement au préflight par défaut
(GPU-free, sans effet de bord), ce test **nécessite la LLM up et consomme de la VRAM** —
à lancer avant un gros batch ou après un changement de modèle/prompt :

```bash
venv/bin/python scripts/doctor.py --llm-smoke
```

> Exemple typique attrapé par le doctor : après un `git pull`, la base n'avait pas
> reçu `alembic upgrade head` → la colonne `job_queue.error_message` manquait. Le
> doctor l'affiche en `FAIL` (« schéma dérivé ») avec la commande à lancer, au lieu
> de laisser des jobs partir en échec silencieux.

### Erreur « ModuleNotFoundError: torch »

PyTorch n'est pas installé ou pas dans le bon environnement. Toujours activer le venv :

```bash
source venv/bin/activate
python -c "import torch; print(torch.__version__)"
```

Si absent, installer avec CUDA (adapter cu124/cu126/cu130 à votre version — cu130 pour les RTX 50xx, driver ≥ 580) :
```bash
pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu126
```

### Erreur « Using a device_map requires accelerate »

Le package `accelerate` est nécessaire pour que Cohere ASR utilise `device_map` :
```bash
pip install accelerate
```

### Erreur « CUDA out of memory »

Les modèles ne tiennent pas en VRAM. Le cycle GPU charge les modèles séquentiellement :
1. Cohere (~6 Go) → offload
2. pyannote (~2 Go) → offload
3. Whisper large-v3 qualité si demandé ou audio dégradé (~10 Go selon compute_type) → offload
4. LLM d'arbitrage locale (VRAM selon modèle/backend ; ex. ~48 Go pour un 35B quantifié sur 2 GPUs)

Vérifier la VRAM disponible :
```bash
nvidia-smi
```

> **Mise en attente automatique (pas d'échec)** : si la VRAM est insuffisante au moment
> où une phase GPU démarre (STT rapide, transcription, diarisation, détection de
> locuteurs), TranscrIA **ne marque plus le job en échec**. Le job passe « **en attente
> de VRAM** » et **reprend tout seul** dès que la mémoire se libère (arrêt d'une autre
> LLM, fin d'un autre traitement). Les **administrateurs sont prévenus une fois** par
> e-mail (si `notifications.email` est activé) et voient un **bandeau** indiquant le
> nombre de jobs en attente ; un `WARNING` est aussi tracé dans les logs. TranscrIA ne
> tue jamais un process GPU tiers — c'est à l'admin de libérer la VRAM s'il veut
> accélérer la reprise. Voir `docs/SERVICE_RESSOURCES_GPU.md` §7.2.

### Erreur « Script d'arbitrage introuvable »

Les chemins `arbitrage_script` et `stop_script` dans `config.yaml` doivent pointer vers des scripts exécutables :

```bash
ls -la /opt/transcria/scripts/launch_arbitrage.sh
chmod +x /opt/transcria/scripts/launch_arbitrage.sh
```

### La LLM d'arbitrage ne démarre pas (résumés/corrections « indisponibles »)

Symptôme : les jobs se terminent mais les résumés/corrections affichent
« Résumé indisponible (LLM non configurée) », alors que la LLM est censée tourner.
Cause la plus fréquente : le script de lancement **part puis le serveur meurt
immédiatement** (chemin de binaire faux, modèle GGUF introuvable, **OOM GPU**,
`--tensor-split`/`--fit-target` avec un nombre de valeurs ≠ du nombre de GPUs…).

TranscrIA **capture la sortie du script de lancement** dans
`services.arbitrage_log_path` (défaut `/tmp/arbitrage_llm_<port>.log`). En cas
d'échec — mort précoce du process **ou** timeout d'attente du port — le code de
sortie **et les dernières lignes de ce log** sont écrits en `ERROR` dans le journal
TranscrIA (la mort précoce est détectée immédiatement, sans attendre les 600 s).

```bash
# 0. Vue d'ensemble rapide (config, script, serveur, modèle attendu)
venv/bin/python scripts/doctor.py

# 1. Lire le log de lancement capturé (la vraie cause y figure)
tail -n 40 /tmp/arbitrage_llm_8080.log

# 2. Vérifier l'état serveur ↔ config (port, modèle actif, test d'inférence)
./scripts/check_arbitrage_llm.sh

# 3. Lancer le script à la main pour voir l'erreur en direct
./scripts/launch_arbitrage.sh
```

Points à vérifier dans `scripts/launch_arbitrage.sh` (ou votre propre script) :
le chemin de `llama-server`, le chemin du modèle GGUF, et surtout que
`--tensor-split` / `--fit-target` comptent **autant de valeurs que de GPUs**
(ex. `1,1` et `4000,4000` pour 2 GPUs, pas `1,1,1`). Côté `config.yaml`,
`gpu.llm_vram_mb` doit tenir dans la VRAM réellement disponible par GPU.

### Erreur « pyannote non disponible »

```bash
source venv/bin/activate
pip install pyannote.audio
export HF_TOKEN=votre_token
```

Vérifier l'acceptation des conditions sur HuggingFace :
- [pyannote/speaker-diarization-community-1](https://huggingface.co/pyannote/speaker-diarization-community-1)

Puis vérifier :
```bash
python -c "from transcria.stt.diarizer_factory import create_diarizer; print(create_diarizer({}, device='cpu').available)"
# Attendu : True
```

### Erreur « opencode introuvable »

```bash
which opencode
# Si absent (installateur officiel v2 — gère arch/musl/AVX2/extraction) :
curl -fsSL https://opencode.ai/v2/install | bash
export TRANSCRIA_OPENCODE_BIN=~/.opencode/bin/opencode
```

### Port déjà occupé

```bash
lsof -ti tcp:7870 -sTCP:LISTEN
# Tuer le processus si nécessaire
./stop.sh --force
```

### Logs

```bash
# Logs du serveur
tail -f /var/log/transcrIA.log

# Logs systemd
sudo journalctl -u transcria -f

# Statut en temps réel
./status.sh
```

### Le résumé LLM ne se génère pas (opencode exit 1)

**Symptôme** : L'étape « Résumé de contrôle » affiche « Résumé de contrôle indisponible (LLM non configurée) » ou opencode s'exécute trop rapidement.

**Causes probables** :
1. **Config opencode manquante** pour l'utilisateur du service. Copier :
   ```bash
   sudo mkdir -p /root/.config/opencode
   sudo cp $HOME/.config/opencode/opencode.json /root/.config/opencode/opencode.json
   ```
2. **Modèle Cohere introuvable** (cache HF inaccessible). Vérifier avec :
   ```bash
   sudo -u <user> HF_HOME=/home/<votre_user>/.cache/huggingface venv/bin/python -c "
   from transcria.stt.cohere_transcriber import CohereTranscriber
   t = CohereTranscriber()
   print('Disponible:', t.available)
   loaded = t.load()
   print('Chargé:', loaded)
   "
   ```

### Transcription vide ou « Cohere ASR non disponible »

**Cause** : `HF_HUB_OFFLINE=1` est forcé et le modèle Cohere n'est pas dans le cache de l'utilisateur qui exécute le service.

**Vérification** :
```bash
# Vérifier que le modèle est dans le cache
ls ~/.cache/huggingface/hub/models--CohereLabs--cohere-transcribe*/snapshots/

# Si le service tourne en root, vérifier le cache de root :
sudo ls /root/.cache/huggingface/hub/

# Solution : définir HF_HOME dans le service systemd (voir section 10)
```

### Réinitialiser la base de données

```bash
# ATTENTION : supprime tous les jobs et utilisateurs
rm -f transcrIA.db
# Au prochain démarrage, la base sera recréée avec l'utilisateur admin par défaut
```

### Crash au démarrage avec `speechbrain` ou `k2_fsa`

Si l'application crash au démarrage avec une erreur liée à `speechbrain`, `k2_fsa` ou le reloader Werkzeug rechargeant les modules CUDA :

**Cause** : Le mode debug Flask (`debug: true` dans `config.yaml`) active le reloader Werkzeug, qui recharge les modules au changement de fichier. Quand `speechbrain`/`k2_fsa` sont importés par pyannote, le reloader les recharge et provoque un crash CUDA (les tensors sont invalidés).

**Solution** : Mettre `debug: false` dans `config.yaml` :

```yaml
server:
  debug: false
```

Ou lancer sans `--debug` :

```bash
python app.py            # debug false par défaut
# Éviter :
python app.py --debug   # crash avec speechbrain/k2_fsa
```

> **Note** : `HF_HUB_OFFLINE=1` est forcé au démarrage dans `app.py`. Les modèles doivent être pré-téléchargés.

---

## 13. Déploiement distribué (frontale + nœud de ressources)

Par défaut TranscrIA est **tout-en-un** (sections 1-12). En production on peut séparer :

```
┌───────────────────────────┐        HTTP         ┌──────────────────────────────────┐
│ FRONTALE (web / CPU)       │ ──────────────────► │ NŒUD DE RESSOURCES (GPU)           │
│ • web, base, calendrier    │ ◄────────────────── │ • inference_service (Flask, :8002) │
│ • workflow, lexique, export│   /capabilities      │ • STT vLLM (:8003 cohere, :8005 …) │
│ • PAS de modèle chargé     │   /infer/* /engines  │ • LLM arbitrage llama.cpp (:8080)  │
│ • config.frontale.*        │                      │ • modèles téléchargés ICI          │
└───────────────────────────┘                      │ • config.resource-node.*           │
                                                    └──────────────────────────────────┘
```

> **Quand l'utiliser ?** Plusieurs utilisateurs/frontales partageant un parc GPU,
> ou séparation réseau/sécurité. Sinon, restez en tout-en-un (plus simple).
> Réseau testé : tout marche aussi sur **une seule machine via `127.0.0.1`**.

### 13.1 Nœud de ressources (la machine GPU)

Installer **comme une install tout-en-un** (sections 3→6 : système, venv, **modèles**,
opencode, llama.cpp) — c'est ce nœud qui porte les modèles et les serveurs. Puis :

```bash
# 1. Config du nœud (manifeste des moteurs, clés API)
cp config.resource-node.example.yaml config.yaml
# adapter resource_node.engines (gpu/port/gpu_mem), models.cohere_model_path…

# 2. Clé API partagée avec la frontale (dans .env)
echo 'TRANSCRIA_INFERENCE_API_KEY=une-clé-longue-et-secrète' >> .env
echo 'TRANSCRIA_STT_API_KEY=une-autre-clé' >> .env   # ou la même

# 3. Lancer les serveurs (manuel, ou via systemd / nohup setsid)
source venv/bin/activate
INFERENCE_HOST=0.0.0.0 INFERENCE_PORT=8002 python -m inference_service &   # diarize + voice-embed
STT_GPU=0 STT_PORT=8003 ./scripts/launch_stt_cohere.sh &                   # STT Cohere
STT_GPU=1 STT_PORT=8005 ./scripts/launch_stt_whisper.sh &                  # STT Whisper
./scripts/launch_arbitrage.sh &                                            # LLM d'arbitrage (:8080)

# Arrêt des moteurs STT :  scripts/stop_stt.sh --all
```

**Service systemd du nœud** (recommandé en prod) — créer `/etc/systemd/system/transcria-inference.service` :

```ini
[Unit]
Description=TranscrIA — service de ressources (inference_service)
After=network.target

[Service]
Type=simple
User=VOTRE_USER
WorkingDirectory=/chemin/vers/transcria
EnvironmentFile=/chemin/vers/transcria/.env
Environment=INFERENCE_HOST=0.0.0.0
Environment=INFERENCE_PORT=8002
ExecStart=/chemin/vers/transcria/venv/bin/python -m inference_service
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

Les moteurs vLLM (`launch_stt_*.sh`) et la LLM d'arbitrage gagnent aussi à être des units
systemd avec `Restart=on-failure` (ce sont des serveurs persistants, cf. §10 du doc conception).

**Vérifier le nœud :**
```bash
curl -s http://127.0.0.1:8002/health        # {"status":"ok"}
curl -s http://127.0.0.1:8002/capabilities   # GPU, VRAM, moteurs déclarés + santé
curl -s http://127.0.0.1:8003/v1/models      # vLLM Cohere prêt
```

### 13.2 Frontale (la machine web)

Installer système + venv (sections 3-4) et le dépôt. **Pas besoin de télécharger les
modèles STT/pyannote** (ils sont sur le nœud) — torch reste requis pour la frontale
mais aucun modèle n'est chargé en mode `remote`.

```bash
# 1. Config frontale (pointe vers le nœud)
cp config.frontale.example.yaml config.yaml
# remplacer NODE_IP par l'IP du nœud (ex. 192.168.1.59)

# 2. Mêmes clés API que le nœud (dans .env)
echo 'TRANSCRIA_INFERENCE_API_KEY=une-clé-longue-et-secrète' >> .env
echo 'TRANSCRIA_STT_API_KEY=une-autre-clé' >> .env

# 3. opencode : provider local pointant sur la LLM du NŒUD
#    ~/.config/opencode/opencode.json → "baseUrl": "http://NODE_IP:8080/v1"
#    (cf. la configuration opencode décrite en section 5)

# 4. Lancer la frontale (comme en tout-en-un)
sudo systemctl start transcria        # ou ./start.sh
```

**Vérifier de bout en bout :** ouvrir l'UI → page « État du système » → panneau
**« Ressources distantes »** : mode `remote`, feu vert par moteur. Puis lancer un job.

### 13.3 Sécurité réseau

- **Clé API partagée obligatoire en prod** (`.env` des deux côtés) : sans elle, `/infer/*`
  et `/engines/*` sont ouverts (mode dev localhost uniquement).
- **Pare-feu** : n'exposer les ports du nœud (8002/8003/8005/8080) qu'à la frontale.
- `transport.audio: upload` est **obligatoire** (la frontale envoie les octets ; un chemin
  `file_ref` ne serait pas résoluble côté nœud — filesystem non partagé).

## 13 bis. Réunions planifiées (opt-in `--with-meeting-bots`)

Le parcours complet — un utilisateur planifie une réunion, un bot la rejoint, l'audio
devient un job diarisé — tient en **une option d'installation puis un clic admin**
(décision : « l'admin ne touche que l'interface ») :

```bash
./install.sh --with-meeting-bots
```

Cette option pose tout en DORMANT : dépendances connecteurs, clé de chiffrement des
références (`TRANSCRIA_MEETING_REF_KEY` dans `.env`), squelette `runner.yaml`, et l'unité
systemd `transcria-meeting-runner` qui patiente tant que rien n'est activé.

Ensuite, dans le portail :

1. **Administration → Connecteurs → bouton « Activer »** — le portail auto-provisionne
   TOUT : compte de service `svc-runner`, jeton d'exécutant (déposé en 0600), activation de
   la fonctionnalité et de la façade temps réel. Le runner dormant se réveille au poll
   suivant.
2. **La check-list de la même page passe au vert toute seule** — chaque prérequis affiche
   son verdict ET son remède en une phrase (exécutant vivant, image de bot présente :
   elle se télécharge/construit sans intervention).
3. **Page d'accueil → carte « Réunion »** : coller le lien (Jitsi), le code d'accès si la
   salle en a un (chiffré au repos, jamais réaffiché), choisir « Maintenant » ou une
   date. Le bot rejoint, la page du job affiche le **suivi en direct (provisoire)**, et à
   la fin le wizard reprend la main avec l'audio, les locuteurs par piste et les noms
   pré-remplis — la validation humaine reste souveraine.

**Exécutant sur une AUTRE machine** (celle qui a Docker/le réseau) : même page →
« Exécutant distant » → télécharger le kit, le lancer en root là-bas —
[RUNNER_DISTANT_KIT.md](RUNNER_DISTANT_KIT.md). ⚠ le kit contient un jeton : canal sûr.

`venv/bin/python scripts/doctor.py` vérifie la chaîne (« Réunions planifiées (bots) ») ;
la carte « Réunion » n'apparaît aux utilisateurs que quand un exécutant est vivant.
Instance Jitsi auto-hébergée exigeant un compte : poser `JITSI_XMPP_USER`/`JITSI_XMPP_PASSWORD`
dans l'environnement du runner (propriété de la machine, jamais une saisie utilisateur).
Exploitation fine des bots (lancement manuel, diagnostic) : [BOT_REUNION.md](BOT_REUNION.md).

## 14. Reprendre le projet sur une AUTRE machine — ce que git ne transporte pas

`git clone` ne suffit pas, et la liste de ce qui manque n'est pas devinable : plusieurs
éléments sont dans `.gitignore` **à dessein** (secrets, poids, données privées, réglages
propres à la machine). Cette section les énumère, en distinguant ce qui se **régénère** de ce
qui doit être **copié** — copier ce qui se régénère fait perdre du temps et transporte des
chemins absolus périmés.

### Ce qui se régénère seul — NE PAS copier

| Élément | Qui le recrée |
|---|---|
| `venv/`, `runtimes/` | `install.sh` |
| `models/` (~6 Go) | `install.sh` (re-télécharge ; propose Cohere, vérifie pyannote avec `HF_TOKEN`) |
| `config.yaml` | `install.sh` via `scripts/bootstrap_config.py` — **auto-détecte les binaires et chemins de la NOUVELLE machine**, ce qu'une copie ne ferait pas |
| `transcria/web/translations/**/*.mo` | `install.sh` (phase i18n, `transcria/installer/i18n_phase.py`) |
| `instance/`, `jobs/` (les répertoires vides) | `install.sh` |

⚠ **Ne recopiez pas `config.yaml` machine à machine sans le relire** : il contient des chemins
absolus (binaire llama.cpp, modèles, base) et une calibration VRAM propre au matériel. Sur un
GPU différent, la reprendre telle quelle donne des échecs d'allocation difficiles à rattacher
à leur cause.

### Ce qu'il faut COPIER — rien ne le recréera

| Élément | Nature | Remarque |
|---|---|---|
| `.env` | secrets (base, jetons) | jamais versionné |
| `~/.transcria-bot.env` | identifiants du bot de réunion (Zoom…) | **hors du dépôt**, dans le home |
| `voices/` (~4 Mo) | empreintes vocales des locuteurs connus | petit, et non reconstituable |
| `jobs/` (~3,7 Go) | **données privées** de validation | à copier SEULEMENT pour rejouer le banc d'essai. ⚠ Contenus et NOMS jamais sur GitHub |
| `backups/`, `transcrIA.db` | base locale et sauvegardes | selon le besoin de continuité |
| `docker-compose.legacy-gpu.yml` | surcharge GPU locale | non versionné — contenu intégral dans [docs/DOCKER.md](DOCKER.md) |
| Scripts d'exploitation locaux | ex. bascule de configuration LLM | volontairement non commités |

### À refaire sur la nouvelle machine

1. **PostgreSQL de test** — la suite exige un rôle dédié. Sans lui, `conftest` tente un
   PostgreSQL éphémère via `initdb`, **qui échoue en root** :
   ```bash
   export TRANSCRIA_TEST_PG_HOST=127.0.0.1 TRANSCRIA_TEST_PG_USER=transcria_test \
          TRANSCRIA_TEST_PG_PASSWORD=… PGCLIENTENCODING=UTF8
   ```
2. **Spec CDI NVIDIA** — à régénérer après tout changement de pilote ou de GPU (cf.
   [docs/DOCKER.md](DOCKER.md)). Si le démon Docker est antérieur à la v25, recréer aussi la
   surcharge legacy.
3. **Calibration VRAM** — les paliers LLM dépendent des cartes présentes : relancer
   `install.sh` plutôt que reprendre les valeurs de l'ancienne machine.
4. **Images de bot** — rien à copier : `scripts/bot.sh` construit l'image manquante.

### Vérifier que la reprise est complète

```bash
venv/bin/python scripts/doctor.py --config config.yaml     # diagnostic sans effet de bord
TRANSCRIA_TEST_PG_HOST=… venv/bin/python -m pytest tests -q # la suite doit passer
```

Le `doctor` nomme ce qui manque. Tant qu'il signale un modèle absent, ce n'est pas la peine de
lancer un traitement : l'échec surviendrait plus loin, avec un message moins clair.

---

## Résumé des commandes essentielles

```bash
# 1. Cloner et créer le venv
git clone https://github.com/Martossien/transcria.git
cd transcria
python3 -m venv venv
source venv/bin/activate

# 2. Installer PyTorch avec CUDA (adapter cu124/cu126 à votre driver)
pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu126

# 3. Installer les dépendances
pip install -r requirements.txt
pip install accelerate

# 4. Vérifier l'installation
python -c "
from transcria.stt.cohere_transcriber import CohereTranscriber
from transcria.stt.diarizer_factory import create_diarizer
print('Cohere:', CohereTranscriber().available)
print('Pyannote:', create_diarizer({}, device='cpu').available)
import torch; print('CUDA:', torch.cuda.is_available(), torch.cuda.device_count(), 'GPUs')
"

# 5. Configurer
python scripts/bootstrap_config.py --output config.yaml
# Vérifier config.yaml (mot de passe admin, chemins des modèles, scripts LLM)

# 6. Télécharger les modèles
mkdir -p models/cohere-asr/cohere-transcribe-03-2026
# Placer les fichiers du modèle Cohere dans ce répertoire
mkdir -p models/qwen3-35b-arbitrage/UD-Q8_K_XL
# Placer le fichier Qwen GGUF dans ce répertoire
export HF_TOKEN=votre_token_huggingface
# pyannote se téléchargera au premier lancement

# 7. Tester
python -m pytest tests/ -q                      # suite pytest standard, GPU non requis pour la plupart
venv/bin/python tests/test_e2e_workflow.py      # Test E2E complet (nécessite les GPUs)

# 8. Lancer
python app.py
# ou en production :
./start.sh --port 7870
```

## Identité d'entreprise (SSO) — OIDC

Depuis le chantier `docs/GESTION_IDENTITE.md`, le portail peut déléguer
l'authentification à votre fournisseur d'identité (Keycloak, Authentik, Entra
ID, Okta…). Les comptes locaux restent le défaut ; le SSO est opt-in.

Tout se configure aussi **sans toucher au YAML** : la page **Administration →
Configuration** propose une section « Identité d'entreprise (SSO) » (backend,
émetteur, client, claim et règles groupe → rôle — une règle « groupe = rôle »
par ligne). Un redémarrage du service reste requis après changement de backend
(l'interface le rappelle à la sauvegarde).

### Keycloak devant votre Active Directory (~15 min)

1. Dans Keycloak : créer un client `transcria` (type *confidential*,
   redirection `https://votre-portail/auth/oidc/callback`), noter le secret ;
   activer la *User Federation* LDAP vers votre AD (Keycloak documente
   l'appairage AD pas-à-pas), et un *mapper* qui émet les groupes dans le
   claim `groups`.
2. Dans `config.yaml` : décommenter le bloc `auth` de `config.example.yaml`
   (`backend: oidc`, `issuer: https://keycloak…/realms/<realm>`, `client_id`,
   `client_secret_env`), et écrire les règles `role_mapping` avec les noms de
   groupes EXACTS émis par Keycloak.
3. `venv/bin/python scripts/doctor.py` — le check « Backend d'identité »
   vérifie la découverte OIDC ET qu'un admin local de secours existe.
4. Redémarrer le service. La page de login affiche le bouton SSO ;
   le formulaire local de secours reste sur `/login?local=1`.

### Entra ID (Azure AD)

Enregistrement d'application (App registration) → URI de redirection *Web*
`https://votre-portail/auth/oidc/callback` → secret client → dans `config.yaml` :
`issuer: https://login.microsoftonline.com/<tenant-id>/v2.0`. Pour les groupes,
activer l'émission des *groups claims* (l'ID des groupes est émis — utilisez ces
IDs dans `role_mapping.rules`, l'égalité est stricte).

### Proxy d'authentification (Authelia, oauth2-proxy, Pomerium)

Si un proxy authentifiant protège déjà vos applications, TranscrIA lit
l'identité dans ses en-têtes (`backend: proxy`, cf. le bloc commenté de
`config.example.yaml`). **Deux règles font toute la sécurité** :

1. `auth.proxy.trusted_ips` = la ou les adresses du proxy (la garde compare
   l'adresse socket réelle de la requête, jamais `X-Forwarded-For`) ;
2. le proxy doit **écraser** les en-têtes entrants — jamais les transmettre
   tels quels. Exemple Nginx devant Authelia :

   ```nginx
   location / {
       # auth_request vers Authelia, puis :
       auth_request_set $user   $upstream_http_remote_user;
       auth_request_set $groups $upstream_http_remote_groups;
       proxy_set_header Remote-User   $user;     # ÉCRASE ce que le client envoie
       proxy_set_header Remote-Groups $groups;
       proxy_pass http://127.0.0.1:7870;
   }
   ```

   Avec oauth2-proxy : `--set-xauthrequest` émet `X-Auth-Request-User` /
   `X-Auth-Request-Groups` — déclarez ces noms dans `user_header` /
   `groups_header`.

`auto_login: true` (défaut) connecte dès `GET /login` ; le break-glass reste
`/login?local=1`. À la déconnexion du portail, la session du PROXY survit :
l'interface l'explique et la vraie déconnexion se fait chez le proxy.

### LDAP / Active Directory direct

À réserver aux sites qui n'ont **ni** fournisseur OIDC **ni** proxy devant leur
annuaire : dans la majorité des cas, Keycloak devant l'AD (ci-dessus) ou Entra
ID sont plus simples et plus sûrs. Le connecteur direct existe pour les
déploiements qui l'exigent (`backend: ldap`, cf. le bloc commenté de
`config.example.yaml`).

**Deux modes de connexion :**

- `bind_mode: service` (recommandé AD) — un compte de service *en lecture seule*
  recherche l'utilisateur puis on valide son mot de passe par un bind jetable.
  Le compte de service lit les attributs et les groupes ; l'utilisateur ne fait
  que prouver son mot de passe.
- `bind_mode: direct` — bind direct via `user_dn_template` (ex.
  `{username}@corp.example` en UPN, ou un gabarit de DN). Plus simple, sans
  compte de service, mais les groupes ne sont lus que si `base_dn` est fourni.

**Points de sécurité à respecter :**

1. **Canal chiffré obligatoire.** `use_ssl: true` (LDAPS, port 636) ou
   `start_tls: true`. Un annuaire en clair est refusé au démarrage sauf
   `allow_plaintext: true` posé explicitement — à éviter absolument en
   production (les mots de passe transiteraient en clair). Le certificat du
   contrôleur est **vérifié** ; fournissez `tls_ca_file` pour une CA interne.
2. **Secret hors du fichier.** Préférez `service_password_env` (nom d'une
   variable d'environnement) à `service_password` en clair.
3. **Haute disponibilité.** Listez plusieurs contrôleurs dans `servers` : ils
   sont essayés dans l'ordre, avec bascule si le premier est injoignable.
4. **Mapping par DN de groupe.** En LDAP, `role_mapping.rules` compare les
   valeurs `memberOf` — écrivez les **DN de groupes complets**
   (`CN=…,OU=…,DC=…`), l'égalité est stricte. `resolve_nested_groups: true`
   suit l'appartenance transitive (règle en chaîne AD, plus coûteuse).

Exemple minimal `config.yaml` (mode service, Active Directory) :

```yaml
auth:
  backend: ldap
  ldap:
    servers: ["ldaps://dc1.corp.example"]
    service_dn: "CN=svc-transcria,OU=Services,DC=corp,DC=example"
    service_password_env: "TRANSCRIA_LDAP_PASSWORD"
    base_dn: "DC=corp,DC=example"
    user_filter: "(&(objectClass=user)(sAMAccountName={username}))"
  role_mapping:
    rules:
      - {group: "CN=Transcria Admins,OU=Groups,DC=corp,DC=example", role: admin}
    default: deny
```

Vérifiez avec `venv/bin/python scripts/doctor.py` (le contrôle « Backend
d'identité » sonde chaque contrôleur et rappelle qu'un admin local de secours
doit exister). Le break-glass reste `/login?local=1`.

## Jetons d'API personnels (scripts)

Chaque utilisateur crée ses jetons dans **Mon compte → Jetons d'API** (menu en
haut à droite). Le secret `tia_…` n'est affiché qu'une fois ; il s'utilise sur
les routes du contrat scriptable ⭐ (cf. `docs/API_REFERENCE.md`) :

```bash
curl -H "Authorization: Bearer tia_<id>_<secret>" \
     "https://votre-portail/api/jobs/<job_id>/status"
```

Le jeton porte les permissions de son propriétaire (jamais plus), expire si une
durée a été donnée, et se révoque d'un clic — les scripts reçoivent alors un
401 explicite. Aucun paquet supplémentaire : la table `api_tokens` arrive par
la migration Alembic au premier redémarrage.

### Panne du fournisseur (break-glass)

`/login?local=1` sert le formulaire local (seuls les comptes locaux y passent).
Si plus aucun admin local : `venv/bin/python -m transcria.maintenance.cli
reset-admin-password <admin-local>`. Le doctor refuse d'ailleurs un backend
fédéré sans admin local actif.

