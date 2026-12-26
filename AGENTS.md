# AGENTS.md — Guide pour agents de codage

> Ce fichier est le point d'entrée pour tout LLM de codage intervenant sur TranscrIA.
> Lis-le intégralement avant de modifier le code.

## Commandes essentielles

```bash
# Installation complète (méthode recommandée)
./install.sh                         # Venv, PyTorch, dépendances, config, service systemd
./install.sh --no-service --no-torch # Réinstallation partielle

# Installation manuelle (si install.sh non adapté)
python3 -m venv venv && source venv/bin/activate
# Adapter le tag CUDA au driver local (cu121/cu124/cu126) ou utiliser ./install.sh --cuda.
pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu126
pip install -r requirements.txt
pip install -r requirements-dev.txt  # pytest, pytest-cov
python scripts/bootstrap_config.py --output config.yaml

# Préflight de diagnostic (GPU-free, sans effet de bord) — à lancer après config.yaml
venv/bin/python scripts/doctor.py            # config, schéma DB, script/serveur LLM, opencode, nœuds, dossiers
venv/bin/python scripts/doctor.py --strict   # avertissements = échec (code ≠ 0)
venv/bin/python scripts/doctor.py --llm-smoke # opt-in : test RÉEL opencode→LLM→texte (LLM up + VRAM, non GPU-free)

# Lancer l'application (dev)
source venv/bin/activate
python app.py

# Lancer l'application (production — service systemd)
sudo systemctl restart transcria.service   # redémarre proprement
sudo systemctl stop transcria.service
sudo systemctl status transcria.service
sudo truncate -s 0 /var/log/transcrIA.log  # remet le log à zéro (débogage)

# Scripts legacy (si systemd non disponible)
./start.sh    # log: /var/log/transcrIA.log, PID: /run/transcrIA.pid
./stop.sh
./status.sh

# Déploiement conteneurisé (cf. docs/DOCKER.md)
scripts/setup_docker_gpu.sh          # active l'accès GPU Docker (nvidia-container-toolkit + CDI) ; --check pour vérifier
scripts/docker_quickstart.sh         # turnkey : prérequis + config/.env + build + compose up + /health (--cpu, --down)
# Entrypoint conteneur par rôle (jamais install.sh) — web|scheduler|resource-node|migrate|all
python -m transcria.deploy.entrypoint <role>

# Tests — ⚠️ TOUJOURS via le venv (python système = pas de python-docx → 21 faux échecs)
venv/bin/python -m pytest tests/ -q              # suite mockée majoritaire, pas de GPU requis
venv/bin/python -m pytest tests/test_auth.py -v

# ⚠️ PostgreSQL de test : par défaut conftest lance un Postgres éphémère via pg_ctl/initdb
#    — qui ÉCHOUE en root (« initdb erreur 1 »). En local/root, pointer vers un Postgres
#    EXISTANT (mode noproc, sans initdb) en exportant :
#      export TRANSCRIA_TEST_PG_HOST=127.0.0.1 TRANSCRIA_TEST_PG_PORT=5432 \
#             TRANSCRIA_TEST_PG_USER=postgres TRANSCRIA_TEST_PG_PASSWORD=...
#    (le serveur doit autoriser CREATE DATABASE ; chaque run crée/détruit une base jetable).

# CI (.github/workflows/tests.yml) — les gates, reproductibles en local :
ruff check transcria/ inference_service/ connector_service/          # AUCUN drapeau : pyproject fait foi
mypy transcria/ inference_service/ connector_service/ --ignore-missing-imports  # check_untyped_defs actif via pyproject (C5)
venv/bin/python scripts/i18n_check.py                                     # catalogues fr/en complets + compilés
python scripts/audit_imports.py --check-baseline quality_baseline.json    # RATCHET architecture (cf. section Architecture)
python scripts/audit_front.py --check-baseline quality_baseline_front.json # RATCHET front (JS inline, tailles)
lint-imports                                                              # contrats de couches (.importlinter)
venv/bin/python -m pytest tests/ -q --cov=transcria --cov=inference_service --cov-fail-under=80  # seuil 80 % (actuel ~83 %)
# Tests réseau (faux serveurs sur vrai socket) : marqueur "integration" → -m integration / -m "not integration"
# ⚠️  Tests E2E : TOUJOURS utiliser le python du venv (pyannote et Cohere n'y sont que là)
venv/bin/python tests/test_e2e_workflow.py --skip-llm               # E2E rapide (1 GPU)
venv/bin/python tests/test_e2e_workflow.py                          # E2E complet (GPUs + LLM requis)
venv/bin/python tests/test_e2e_workflow.py --keep                   # Conserve le job pour inspection
venv/bin/python tests/test_e2e_workflow.py --audio tests/test2.mp3  # Autre fichier audio

# Lint / format (cf. CI ci-dessus pour les commandes exactes qui gatent)
# black n'est PAS utilisé. Respecte le style du fichier que tu modifies.
```

## Gates de vérification (rituel obligatoire avant de déclarer « fini »)

Leçons durement acquises (beta.8/beta.9), NON négociables :

```bash
# Les commandes EXACTES de la CI, sur l'ARBRE ENTIER (jamais une version ciblée) :
set -o pipefail   # OBLIGATOIRE : `mypy … | tail -1` a déjà laissé passer une CI rouge
venv/bin/python -m ruff check transcria/ inference_service/ connector_service/
venv/bin/python -m mypy transcria/ inference_service/ connector_service/ --ignore-missing-imports
venv/bin/python scripts/i18n_check.py
python scripts/audit_imports.py --check-baseline quality_baseline.json
python scripts/audit_front.py --check-baseline quality_baseline_front.json
lint-imports
venv/bin/python -m pytest tests/ -q --cov=transcria --cov=inference_service --cov-fail-under=80
npm run lint      # job `frontend` de la CI : ESLint sur transcria/web/static/js (no-unused-vars : `catch {` sans variable inutile)
```

1. **Jamais de pipe qui masque un code de sortie** sur un gate (`cmd | tail` → l'échec
   devient invisible). `set -o pipefail` ou pas de pipe du tout.
1bis. **Aucun drapeau sur ruff et mypy, et les TROIS paquets** (`connector_service/`
   compris). `pyproject.toml` est la source unique des règles : y ajouter `--select E,W,F,I`
   REDUIT le jeu de règles et rend vert un arbre que la CI refuse (vécu 2026-10-14 : `UP032`
   invisible en local, CI rouge après un push). Recopier la commande de
   `.github/workflows/tests.yml`, jamais une variante « équivalente ».
2. **UI : piloter ET voir.** Un banc Playwright de GESTES réels (pas des GET), puis
   **revue visuelle de chaque capture** — la revue attrape ce que les assertions ratent
   (7 vrais défauts attrapés ainsi sur l'éditeur SRT en une semaine).
3. **Tests aux limites** sur tout champ nouveau : vide / 1 car. / très long / unicode
   exotique / type incorrect. Oracle : jamais de 500, message FR qui guide.
4. **E2E GPU réel** pour tout ce qui touche le pipeline (instance jetable, config de
   prod copiée en scratch, PG jetable) — le mock ne prouve rien sur les phases LLM.
5. **Instance de banc ≠ instance de prod** : port dédié (7899/7901), `TRANSCRIA_CONFIG`
   scratch, kill par `lsof -ti tcp:PORT | xargs -r kill` (JAMAIS pkill par motif).
6. Après modification de code Python : **redémarrer le serveur de banc** (les templates
   rechargent à chaud, pas les routes).

## Structure du projet

```
transcria/
  app.py                    # create_app() + main()
  install.sh                # Bootstrap + câblage d'installation (la logique métier vit dans transcria/installer)
  Dockerfile                # Image CPU multi-étages (web/scheduler/migrate) ; ENTRYPOINT = transcria.deploy.entrypoint
  Dockerfile.allinone-gpu   # Image all-in-one GPU SLIM (CUDA 12.6 ; compile llama.cpp = LLM embarquée ; NeMo/Sortformer). AUCUN poids baké → publiable (GHCR)
  Dockerfile.allinone-bundled # Idem + 3 modèles NON gated BAKÉS (whisper+Sortformer+Qwen-9B) → zéro-download/hors-ligne ; build local (~31 Go) ; /licenses/ (attributions)
  docker-compose.yml        # split: db→migrate→web+scheduler ; gpu: db→migrate-gpu→all-in-one (image GPU, CDI). TRANSCRIA_HF_SOURCE=hfcache → cache HF en volume nommé (mode bundled)
  Dockerfile.bot            # Bot NAVIGATEUR de réunion (Chromium headless) — JAMAIS dans l'image par défaut (poids de Chromium)
  Dockerfile.zoom-sdk       # Bot ZOOM natif (Meeting SDK Linux, 207 Mo de .so) — seule voie ÉPROUVÉE en réunion réelle
  docker/                   # zoom_sdk_entrypoint.sh (amorçage D-Bus/audio : sans lui le SDK SEGFAULTE, sans message)
                            #   + zoom_sdk_verify_libs.py (garde-fou de BUILD : nomme la lib manquante au lieu de la découvrir en réunion)
                            # ⚠ Ne pas construire ces images à la main : `scripts/bot.sh` choisit l'image, la construit si absente,
                            #   règle le mode réseau et lit ~/.transcria-bot.env. Cf. docs/BOT_REUNION.md, docs/DOCKER.md
  docker-compose.bot.yml    # Bot navigateur, un conteneur ÉPHÉMÈRE par réunion (`run --rm bot <url>`) — pas l'image Zoom
  docker-compose.legacy-gpu.yml # Surcharge : `runtime: nvidia` au lieu de CDI, pour un démon Docker < 25 (docker.io Debian/Ubuntu, LXC imbriqué)
                            # RÈGLE DE RELEASE (C7) : tout Dockerfile MODIFIÉ est buildé avant le tag (au minimum `docker build --target <étage modifié>`) — la CI ne parse ni bundled ni resource-node. Gardes texte : tests/test_docker_sync.py (SHAs épinglés == constantes Python, blocs stt-runtimes-builder identiques, .dockerignore, ET tout Dockerfile/compose CITÉ dans une doc — un artefact introuvable n'existe pas pour qui reprend le projet) ; release bundled : scripts/release_bundled.sh UNIQUEMENT (build + vérif contenu conteneur + push GHCR sur --push)
  licenses/                 # Attributions des modèles embarqués (image :bundled) : NOTICE.md + NVIDIA Open Model License + MIT faster-whisper
  .dockerignore             # Exclut venv/secrets/artefacts du contexte de build (ré-inclut licenses/)
  config.yaml               # Configuration production (pas dans git)
  config.example.yaml       # Template de configuration
  requirements.txt          # Dépendances runtime
  requirements-dev.txt      # Dépendances dev (pytest, pytest-cov)
  requirements-connectors.txt # Dépendances OPT-IN des connecteurs (boto3, cryptography, PyJWT, livekit, aiortc,
                            #   playwright…) — JAMAIS installées par défaut : l'image applicative reste inchangée,
                            #   les imports concernés sont paresseux.
  transcria.service         # Unité systemd (adapter les chemins avant installation)
  start.sh / stop.sh / status.sh
  transcria/
    config/
      loader.py             # load_config(), get_config(), save_config(), _deep_merge()
      config_schema.py      # validate_config() — FAÇADE + dispatcher (ré-exporte tout)
      checks/               # vérificateurs PAR DOMAINE (vague 0) : base (ValidationResult+primitives), platform, auth, stt, audio, orchestration — golden tests/test_config_schema_golden.py
      llm_profiles.py       # catalogue de profils LLM (data/llm_profiles.yaml) + select_profile piloté matériel (mono/multi) ; cf. docs/LLM_BACKENDS.md
      llm_providers.py      # fournisseurs LLM CLOUD : table QUALIFIÉE data/llm_providers.yaml (URL, variable de clé, faits à afficher) + catalogue models.dev d'opencode (cache ~/.cache/opencode/models.json : URL/variable DÉRIVÉES, non qualifié ; get_catalog_provider) ; LlmCloudView.provider_source = table | catalog | custom + ARBITRAGE_BACKENDS (valeurs reconnues de services.backend) — docs/LLM_CLOUD.md ; checks/llm_cloud.py = cohérence du mode cloud (model_id <fournisseur>/<modèle>, mélange refusé)
      system_detector.py    # SystemDetector.detect() — GPUs, binaires, RAM, disque ; _resolve_binary = PATH + emplacements connus hors PATH (nvcc/llama-server introuvables via PATH réduit du service root)
      loader.py (i18n)      # override env TRANSCRIA_DEFAULT_LOCALE → i18n.default_locale (ergonomie Docker/CI)
      views.py              # C3 : vues typées gelées de la config (GpuView/QueueView/WorkflowView/SttView — from_config = l'UNIQUE endroit des .get() en chaîne)
      yaml_file.py          # helpers yaml get/set CLI (install.sh yaml_get/yaml_set) — round-trip préservant
      env_file.py           # update_env_file() — écriture idempotente du .env
      gpu_calibration.py    # apply_gpu_calibration() — écrit gpu.llm_vram_mb/llm_gpu_indices (ruamel non destructif)
      stt_instances_config.py # apply_stt_instances() — écrit engines/extra_urls/concurrency (ruamel non destructif)
      served_stt_provisioning.py # ACTIVATION EN UN CLIC d'un moteur STT servi : plan PUR (route loopback + resource_node.engines + mode hybrid, conventions de stt/served_runtimes, port déjà pris évité, réglages existants conservés) → apply_in_memory (Réglages) / apply_to_file (ruamel, propriétaire conservé — installateur, page Modèles)
      resource_node_manifest.py # manifeste resource_node.engines (specs des moteurs STT servis)
    cli_i18n.py             # i18n des sorties CLI HORS-web (installateur + doctor) : resolve_cli_locale (env TRANSCRIA_DEFAULT_LOCALE, défaut fr) + make_translator(catalogue fr/en) ; sans dépendance, distinct de Flask-Babel (web)
    database.py             # db = SQLAlchemy()
    app_services.py         # C4 : fabriques explicites de create_app (resolve_app_config, configure_*, build_*, register_*, start_runtime) — create_app(config=None|chemin|dict, start_background_services=False pour tests/outils
    diagnostics/
      doctor.py             # Préflight GPU-free — FAÇADE (ré-exporte tout) + registre par profil + CLI ; sortie 100 % bilingue (_t = make_translator(DOCTOR_MESSAGES))
      checks/               # les vérifications PAR DOMAINE (vague 0) : common (socle), probes (sondes injectables), database, llm, llm_cloud (fournisseur externe : clé, opencode.json share/apiKey, catalogue opencode, GET /models Bearer — SEUL appel réseau vers le fournisseur hors worker ; ce qu'il PROUVE est MESURÉ (CloudLLMBackend.probe_models, second GET sans clé) : clé acceptée (liste exigeant la clé, Mistral) / présente mais NON vérifiée (liste publique : Ollama cloud, OpenRouter) / rien de vérifiable (404, opencode) ; fournisseur du catalogue dit « NON qualifié » —, validation admin en base ; variante web sans réseau), remote, storage, deployment, identity — golden tests/test_doctor_registry_golden.py ; en cloud les checks LLM locale répondent « sans objet »
      doctor_messages.py    # catalogue fr/en du doctor (noms de vérifs, détails, hints, rapport, aide CLI)
    installer/              # TOUTE la logique d'installation (C6 : plus aucun install_*.py à la racine)
      cli.py                # `python -m transcria.installer.cli <phase|helper>` — SEUL point d'entrée Python d'install.sh : 17 phases (python-env, i18n-compile, config, config-proxy, opencode, llm-cloud, ollama, postgres, postgres-bootstrap, systemd, summary, recommend-llm, express, moss-site, audiocpp, parakeetcpp, default-stt) + 9 helpers transférés (prerequisites, hardware, paths, profiles, check-imports, models, arbitrage, summary-log, postgres-tools). Tête stdlib-pure : python-env tourne AVANT requirements avec le python système
      console.py            # Rendu [OK]/[INFO]/[WARN]/[ERROR] fidèle au shell (ANSI auto-off hors TTY)
      messages.py           # catalogue fr/en des messages installateur ; fr = libellés historiques mot pour mot
      python_env.py / i18n_phase.py / config_phase.py / opencode_phase.py / ollama_phase.py / postgres_phase.py / systemd_phase.py / summary_phase.py
      served_stt_config.py  # fin de phase audiocpp/parakeetcpp (--config) : DÉCLARE le moteur servi dans config.yaml (route + moteur, carte la plus libre) sans le choisir — best-effort
      moss_site_phase.py / audiocpp_phase.py / parakeetcpp_phase.py # phases OPT-IN : site Transformers 5 du backend moss ; runtimes STT servis ÉPINGLÉS (clone SHA complet + build CUDA arch native — pièges vécus : SHA court refusé par git fetch, arch 75 par défaut ⇒ SIGABRT ggml). audiocpp_phase porte AUSSI install_prebuilt_audiocpp (archive CPU « portable » de la release épinglée, sha256 vérifié, posée sous runtimes/audiocpp/prebuilt/ — JAMAIS dans bin/ : ses libggml*.so à RUNPATH $ORIGIN seraient chargées par un build CUDA voisin)
      llm_cloud_phase.py    # phase OPT-IN `llm-cloud` (install.sh --llm-cloud, docs/LLM_CLOUD.md § 5) : clé lue dans opencode SOUS LE HOME DU SERVICE (auth export v2 / auth.json v1) ou saisie masquée → .env (0600, jamais affichée), backend cloud + deux model_id, opencode.json share disabled ; n'écrit JAMAIS la validation admin. yaml_text_edit.py = écriture chirurgicale de config.yaml (diff minimal, mode/propriétaire conservés, relecture vérifiée)
      default_stt_phase.py  # phase `default-stt` (2026-12) : pose un moteur STT SERVI (cohere2) comme backend par défaut d'une install neuve à GPU — runtime audio.cpp CUDA → poids (model_manager du runtime) → route+moteur (carte hors de celles de la LLM) → VÉRIFIE que le serveur démarre (smoke_engine, arrêt par groupe de process) → SEULEMENT ALORS bascule models.stt_backend ; tout échec = rien d'écrit, le backend natif posé par l'express reste et devient le repli (code 3, jamais bloquant). Décidé par express (`served_stt`, `cuda_build_toolchain_present`) ; opt-out `--no-served-stt` ; jamais sur une config existante ni sans GPU (le précompilé CPU n'a pas de serveur)
      nemotron_diar_phase.py # phase PAR DÉFAUT d'install.sh (0.4.7) : audiocpp_cli (build CUDA s'il existe, sinon précompilé) + GGUF Nemotron 3 (199 Mo, non gated) — stdlib-pur en tête (huggingface_hub différé), `--no-nemotron-diar` pour s'en passer
      prerequisites.py / hardware.py / paths.py / profiles.py / imports_check.py # helpers pré-venv (stdlib-purs, python système)
      express.py            # mode EXPRESS d'install.sh (défaut TTY all-in-one) : décisions par défaut (PostgreSQL si faisable, moteur servi cohere2 visé avec GPU ≥ 12 Go + chaîne CUDA, backend natif sûr whisper/kroko sans token sur config fraîche) + récapitulatif fr/en avant l'UNIQUE confirmation ; pré-venv stdlib, palier LLM best-effort
      models.py / models_lib.py # CLI+rendu modèles ; models_lib = ids et cache HF consommés au RUNTIME (models_catalog, cohere_transcriber)
      arbitrage.py / tiers.py   # CLI LLM d'arbitrage (paliers, placement, prebuilt ai-dock) ; tiers = paliers llama.cpp consommés au RUNTIME (models_catalog, entrypoint)
      torch_env.py / systemd_lib.py / summary_lib.py / opencode_lib.py / postgres_lib.py # bibliothèques des phases (plans torch/unités systemd/rendus/primitives opencode/PostgreSQL)
    deploy/                 # Déploiement conteneurisé (P5)
      entrypoint.py         # Entrypoint Docker par rôle (jamais install.sh) : attente DB, garde PostgreSQL, exec du serveur du rôle
      distro_bootstrap.py   # amorçage des prérequis OS pour tester install.sh en conteneurs vierges
      gpu_preflight.py / gpu_probe.py # preflight GPU du quickstart Docker ; sondes E2E des topologies
    maintenance/            # Backup/restore/upgrade LOCAL + planification + one-shot restore (opérateur)
      backup.py / restore.py / upgrade.py # sauvegarde (pg_dump -Fc / sqlite .backup + manifeste), restauration gardée (refus base vivante), montée de version outillée
      schedule.py           # timer systemd de backup planifié (rendu PUR + install/remove/status) ; User = service principal (résolu via systemctl — piège root/admin_ia)
      restart_service.py    # redémarrage depuis l'UI = one-shot privilégié transcria-restart.service (même patron) ; échec ⇒ commande manuelle affichée
      restore_service.py    # restore depuis l'UI = one-shot privilégié transcria-restore.service (User=root : stop→restore(force)→rechown→start)
      cli.py                # `python -m transcria.maintenance.cli` : backup, backup-verify, restore, upgrade, schedule, opencode-upgrade, model-download, restore-apply, purge, rebuild-job-cards
      retention.py          # purge_expired(cfg) = l'UNIQUE endroit qui sait tout ce qui expire (jobs, audit par famille, conversations ask_meetings) — appelé par la page d'accueil et par `purge` ; une donnée nouvelle qui expire s'ajoute ICI
    config/local_dirs.py    # resolve_models_dir()/resolve_runtimes_dir() — MODELS_DIR et TRANSCRIA_RUNTIMES_DIR, source unique (catalogue, doctor, diariseur Nemotron)
    llm_cloud/              # GOUVERNANCE de la LLM d'arbitrage cloud (docs/LLM_CLOUD.md § 3.2 — « que ce soit dit ») :
      policy.py             #   politique PURE (CLOUD_NOTICE_TEXT_VERSION = version du texte lu par l'admin → validation CADUQUE si elle change ; decide_gate ; un utilisateur est interdit dès qu'UN de ses groupes l'est)
      models.py / store.py  #   table llm_cloud_acknowledgements (append-only, revoked_at) + LlmCloudStore (current/acknowledge/revoke/user_forbidden via groups.llm_cloud_forbidden)
      gate.py               #   check_cloud_gate = JUGE UNIQUE des entrées (web : process/autostart/résumé/affinage/sync éditeur/ingest ; worker : services/llm_cloud_guard) ; cloud_status pour bandeau/écran
      activation.py         #   ACTIVATION GRAPHIQUE (/admin/llm-cloud) : trois modes DÉCLARÉS (local / serveur de mon organisation = LLM LOCALE, clé facultative via workflow.arbitration_llm.api_key_env / cloud) — plan PUR + apply (.env 0600, config.yaml diff minimal + schéma revérifié, opencode.json) ; jamais déduit de l'adresse ; clé jamais réaffichée ni journalisée
      provenance.py         #   metadata/llm_provenance.json + miroir extra_data.llm_provider + audit job_external_llm — écrit par l'EXÉCUTEUR hors fenêtre AgentWorkspace
    models_catalog.py       # catalogue des modèles requis par l'install (palier LLM VRAM + STT/diarisation config) : statut, taille, gated (token HF) ; backend Ollama → ligne du modèle CONFIGURÉ (kind ollama, présence via /api/tags), jamais un GGUF re-déduit
    models_download.py      # téléchargement HF en sous-process détaché + fichier de statut auto-suffisant (progression = du(cible)/total repo)
    logging_setup.py        # StructuredLogger (correlation_id, contexte, rotation)
    auth/
      models.py             # User (+ identity_source/external_subject/last_identity_sync), Role, Group, GroupMembership, GroupRole, ApiToken
      permissions.py        # Permission (enum), décorateurs de permission
      store.py              # UserStore — méthodes statiques (dont get_by_external pour le JIT fédéré)
      groups.py             # GroupStore — groupes, membres, admins de groupe
      routes.py             # auth_bp : /login (+ /auth/oidc/*, /auth/proxy/login), /logout, /admin/users, /admin/groups, /account/tokens
      rate_limit.py         # login_rate_limiter — anti-bourrinage des connexions (C3.3), singleton process
      api_tokens.py         # jetons d'API personnels tia_ (sha256 en base, Bearer sur les routes ⭐) — chantier identité lot 4
      identity/             # chantier identité d'entreprise (docs/GESTION_IDENTITE.md) — backends enfichables
        base.py             # FederatedIdentity, IdentityUnavailable, PasswordBackend (contrat des 3 issues)
        __init__.py         # get_password_backend / get_identity_backend (dispatch auth.backend, jamais de repli silencieux)
        local.py            # LocalBackend — comptes locaux (défaut historique, extrait à l'identique)
        oidc.py             # connecteur OIDC (Authlib PAR APP, PKCE) — lot 1 ; différé (authlib optionnel)
        proxy.py            # connecteur proxy de confiance (Remote-User, garde adresse socket) — lot 3
        ldap.py             # connecteur LDAP/AD (LDAPS, escape_filter_chars, codes AD) — lot 2 ; différé (ldap3 optionnel)
        mapping.py          # mapping groupes→rôle (PUR, commun oidc/proxy/ldap) — premier match, default deny|viewer
        jit.py              # provisionnement JIT (rapprochement (source,subject), rôle REMPLACÉ, veto is_active local)
    jobs/
      models.py             # Job, JobState (20 états)
      store.py              # JobStore — méthodes statiques
      filesystem.py         # JobFilesystem — arborescence disque par job ; observateurs d'écriture par chemin exact (add_write_listener / notify_written) pour les données DÉRIVÉES d'un fichier — un observateur en échec ne casse jamais l'écriture
      artifact_store.py     # synchronisation base↔disque des fichiers de jobs (backend pg, cf. docs/STOCKAGE_PARTAGE_JOBS.md)
      timing_store.py       # JobTimingStore — historique des durées réelles (modèle de temps calibré machine)
    job_cards/              # FICHES de réunion (docs/DISCUTER_REUNIONS.md § 2.3, lot A) : projection COURTE du contexte, table job_cards — donnée DÉRIVÉE de context/meeting_context.json + participants.json, jamais de transcription ni de termes suspects
      projection.py         #   PUR : project_card (date analysée sinon date d'import, règle « confidentiel » — dans le doute confidentiel —, sujet/objectif/ordre du jour validés sinon suggérés, abrégé ≤ 800 car. de la synthèse EFFECTIVE, décisions/actions bornées) + source_fingerprint ; « étape 4 enregistrée » = clé meeting_type présente (posée par MeetingContextManager.save() seul)
      models.py / store.py  #   JobCard (FK ON DELETE CASCADE + cascade ORM : SQLite n'applique pas les clés étrangères) ; JobCardStore.refresh idempotent par empreinte (fichier absent ICI ou illisible ⇒ skipped, jamais de fiche vidée), for_jobs (identifiants DÉJÀ filtrés par list_for_user), rebuild_all, prune_orphans
      hooks.py              #   accroche sur JobFilesystem.save_json (le SEUL point commun des ~10 sites qui réécrivent le contexte ; RefineStore.restore_version prévient aussi) + rattrapage au démarrage du process qui exécute la file ; pas d'accroche sur le pull pg (la fiche vit en base) — MAIS tout recalcul qui ne suit pas une écriture locale passe par rebuild_for_config (tire context/ d'abord : un cache local périmé a déjà failli déclasser une fiche confidentielle)
    ask_meetings/           # « DISCUTER AVEC MES RÉUNIONS » (docs/DISCUTER_REUNIONS.md, lot B) — demandes consommées par le WORKER, JAMAIS d'appel LLM depuis le web
      models.py / store.py  #   ask_requests (waiting→running→done|failed, claim = UPDATE conditionnel rowcount==1, portable PG/SQLite), ask_turns (mémoire courte par utilisateur, rétention 30 j), ask_turn_citations (FK jobs CASCADE ; événement ORM before_delete sur Job supprime les tours qui citent la réunion) ; AskValidationError = saisie refusée AVANT écriture (vide / trop longue / niveau / cible)
      candidates.py         #   les réunions qu'une demande a le DROIT de voir, dans l'ORDRE : list_for_user → confidentiel exclu sauf demande → en cloud propriétaire dans un groupe interdit + connecteurs non autorisés → (présélection ensuite)
      prompting.py          #   PUR : fiches numérotées [1], [2]… (jamais des UUID), blocs des 3 niveaux, build_messages, verify_citations = garde APRÈS la LLM (numéro hors liste RETIRÉ ; aucune citation ⇒ escalade)
      worker.py / sources.py #  AskWorker.process : filtres → try_acquire_llm (borné, sinon demande remise en attente) → prepare_llm (partagé avec refine) → chat_completion → niveaux 1→2 automatique, 3 sur demande (cible revérifiée visible) → tours + audit job_ask_meetings (compteurs, jamais la question) ; process_next = une itération (fail_stale + claim). sources = synthèse EFFECTIVE et SRT effectif lus sur le disque du worker (pull ciblé en pg)
      messages.py           #   textes de service fr/en/de/es/it/pt choisis par la LOCALE DE LA REQUÊTE (pas la langue d'une réunion)
      actions.py            #   PUR : vue « Mes actions » (responsable = texte avant le premier « : » suivi d'un espace, « 14:00 » exclu ; groupes par réunion ou par responsable, graphies regroupées)
    search/                 # PRÉSÉLECTION PURE (aucune base, aucune LLM, n'importe pas workflow/) : text.py (fold NFD+casefold, tokens ≥ 3 car., mots-outils 6 langues, same_word racine 5 car.) ; preselect.py (CardDoc, score par champ pondéré titre/sujet/participants > objectif/odj/décisions/actions > type/abrégé, bonus de date jour/mois, tri score puis date, double plafond fiches/tokens ≈ car./4, sans score ⇒ les plus récentes)
    ingestion/              # RÉUNIONS côté cœur (vagues 2-5 + suites) — l'autre bout de la frontière /v1/audio/ingest
      models.py / store.py  # MeetingImport — mapping artefact externe → job, get-or-create IDEMPOTENT (ADR-001 D2)
      manifest.py           # manifeste participants (v1 fenêtres, v2 pistes `track_<id>`) — validation STRICTE tout-ou-rien
      manifest_turns.py     # tours de parole DEPUIS le manifeste (+ sub_by_pid lot B2 : sous-voix PISTE_<pid>_Sn)
      session_models.py / session_store.py / session_states.py  # meeting_sessions/runners : machine d'états PURE,
                            #   claim SKIP LOCKED (SEUL endroit où la référence sort déchiffrée), baux, backoff
      meeting_ref_crypto.py # chiffrement Fernet enc1: des références/codes de réunion (⚠ revue sécurité Opus 5)
      runner_provisioning.py # bouton « Activer » 1-clic (compte svc-runner, jeton local 0600, config) + check-list vivante
      runner_kit.py         # kit « exécutant distant » : script d'installation généré (⚠ contient un jeton — revue sécurité)
      live_captions.py      # suivi en direct PROVISOIRE (live/captions.jsonl plafonné, n monotone, troncature annoncée)
                            # (web/connector_test.py = tests de CONNEXION des identités
                            #  plateforme : Zoom OAuth, Entra ID, Google JWT-bearer — réseau
                            #  injecté, verdicts qui rappellent les pannes MUETTES)
    queue/
      allocator.py          # GPUAllocator — réservations GPU atomiques par job/phase + verrou LLM + PID tracking
      store.py              # QueueStore — file persistante, priorités, pause/reprise, aging
      scheduler.py          # QueueScheduler — dispatch en arrière-plan selon capacité/calendrier ; `_ask_tick` (ask_fn injectée par l'exécuteur) traite UNE demande « Discuter avec mes réunions » à la fois dans son propre thread, sans bloquer la file
      calendar.py           # SchedulingCalendar — pause_queue, limit_concurrency, force_gpu
      routes.py             # /admin/queue, /admin/schedule, /api/queue/*, /api/schedule/*
      notify_listener.py    # réveil instantané du scheduler via PostgreSQL LISTEN/NOTIFY (Phase B)
      wait_estimate.py      # temps d'attente estimé des jobs en file (cumul calibré machine)
    workflow/
      states.py             # WorkflowState.compute_statuses()
      steps.py              # WORKFLOW_STEPS (9 étapes)
      progress.py           # WorkflowProgressReporter — progression UI persistée dans jobs.extra_data_json["workflow_progress"]
      runner.py             # WorkflowRunner — FAÇADE d'exécution (346 l. après B1) : délègue aux phases via le registre, infrastructure injectable (gpu/progress keyword-only)
      phases/               # B1 : les 11 phases extraites du runner (transcription, diarization, correction, final_review, multi_stt_review, quality, export, refine, summary, summary_llm, summary_stt) + __init__.py = REGISTRE (PhaseSpec, phases.get())
      outcomes.py           # B0 : PhaseOutcome/OutcomeKind — le résultat TYPÉ inter-couches (l'exécuteur décide sur outcome.kind)
      checkpoints.py        # B2 : CheckpointManager — push durable AVANT marqueur de phase (reprise fiable)
      cancellation.py       # B2 : CancellationToken — annulation coopérative du pipeline
      resume.py             # reprise mi-parcours : PIPELINE_PHASES, artefacts non ambigus, empreintes sha256 (goldens B1)
      profiles.py           # profils de traitement (get_profile/profile_for_job) — quelles étapes chaque profil exécute
      profile_availability.py # disponibilité des profils pour l'UI (Phase 6)
      speaker_projection.py # B1 : projection locuteurs — service PUR ; merge_llm_suggestions normalise les termes douteux à l'ENTRÉE (llm_parsing.normalize_suspect_terms : « A / B » tranché par la transcription rapide ou scindé, mentions ≠ variantes — mesure 2026-11-02, 0 prompt touché)
      speaker_manifest.py   # projection manifeste participants × diarisation → suggestions étape 5 (rooms « micro partagé »)
      animator_hint.py      # suggestion d'animateur d'après le RÔLE ANNONCÉ (vocabulaire fermé ×5 langues) → bouton étape 5 ; PUR, proposé jamais coché ; le chemin statistique « forme des tours » a été essayé puis retiré (corpus réel : ne se déclenche jamais)
      track_fusion.py       # vague 5 lot B : fenêtres→intervalles STT (levier de coût), fusion par tri, chevauchements protégés du multi-STT
      gpu_phase.py          # B1 : réservation/session GPU d'une phase (GPUSession, _should_use_remote_stt)
      agent_workspace.py    # scratch HORS dépôt des agents opencode (stage/write_input/verify_and_restore_sources)
      srt_editor.py         # parsing/écriture SRT de l'éditeur intégré (chunks, révisions)
      timing_model.py       # modèle de temps CALIBRÉ MACHINE — source unique des estimations de durée ; les étapes LLM (summary, correction, final_review, type_fields) sont historisées sous une clé `@cloud` distincte quand la LLM est cloud (stage_key) — jamais mélangées avec les mesures locales ; `config=` passé par les appelants (règle n°3)
      timing_service.py     # façade du modèle de temps : profil → étapes → estimation
      type_field_extraction.py # extraction LÉGÈRE des champs sur-mesure d'un type (logique pure)
      concurrency_profile.py # profil de concurrence du workflow + observabilité du goulot
      refine_store.py       # RefineStore — chat d'affinage : historique refine/chat.json, demande request.json, versions/v<N>/ (snapshots restaurables), extract_proposal (label contractuel tolérant)
      refine_llm.py         # Appel LLM DIRECT du mode discuss (build_discuss_messages + chat_completion : /v1/chat/completions, thinking désactivé, filtre <think>) ; message_text = content chaîne OU liste de parts (Mistral : thinking + text → parts text seules)
      llm_readiness.py      # ensure_llm_ready/llm_running_before_phase : règle UNIQUE « LLM prête ? » des phases ; en CLOUD une seule reprise puis échec explicite (jamais vram_wait), en local/distant inchangé
      multi_stt_review.py   # Multi-STT ciblé — LOGIQUE PURE (sélection/arbitrage/application) ; l'orchestration vit dans phases/multi_stt_review.py (workflow.multi_stt, ON par défaut depuis 0.3.4, best-effort)
      transitions.py        # logique lancement / annulation / reprise ; statuts d'exécution (queued/running/waiting_vram/terminal) + mark_execution_waiting_vram()
    audio/
      analyzer.py           # AudioAnalyzer (ffprobe)
      converter.py          # AudioConverter (ffmpeg)
      preflight.py           # AudioPreflightAnalyzer — pré-diagnostic acoustique (RMS, SNR, bande passante, clipping, flags)
      vad.py                # SileroVAD — détection de parole via faster_whisper
      vad_adaptive.py       # AdaptiveVADConfig — seuils VAD selon qualité audio
      scene_analyzer.py     # AudioSceneAnalyzer — orchestrateur subprocess analyse de scène
      _scene_analysis_worker.py # Worker subprocess : pipeline RMS→flatness/ZCR→pitch YIN (librosa)
      scene_filter.py       # AudioSceneFilterService — silence optionnel des zones non vocales sans décaler les timestamps
      diarization_pcm.py    # DiarizationPcmPreparer — cache WAV PCM 16 kHz mono réservé à pyannote, timeline vérifiée
      denoise.py             # AudioDenoiseService — débruitage ffmpeg expérimental (afftdn, désactivé par défaut)
      normalization.py       # AudioNormalizationService — normalisation ffmpeg optionnelle, auto-loudnorm si RMS < seuil, weak_voice
      source_separation.py  # SourceSeparationDecider + SourceSeparationService — separation vocaux/instrumentaux (demucs, désactivé par défaut)
      acoustic_metrics.py   # métriques acoustiques par fenêtre (numpy/scipy seuls)
      dnsmos_scorer.py / squim_scorer.py # scoring perceptif DNSMOS P.835 ; SQUIM torchaudio (choix de device via l'inventaire GPU)
      difficulty_map.py     # carte de difficulté par fenêtres (nourrit le multi-STT ciblé)
      excerpts.py           # AudioExcerptService — extraits audio à la demande (contexte lexique, clips)
    stt/
      base_transcriber.py   # BaseTranscriber (ABC)
      cohere_transcriber.py # CohereTranscriber — Cohere ASR (AutoModelForSpeechSeq2Seq, numpy array)
      whisper_transcriber.py# WhisperTranscriber — faster-whisper large-v3 qualité
      granite_transcriber.py# GraniteTranscriber — IBM Granite Speech 4.1 2B expérimental
      parakeet_transcriber.py# ParakeetTranscriber — NVIDIA Parakeet TDT 0.6B v3 expérimental (NeMo, auto-détection langue, timestamps natifs)
      voxtral_transcriber.py# VoxtralTranscriber — Mistral Voxtral Mini 3B expérimental (Apache-2.0, non-gated, langue forcée nativement, mistral-common)
      kroko_transcriber.py  # KrokoTranscriber — Kroko-ASR zipformer2 streaming par langue (sherpa-onnx, CPU PUR : vram_mb=0, aucune réservation GPU ; conteneur .data extrait au 1er chargement)
      moss_transcriber.py   # MossTranscriber — MOSS-TD 0,9B expérimental : ASR+locuteurs+timestamps UNE PASSE (Apache-2.0) ; worker subprocess Transformers 5 isolé (moss_site), garde d'omission silencieuse gap_alert_s
      _moss_worker.py       # Worker MOSS (PYTHONPATH → moss.moss_site ; 2 modes : fichier entier / tours pyannote batchés)
      anti_hallucination.py # Détection/réduction boucles répétitives ASR
      lexicon_hotwords.py   # Construction hotwords Whisper depuis lexique de session (option expérimentale)
      contextual_biasing.py # Trie/LogitsProcessor expérimental Cohere depuis lexique de session
      forced_alignment.py   # Alignement CTC natif torchaudio optionnel
      speaker_realignment.py# Réalignement locuteur/ponctuation au niveau mot
      reliability.py          # SegmentReliabilityScorer — scoring fiabilité post-STT (ok/suspect/degrade)
      corpus.py               # Corpus difficulté↔qualité par segment (brique 2 calibration) : difficulty_for_range/build_segment_corpus/summarize_corpus (purs)
      registry.py           # C1 : REGISTRE unique des moteurs STT (SttBackendDescriptor : build/vram_mb/catalog/required_model) — chaque backend déclare son DESCRIPTOR dans son module ; factory/VRAM/catalogue/schéma verrouillés par tests/contracts/test_stt_backend_contract.py
      transcriber_factory.py# façade du registre — create_transcriber()/local_builders()/get_backend_vram_mb()
      cohere_tf5_transcriber.py / _cohere_tf5_worker.py # variante Cohere sous Transformers 5 (worker subprocess isolé)
      transcription.py      # Transcriber — chunking pyannote/30s + alignement + realignment + _cleanup_transcription_segments() (artefacts + micro-segments)
      base_diarizer.py      # BaseDiarizer (ABC) — interface commune + méthodes partagées (cache, clips, embeddings, fingerprint)
      diarization.py        # DiarizerService(BaseDiarizer) — backend pyannote + preload audio + batch sizes + cache PCM optionnel + hook progress logué + exclusive_speaker_diarization + pipeline_params expérimentaux + checkpoints
      sortformer_diarizer.py# SortformerDiarizer(BaseDiarizer) — NVIDIA Sortformer 4spk v2.1 expérimental (NeMo, language-agnostic, max 4 locuteurs, chargement HF ou `.nemo` local via `_find_nemo_file`)
      nemotron_diarizer.py  # NemotronDiarizer(BaseDiarizer) — NVIDIA Nemotron 3 (≤ 8 locuteurs, non gated) via le binaire `audiocpp_cli` en SOUS-PROCESS (aucun serveur ; GPU ou CPU). NeMo PyPI ne charge pas ce modèle (encodeur RoPE) → audio.cpp. Post-traitement PUR : tours exclusifs (confiance, continuité), locuteurs fantômes rattachés au voisin, renumérotation par arrivée
      diarizer_factory.py   # create_diarizer(), get_diarizer_vram_mb(), list_available_backends() — sélection backend selon models.diarization_backend ; apply_speaker_hint() applique la fourchette de locuteurs du job (+ guard BACKEND_MAX_SPEAKERS : Sortformer ≤ 4, Nemotron 3 ≤ 8) ; « auto » (défaut 0.4.7) résolu PAR JOB par resolve_auto_backend() (PUR : Nemotron absent → pyannote ; sans token HF → Nemotron ; comptage exact → pyannote ; > 8 → pyannote ; sinon Nemotron 3) — configured_diarization_backend() = l'UNIQUE lecture de la clé
      served_runtimes.py    # SOURCE UNIQUE des moteurs STT SERVIS (qwen3asr/nemotron/voxtralrt/cohere2 : port conventionnel, modèle servi, lanceur, repli natif, gpu_mem, runtime) + runtime_present/routed_url/declared_engine — consommé par l'installateur, la page Modèles, Réglages et le doctor ; les POIDS restent dans models_catalog._SERVED_STT_SOURCES
      remote_transcriber.py # RemoteTranscriber(BaseTranscriber) — STT distant (protocole OpenAI, concurrent_safe)
      remote_diarizer.py    # RemoteDiarizer(BaseDiarizer) — diarisation distante via inference_service ; transmet la fourchette de locuteurs (_effective_speaker_params → client.diarize(speaker_params) → /infer/diarize), parité local/distant
      speaker_detection.py  # SpeakerDetector
      summary.py            # SummaryGenerator — VAD pré-transcription + backend STT configuré
    context/
      meeting_context.py    # MeetingContextManager + MEETING_TYPES (18 types) + TYPE_SPECIFIC_FIELDS (champs par type)
      participants.py       # ParticipantsManager
      invite_parser.py      # sanitize_invite()/render_invite_markdown() — brief d'invitation collé (noms via e-mails, contexte), e-mails retirés
      document_extractor.py # extract_document_text() — texte des documents présentés joints (PDF/DOCX/PPTX/TXT, images ignorées), e-mails retirés
      lexicon.py            # LexiconManager (20 catégories, variants, mentions = formes relevées JAMAIS remplacées, contexts) ; FILET DÉTERMINISTE du lexique validé (2026-11-07) : substitution_entries (formes « A / B » exclues ; verbatim=True exclut aussi les expansions de sigles), apply_validated_forms (texte rédigé), harmonize_srt (texte des sous-titres seuls, préfixe locuteur intact), harmonize_context_fields/harmonize_structured (copies pour le RENDU), count_remaining_variants, load_session_lexicon
      central_lexicon_models.py # Modèles SQLAlchemy lexiques centralisés par groupe
      central_lexicon_store.py  # Permissions, CRUD, import et périmètre job→groupe
      central_lexicon_service.py# Fusion session/LLM/central + filtrage avant correction
      central_lexicon_routes.py # Routes admin /admin/lexicons
      job_context_builder.py# JobContextBuilder — assemble job_context.yaml/json
      lexicon_audit.py      # journal d'audit des actions lexique
      meeting_type_models.py / meeting_type_store.py / meeting_type_catalog.py / meeting_type_routes.py / meeting_type_prompts.py # types de réunion PERSONNALISÉS (modèle SQL, store RBAC/quotas, catalogue fusionné 18 types+customs, API /api/meeting-types, variables de prompts) — cf. docs/archive/TYPES_REUNION_PERSONNALISES.md
    quality/
      audio_quality.py      # AudioQualityEvaluator — décision Cohere/Whisper selon diagnostics
      quality_report.py     # QualityReporter (16 checks, score /100)
      srt_checks.py         # Checks sur le SRT
      lexicon_checks.py     # Checks sur le lexique
      review_points.py      # Points de relecture
      light_report.py       # contrôle qualité LÉGER (profils srt_*) — invariants de base du SRT
    exports/
      package_builder.py    # PackageBuilder — ZIP final (inclut le rapport DOCX)
      docx_report.py        # DocxReport — rapport Word pro adapté au type : extraction structurée (décisions/actions/votes…),
                            #   champs type-spécifiques, quorum CSE auto ; FAÇADE (ré-exporte style+srt) — golden tests/test_docx_report_golden.py
                            #   rôles/fonctions des participants harmonisés AU RENDU sur le lexique validé (context/lexicon.apply_validated_forms : variante → forme, mot entier ; participants.json intact — mesuré 29/65 jobs réels)
      docx_style.py         # helpers de STYLE extraits (vague 0) : palette, libellés FR/EN, thèmes (_DocxTheme), XML bas niveau, formats, gras markdown
      docx_srt.py           # parsing SRT pur texte (blocs, locuteurs, durée) — réutilisable hors DOCX
                            #   generate_docx_report(job_id, jobs_dir, output_path). Exclu de mypy (python-docx sans stubs).
    gpu/
      inventory.py          # B3 : L'UNIQUE sonde GPU de l'arbre — snapshot() -> tuple[GpuState,...] + legacy_gpu_info() (VRAMManager, GPUAllocator, system_status, squim, refine_llm délèguent tous ici ; panne de sonde = inventaire vide, carte illisible ignorée)
      kill_patterns.py      # B3 : patterns de préemption uniques (kill_patterns_from_config + matches_kill_pattern, protection NEVER_KILL Ollama) — même clé de config, plus deux copies divergentes
      vram_manager.py       # VRAMManager — orchestration cycle GPU + recalage VRAM mesuré au 1er load (Ollama /api/ps)
      gpu_session.py        # GPUSession — context manager
      llm_backend.py        # LLMBackend (script/ollama/http/cloud) + cycle de vie unifié unload()/is_loaded()/measured_vram_mb() ; CloudLLMBackend = passe-plat vers un fournisseur externe (Bearer par variable d'env ; disponibilité = GET /models avec la clé, un 404 = « le serveur répond » pour un fournisseur sans liste ; probe_models(measure_key_requirement=True) = second GET sans clé pour le doctor ; aucune VRAM) ; cf. docs/LLM_BACKENDS.md, docs/LLM_CLOUD.md
      llm_footprint.py      # empreinte VRAM DÉRIVÉE (poids réel du fichier + KV calculé archi×contexte) — jamais de taille en dur
      llm_prelaunch.py      # lot 2 : pré-lancement opt-in de la LLM à l'étape analyse (sous verrou LLM, jamais de préemption)
      opencode_runner.py    # OpenCodeRunner — exécute opencode CLI (prompts → prompt_locator.py, parsing pur → llm_parsing.py, vague C2)
      opencode_setup.py     # find_opencode_binary() + ensure_local_provider() — config opencode.json fiable/idempotente
      opencode_remediation.py # panne opencode RECONNUE → cause nommée → bascule automatique vers un v2 DE CONFIANCE (auditée, annulable) ; HARD_FAILURE_KINDS
      opencode_smoke.py     # test RÉEL opencode → LLM → texte (appel d'outil forcé), partagé doctor / écran « LLM d'arbitrage »
      arbitrage_endpoint.py # SOURCE UNIQUE hôte/port/URL de la LLM d'arbitrage (+ arbitrage_root_url = schéma http/https d'api_base, arbitrage_auth_headers = Bearer de workflow.arbitration_llm.api_key_env hors cloud — sondes, appel direct, opencode) + prédicats is_ollama_backend / is_remote_arbitrage / is_cloud_backend (services.backend: cloud ⇒ distante : ni lancement, ni VRAM, ni chien de garde d'inactivité) + describe_arbitrage_endpoint (journaux)
      _port_utils.py        # is_port_open() partagé entre vram_manager et llm_backend
      cuda_visible.py       # parse_cuda_visible_devices(), to_visible_device_index(), to_nvidia_smi_gpu_index()
      stt_vram_planner.py   # SttVramPlanner — pré-check VRAM (fraction×total vLLM) + relocalisation GPU
      stt_engine_supervisor.py # SttEngineSupervisor — cycle de vie A/B/C des moteurs STT distants (+ /engines/ensure)
      stt_instance_planner.py # plan_stt_instances() PUR — instances STT servies par carte (VRAM − LLM − marge, §2.9)
      hardware_advisor.py   # cartes de préconisation matériel (page /admin/hardware) — scan GPU vs config
    inference/
      client.py             # InferenceClient — service Flask distant (diarize/voice-embed, /capabilities, /engines/ensure)
      asr_client.py         # AsrClient — endpoint OpenAI /v1/audio/transcriptions (vLLM/SGLang, non hardcodé)
      resource_status.py    # remote_requirements(), assess_admission() (§7.2), summarize_capabilities()
      resource_gate.py      # prepare_remote_resources() — pré-vol admission + auto-lancement STT
    notifications/
      __init__.py
      mailer.py             # EmailConfig, build_email_config(), send_job_notification_async(), send_admin_vram_alert_async() — SMTP fire-and-forget daemon thread
      admin_alerts.py       # get_admin_emails() + alert_admin_vram_wait() — alerte ADMIN « job en attente de VRAM » (e-mail + log WARNING), best-effort
      job_facts.py          # faits d'un job pour les emails (type détecté, locuteurs, durée, estimé/réel)
    services/
      job_executor.py       # JobExecutorService — worker interne (thread) + _notify() hook email après COMPLETED/FAILED
      job_service.py        # JobService
      pipeline_service.py   # PipelineService — preflight, scene, quality refresh, source sep, filter, denoise, norm avant STT
      config_service.py     # ConfigService
      execution.py          # B0 : ExecutionMode/ExecutionCommand — décisions typées de l'exécuteur
      pipeline_sequence.py  # B2 : l'UNIQUE table de séquencement des étapes du pipeline
      pipeline_admission.py # B2 : estimation VRAM d'admission d'un traitement
      pipeline_config.py    # B2 : config effective d'un traitement (mode, garde qualité, lexiques)
      pipeline_remote_gate.py # B2 : pré-vol des ressources distantes (admission §7.2 + auto-lancement STT)
      llm_cloud_guard.py    # rempart WORKER de la LLM cloud (job enfilé avant une interdiction ⇒ refus explicite : FAILED / summary_llm_failed cloud_refused / tour assistant) + record_cloud_provenance après succès
      pipeline_steps/       # B2 : les étapes audio extraites (preflight, canonical_audio [lot 2, opt-in], scene_analysis, scene_filter, denoise, normalization, source_separation)
    audit/
      models.py             # AuditAction + AuditLog (SQLAlchemy)
      store.py              # AuditStore — log(), query(), count(), purge_expired()
      decorator.py          # audit_log() + @audit_action — capture auto current_user + IP
      routes.py             # audit_bp : /admin/audit (filtres + export CSV)
    benchmarks/
      stt_concurrency_estimator.py # estimateur de concurrence STT — projette le débit local depuis un bench_audio (cf. docs/BENCHMARKING.md)
    voice/
      models.py             # SQLAlchemy voix enregistrées, consentements, profils, matches, audit
      store.py              # VoiceStore — périmètre groupe, consentements, profils, audit
      embedding.py          # Empreintes vocales pyannote + sérialisation/cosine
      enrollment.py         # Génération profil depuis audio de référence avec suppression source par défaut
      matching.py           # Matching job→voix connues depuis clips locuteurs, suggestions validables
      routes.py             # voice_bp : /admin/voices + consentements + vectorisation
      consent_form.py       # PDF vierge de consentement (sans dépendance) — texte + nom de fichier bilingues fr/en (suit la locale UI) ; form_version = clé de consentement, non localisée
    web/
      blueprint.py          # LE Blueprint("web") unique — chaque module de routes l'importe et y accroche les siennes (A2)
      routes.py             # câblage transverse SEUL : filtres state_label/state_badge, context processor VRAM, hooks pg pull/push des fichiers de jobs
      pages_routes.py       # pages HTML : accueil, wizard (job_wizard + helpers de vue), résultat, /system, suppression
      wizard_api.py         # API du parcours : upload, analyze, summary, speaker-hint, meeting-invite (+documents), context, participants, speakers/*, profile
      lexicon_api.py        # API lexique de session : save, promote, debug, available-/selected-lexicons
      processing_api.py     # API traitement : process/cancel, status (+ETA), reprocess, quality, export, /api/resources/status (cache court), /api/system/status
      downloads_api.py      # téléchargements : SRT, package ZIP, audio, DOCX, extraits audio, clips locuteurs
      refine_api.py         # chat d'affinage : submit, chat (polling), render-options, revert
      ask_routes.py         # « Discuter avec mes réunions » : page /meetings/ask, POST /api/meetings/ask (écrit la demande, 202, submit_ask), GET /api/meetings/ask/<id> (interrogation, réunions citées RELUES à travers list_for_user), history ; page /meetings/actions (sans LLM). JAMAIS d'appel LLM ici
      editor_routes.py      # éditeur SRT intégré : state (un appel), draft (verrou optimiste 409), save (snapshot pool commun), stream Range, peaks — cf. docs/archive/EDITEUR_SRT_INTEGRE.md
      admin_routes.py       # /admin/config (formulaire + YAML + prompts), /admin/maintenance (backups/planification/restore), /admin/models (+ /ollama-activate : bascule du modèle Ollama — config + opencode, pull si absent), /admin/hardware (préconisations matériel, apply multi-instance STT), /admin/first-run-status (fragment checklist premier démarrage, 204 = tout vert)
      health_routes.py      # /health, /ready, /metrics (Prometheus)
      first_run.py          # bilan de premier démarrage (accueil admin) : compose les MÊMES sources que les pages de réparation (catalogue Modèles, checks doctor légers, inventaire GPU/nœuds) — faits structurés, rédaction dans _first_run_checklist.html
      job_access.py         # contrôle d'accès jobs PUBLIC partagé : get_job_for_api, require_job_access, can_manage_queue_job
      request_helpers.py    # json_body (corps JSON typé/tolérant), clean_job_title, audit_origin_from_url
      lexicon_views.py      # vues lexique partagées wizard/API : promote_*_view, enrich_lexicon_context_audio, resolve_context_audio_range
      served_stt_views.py   # moteurs STT servis côté web : lignes de la page Modèles, provision_backend/auto_provision (runtime requis, poids = avertissement) — admin_routes ne porte que les routes
      refine_shared.py      # état d'affinage partagé refine_api/éditeur : refine_running, refine_store_for
      maintenance_service.py # orchestration LÉGÈRE de la page Maintenance (listing archives, lancement backup en sous-process détaché, garde anti path-traversal)
      ui_labels.py          # libellés FR des états de job (filtres Jinja state_label/state_badge) — JAMAIS d'état brut à l'écran
      i18n.py               # i18n INTERFACE (Flask-Babel) : select_locale (?lang > user.locale > Accept-Language > défaut), init_app, route /i18n/messages.js
      i18n_js.py            # catalogue des chaînes JS (window.I18N) — même source gettext ; JS_MESSAGES enrichi vague après vague
      prompt_files.py       # édition web des prompts LLM (liste FERMÉE de 3 fichiers, .bak, atomique) + scripts en LECTURE SEULE (décision sécurité) ; LANGUE-AWARE : édite configs/prompts/<lang>/ selon la locale UI (racine pour fr) ; libellés lazy_gettext
      config_form.py        # spec déclarative du formulaire /admin/config ; libellés/aides marqués lazy_gettext (résolus à la locale UI ; logique = path/type/options)
      templates/            # base.html (navbar à menus déroulants) + templates par étape ; wizard/_step_*.html = les 9 étapes du wizard (includes AVEC contexte, statuts hoistés dans job_wizard.html)
      static/css/           # transcria.css (tokens + composants — docs/archive/REFONTE_UI.md ; pas de styles inline)
      static/js/            # wizard.js, wizard-api.js, lexicon_hints.js (étape 6 : aperçu du sens « variante → forme : N occurrences » sur la transcription rapide embarquée, bouton d'échange terme/variante, avertissements = règles du filet), srt_editor.js, meeting_types.js + <page>_page.js (JS extrait des templates — A3). RÈGLE : zéro logique JS inline dans un template (ratchet scripts/audit_front.py) — données Jinja via init window.X = …|tojson d'une ligne ou îlot <script type="application/json"> ; chaînes traduites via t() (msgid déclarés dans transcria/i18n/js_catalog.py) ; toute URL en littéral est gardée par tests/test_js_api_contract.py
  inference_service/        # Service Flask « nœud de ressources » (diarize/voice-embed in-process A/B/C)
    app.py                  # create_app() + garde clé API sur /infer/* et /engines/*
    engine.py / diarize_engine.py # moteurs in-process (CAS A/B/C, idle-offload)
    capabilities.py         # build_capabilities() (pur)
    routes/                 # health, capabilities, engines (/engines/ensure), voice_embed, diarize
  connector_service/        # Service des connecteurs de réunion — récepteurs Flask (comme inference_service) + cœurs de capture ASYNC
                            # cf. docs/TEMPS_REEL_REUNIONS.md, docs/BOT_REUNION.md, docs/adr/ADR-001
                            # ⚠ CONTRAT D'IMPORTS : le cœur `transcria/` n'importe JAMAIS ce paquet (lint-imports). Ce qui doit
                            #   remonter jusqu'à l'UI passe par de la DONNÉE — cf. transcria/data/meeting_connectors.yaml.
    app.py / service.py     # app Flask multi-plateforme pilotée par config (opt-in : plateforme inactive = aucune route)
                            #   + boucle de service async (`python -m connector_service`)
    receivers.py            # points d'entrée webhook (Zoom, Teams, Visio) — ⚠ Teams : répondre 202 AVANT toute validation
    signatures.py           # signatures entrantes (Zoom webhook) + JWT Meeting SDK (HS256, stdlib)
    providers/              # récupération POST-réunion par plateforme (zoom, teams, meet, visio)
    fetchers.py / ingest.py / reconciler.py / bridge.py  # téléchargement → job TranscrIA
    contract.py / transports.py  # interfaces des plateformes et des transports (segrégation ADR-001)
    oauth.py / http_defaults.py / net_proxy.py  # jetons plateformes, réglages HTTP, proxy d'entreprise
                            #   ⚠ net_proxy.py existe parce que le client LiveKit honore `http_proxy` mais IGNORE `no_proxy`
    health.py / fakes.py    # sonde de santé ; doublures utilisées par les tests
    live/                   # capture TEMPS RÉEL : transports (livekit, rtms, meet_media, teams_rtm, zoom_sdk),
                            #   façade STT (facade_stt.py), démultiplexage par locuteur ;
                            #   timeline.py (vague 5 : continuité d'échantillons par flux, écriture DISQUE mix+pistes)
                            #   + recorder.py (RecordingTee : mixage + pistes séparées + registre → manifeste v2)
    runner/                 # meeting-runner (vague 4) : SEUL composant à voir Docker — tire les intentions
                            #   du portail (claim/events/result/captions), lance un conteneur par session (config,
                            #   commands PURS [_MACHINE_ENV : JITSI_XMPP_*/LIVEKIT_*/ZOOM_* relayés, jamais argv]
                            #   + daemon testé avec portail et lanceur injectés) ; unité systemd via la phase
                            #   installeur `connectors` (+ maintenance.cli create-runner-token)
    bot/                    # bots participants — cli.py (navigateur headless Jitsi), zoom_sdk.py (SDK natif),
                            #   visio.py (client LiveKit auditeur caché, lot V1) ; _workflow.py = socle COMMUN
                            #   (ingestion au job, BOT_EVENTS=json, captions du direct — une correction sert les 3)
    # --- Briques cloud PURES (aucun réseau ici : c'est ce qui les rend testables sans compte) ---
    teams_graph.py          # abonnements Microsoft Graph : construction, durées (max 4320 min), notifications, cycle de vie
    graph_validation.py     # identité de l'émetteur des notifications (`appid` v1 / `azp` v2)
    meet_events.py          # abonnements Google Workspace Events + lecture CloudEvents (binaire) — PUR
    workspace_events_client.py # RÉSEAU des abonnements : create (validateOnly !), list (filtre OBLIGATOIRE), patch, reactivate
    meet_api_client.py      # RÉSEAU Meet REST : code de réunion → spaces/… (l'abonnement vise l'ESPACE, pas le code)
    meet_poller.py          # file Pub/Sub → ingestion ; décide QUOI acquitter (sans objet = acquitté, échec = NON)
    meet_keeper.py          # exécutant du renouvellement (7 j max ; un abonnement EXPIRÉ est perdu, pas renouvelable)
    pubsub_pull.py          # Pub/Sub en mode PULL (REST) — aucun port entrant ; décide QUOI acquitter
    subscription_renewal.py # règle COMMUNE de renouvellement Teams/Meet (deux politiques)
    subscription_keeper.py  # ordonnanceur qui l'applique (plusieurs abonnements, échecs, délais) — `plan()` pur et synchrone
    jwt_crypto.py           # RS256 : VÉRIFIE les `validationTokens` Graph (liste blanche d'algorithmes). Ne signe rien —
                            #   la signature des assertions Google est le travail d'oauth.py, qui la délègue à `google-auth`
  jobs/                     # Données runtime (1 sous-répertoire par job)
  configs/
    prompts/                # Prompts LLM (summary, correction, final_review, refine_{discuss,apply}) — placeholders abstraits, JAMAIS d'extrait réel de transcription ; summary porte {{TYPES_REUNION}}/{{INDICES_TYPES}}/{{CHAMPS_EXTRACTION_TYPE}} substitués à l'exécution
  gates/                    # BANCS DE GATES AUTOMATISÉS des bots (2026-07-31) — rejouent une
                            #   réunion RÉELLE sur une stack auto-hébergée, sans humain :
    gate_visio_publisher.py #   publie un fichier audio dans une room LiveKit (participant nommé)
    gate_jitsi_publisher.py #   idem en NAVIGATEUR (Chromium + micro factice ; Jitsi headless ne
                            #   crée aucune piste seul → createLocalTracks + useAudioStream)
                            #   Scénarios : solo / salle (2 voix, 1 micro) / multi (parole
                            #   simultanée) — validés jusqu'au DOCX ; cf. docs/VISIO_ZOOM_RUNNER.md
  scripts/
    bootstrap_config.py     # Génère config.yaml depuis config.example.yaml + auto-détection
    doctor.py               # Préflight GPU-free (cf. transcria/diagnostics/doctor.py) — wrapper CLI mince
    setup_docker_gpu.sh     # Active l'accès GPU Docker (nvidia-container-toolkit + spec CDI) ; --check
    docker_quickstart.sh    # Turnkey : prérequis + génération config/.env + build + compose up + /health
    launch_arbitrage.sh     # Lance le backend LLM local configuré (llama-server par défaut)
    stop_llm_backend.sh     # Arrêt générique par port, PID file ou pattern explicite
    stop_arbitrage_llm.sh   # Wrapper d'arrêt standard de la LLM d'arbitrage
    stop_qwen.sh            # Wrapper legacy vers stop_arbitrage_llm.sh
    stop_qwen_vllm.sh       # Wrapper legacy vLLM via stop_llm_backend.sh
    check_arbitrage_llm.sh  # Diagnostic : modèle actif, test d'inférence, cohérence config
    setup_opencode.py       # Configure opencode.json (provider local) de façon idempotente — cf. opencode_setup.py
    README.md               # CARTE du répertoire : racine = API (ne pas déplacer), gates/, bench/
    gates/                  # Vérifications MANUELLES en conditions réelles (bot Jitsi/Zoom, LiveKit) — jamais en CI
    bench/                  # Bancs d'essai & analyse : bench_audio.py (matrices), bench_analyze/bench_eval,
                            #   corpus (prepare_reference_windows, extract_reference_docx), charge (load_test)
    _stt_serve_lib.sh       # Lib commune des lanceurs STT (moteur non hardcodé : STT_ENGINE vllm|sglang|custom)
    launch_stt_cohere.sh / launch_stt_whisper.sh / launch_stt_granite.sh # Lanceurs moteurs STT (vLLM par défaut)
    launch_stt_qwen3asr.sh / launch_stt_nemotron.sh # Lanceurs runtimes servis audio.cpp (STT_FAMILY, STT_GPU/STT_PORT)
    plan_stt_instances.py   # plan [--apply] multi-instance STT (même moteur que /admin/hardware)
    stop_stt.sh             # Arrêt par port via ss (groupe de process), liste STT_STOP_PORTS
    test_stt.sh             # Smoke endpoint STT (auto-convertit MP3→WAV)
    smoke_remote_stt.py     # Smoke E2E RemoteTranscriber contre un vrai serveur STT
  tests/                    # modules test_*.py + E2E (mocks GPU/LLM majoritaires) — 2500+ tests
    conftest.py
    test_e2e_workflow.py    # Test E2E complet avec GPU réels
    test_mailer.py          # 20 tests — EmailConfig, templates, async dispatch, modes SMTP
    test_web_helpers.py     # 13 tests — helpers web (audio diagnostic, lexique, locuteurs)
    E2E_README.md
  docs/
    INSTALL.md              # Guide d'installation (install.sh, venv, modèles, systemd)
    TECHNICAL.md            # Architecture, flux de données, API REST, pipeline GPU
    DATA_MODEL.md           # États, transitions, arborescence disque par job
    CONFIG_REFERENCE.md     # Référence complète des paramètres config.yaml
    SERVICE_RESSOURCES_GPU.md # Inférence distante v1 : topologies, autonomie VRAM STT, /capabilities, mode dégradé
```

## Conventions de code

### Architecture — où va le code neuf (garde-fous CI actifs)

Plan directeur : `docs/archive/REFACTORING_QUALITE.md` (🏁 les 15 vagues sont livrées — les
garde-fous restent actifs à vie). Gardes en CI :
`scripts/audit_imports.py --check-baseline quality_baseline.json` (RATCHET — imports
différés ≤ 40 tous justifiés, fan-out par module, chaînes `get().get()` de config,
fonctions > 150 lignes, cycles top-level ET inter-paquets via __init__,
routes sans docstring : rien ne peut se dégrader) et `lint-imports` (contrats
`.importlinter` — cliquet : on n'y met QUE des contrats vrais).

- **Une nouvelle route** → le blueprint de son domaine (jamais `web/routes.py` par
  défaut) ; les modules de routes ne s'importent JAMAIS entre eux ; elle arrive AVEC
  sa docstring (ratchet C8) et on régénère la référence :
  `venv/bin/python scripts/generate_api_reference.py` (garde CI `test_api_reference`).
- **Une nouvelle phase de workflow / étape de pipeline** → son propre module (cible :
  `workflow/phases/`, `services/pipeline_steps/` — cf. vagues B1/B2 du plan).
- **Un nouveau backend STT** → UN module dans `stt/` qui déclare son `DESCRIPTOR`
  (`SttBackendDescriptor`) + son enregistrement dans `stt/registry.py` — rien d'autre :
  factory, VRAM, catalogue et schéma lisent le registre, et la suite de contrat
  `tests/contracts/test_stt_backend_contract.py` le prouve (vague C1).
- **Un nouvel import interne** → en TÊTE de fichier. Différé UNIQUEMENT si : dépendance
  lourde au boot (torch, transformers, nemo, vllm, pyannote), dépendance optionnelle par
  topologie, ou point d'entrée à erreur lisible (doctor, entrypoint) — avec un commentaire
  d'une ligne qui le justifie.
- **Une dépendance OPT-IN de `requirements-connectors.txt`** (boto3, cryptography, PyJWT,
  livekit, aiortc…) → import **PARESSEUX, dans la fonction** (patron :
  `connector_service/signatures.py`), et **jamais au niveau module d'un fichier de test** :
  la collecte pytest s'effondre alors sur toute la suite, pas seulement sur le fichier
  concerné (patron : `tests/test_signatures.py`, qui importe dans ses fonctions).
  ⚠ **Une dépendance présente dans le venv local ne l'est pas forcément en CI** — la CI
  n'installe que `requirements.txt` + `requirements-dev.txt`. Vécu : PyJWT arrivait chez moi
  par transitivité via `livekit-api` et manquait en CI. Si un test DOIT tourner en CI (cas des
  tests d'attaque de `test_jwt_crypto.py`), déclarer la dépendance dans `requirements-dev.txt`
  avec le motif — la laisser se sauter faute de paquet rendrait le test décoratif.
  Contrôle en une commande, avant de pousser :
  `python -m pytest tests/ --collect-only -q` avec un `sitecustomize.py` qui interdit le module.
- **Un résultat inter-couches** → objet typé (`PhaseOutcome`…), jamais un dict de forme
  libre. **Une lecture de config** → clé simple ou vue typée, jamais une nouvelle chaîne
  `get("a", {}).get("b")`.
- Si une vague AMÉLIORE les chiffres : re-générer `quality_baseline.json`
  (`--write-baseline`) dans le même commit.

### Style
- Annotations de type modernes : `type | None`, jamais `Optional` (Python 3.11+)
- Indentation : 4 espaces
- Longueur de lignes : pas de limite stricte, rester lisible
- Imports : stdlib → third-party → local, un par ligne
- Docstrings : format Google (`Args:`, `Returns:`) sur les fonctions publiques
- Pas de commentaires sauf si le code est non évident
- Chaînes en français pour les messages utilisateur et la documentation
- Messages de log en français
- **i18n multilingue FR/EN (LIVRÉ)** — trois surfaces, deux moteurs :
  - **Interface web** = Flask-Babel/gettext. Catalogues `.po` versionnés dans
    `transcria/web/translations/<code>/`, `.mo` compilés en CI/build/entrypoint. Chaînes UI via
    `{{ _('…') }}`/`{% trans %}` (templates), `gettext` (Python), `t()` (`window.I18N`, JS).
    **Constantes définies à l'import** (formulaire de config, prompts éditables) via
    `lazy_gettext` — **extraction : `scripts/i18n_check.py` ajoute `-k lazy_gettext -k _l`**
    (absent des clés babel par défaut). Locale = `?lang` > `user.locale` > `Accept-Language` >
    `i18n.default_locale`.
  - **Livrables générés (Axe B)** = réglage PAR JOB (`meeting_context.language`). Prompts localisés
    `configs/prompts/<lang>/` (repli fr) ; DOCX/rapports/refine via tables fr/en ; types de réunion
    traduits À L'AFFICHAGE (`localized_type_display`/`localized_builtin_types` dans
    `meeting_type_catalog`) — le **nom du type reste la clé logique** (comparaisons, lookups, valeur postée).
  - **CLI hors-web (installateur + doctor)** = `transcria/cli_i18n.py` (autonome, tables fr/en, pas
    de gettext) piloté par `TRANSCRIA_DEFAULT_LOCALE` (exporté par `install.sh`). PDF de consentement
    vocal (`voice/consent_form.py`) = table fr/en (document, pas du chrome).
  - **Invariant** : défaut `fr` = sortie **octet-pour-octet inchangée** (les `fr` reprennent les
    libellés historiques mot pour mot ; tests tournent sans env = fr). Ajouter une langue = catalogue
    `.po` + `available_locales` (UI) et/ou dossier `configs/prompts/<lang>/` + tables d'affichage.
  - Discipline conservée : libellés d'état via `ui_labels.py` ; prompts = **fichiers** jamais en dur ;
    pas de message d'affichage stocké en base quand une clé suffit.
  - **Résolution de la langue de CONTENU** (`resolve_output_language`, `opencode_runner`) : langue
    explicite du job (`meeting_context.language`) → sinon **`owner.locale`** (la langue d'interface
    choisie) → sinon `fr`. Sans ce repli, la passe STT rapide (qui tourne avant l'étape 3) forçait
    le français sur un audio anglais. Le formulaire de contexte reflète le choix de langue dans
    `extra_data` (la STT/les rapports le lisent là, pas dans le fichier).
  - **Localisation d'affichage de données de taxonomie** (clé logique inchangée) : profils
    (`workflow/profiles_i18n.localize_profile_text`), priorités de lexique
    (`context/lexicon.localized_priority` + global de template `lexicon_priority_label` dans
    `app.py`), libellés d'état/planification (`ui_labels`, `queue/routes` : `N_` + résolution
    `gettext`/`_localized` au rendu — nécessaire car un dict est passé en `|tojson` au JS).
    Extraction du champ synthèse pilotée par la langue (`routes._wizard_synthese_prefill`, repli
    sur tous les marqueurs de `_SUMMARY_MARKERS`).

### Patterns récurrents
- **Config** : toujours via `get_config()`, jamais hardcoded. Les fonctions reçoivent `config: dict` en paramètre.
- **JobFilesystem** : créé à chaque opération (`fs = JobFilesystem(jobs_dir, job_id)`), pas de cache. `save_json()`/`save_text()` sont **atomiques** (fichier temporaire unique → `fsync` → `os.replace`) : un lecteur concurrent voit toujours l'ancien fichier complet ou le nouveau, jamais un contenu tronqué. Ne pas revenir à un `open(path, "w")` direct.
- **Store** : classes statiques (`JobStore.create_job()`, `UserStore.get_by_id()`), pas d'instances.
- **Routes web** : dans le module de leur DOMAINE (`web/pages_routes.py`, `wizard_api.py`, `lexicon_api.py`, `processing_api.py`, `downloads_api.py`, `refine_api.py`, `admin_routes.py`, `health_routes.py`), tous accrochés au `web_bp` UNIQUE de `web/blueprint.py` (endpoints `web.xxx` inchangés). Les modules de routes ne s'importent JAMAIS entre eux (contrat import-linter) — un helper partagé va dans `web/job_access.py`, `web/request_helpers.py`, `web/lexicon_views.py` ou `web/refine_shared.py`. Routes auth dans `auth/routes.py` sur `auth_bp`.
- **Blueprints** : `auth_bp` (prefix `/`), `web_bp` (prefix `/`)
- **Templates** : héritent de `base.html`, blocs `title`, `content`, `extra_head`

## Architecture clé

### Cycle GPU (VRAMManager)
L'application tourne sur un serveur avec plusieurs GPUs NVIDIA. Les modèles ne tiennent pas tous en mémoire simultanément :
1. **Cohere ASR** : ~6 Go VRAM
2. **Whisper large-v3 qualité** : ~10 Go VRAM selon compute_type
3. **Granite Speech 4.1 2B** : ~6 Go VRAM, expérimental et désactivé par défaut
4. **pyannote** : ~2 Go VRAM
5. **Parakeet TDT 0.6B v3** : ~8 Go VRAM, expérimental et désactivé par défaut
6. **LLM d'arbitrage locale** : VRAM variable selon modèle/backend/script (ex: 48–60 Go pour un 35B quantifié)

**`GPUSession`** est le context manager utilisé pour Cohere, Whisper, pyannote et Parakeet. Il appelle `ensure_free()` → scanne tous les GPUs → sélectionne le meilleur (VRAM libre max) → logue le GPU choisi → libère via `offload_all()` à la sortie. Ne pas hardcoder `cuda:0` — utiliser `GPUSession` ou `ensure_free()`.

`CUDA_VISIBLE_DEVICES` est supporté : les ids physiques remontés par nvidia-smi sont remappés vers les ordinaux CUDA visibles avant de construire `cuda:N`. Si `CUDA_VISIBLE_DEVICES=-1`, aucun GPU ne doit être sélectionné. La libération VRAM ciblée doit respecter le GPU visible demandé et les patterns `workflow.scheduling.kill_patterns`; ne pas tuer des processus GPU génériques hors liste.

**Note NeMo (Parakeet) :** `ASRModel.from_pretrained()` ignore `device_map` et charge sur `cuda:0` par défaut. `ParakeetTranscriber.load()` appelle `torch.cuda.set_device()` avant le chargement pour forcer le GPU cible.

**Placement « auto » de la diarisation :** `diarization.device` accepte `"auto"`/`"cuda"` (générique) → résolu vers la **carte la plus libre ≥ VRAM requise** via `squim_scorer.pick_device`, **au moment du chargement** de pyannote (donc en contournant les cartes déjà prises par l'arbitrage/le STT). Un index explicite (`cuda:N`) est respecté tel quel ; repli CPU si rien d'éligible. Ne pas revenir au `cuda:0` figé (régression historique : OOM sur le GPU du LLM en multi-GPU). En split, mettre `diarization.device: auto` ET `models.diarization_backend: remote` (sinon la diar est traitée comme locale par `remote_requirements`).

**`ensure_arbitrage_llm_ready(expected_model_id)`** est le point d'entrée unique avant tout usage de la LLM d'arbitrage. Elle vérifie l'état réel du serveur (`/v1/models` + inférence test) et choisit parmi trois chemins logués explicitement :
- **CAS A** : LLM active et bon modèle → réutilisation directe, zéro redémarrage
- **CAS B** : LLM active mais mauvais modèle → redémarrage (warning logué)
- **CAS C** : LLM absente ou non saine → libération GPU + lancement depuis zéro

**Cycle de vie LLM** : chaque étape appelle uniquement `ensure_arbitrage_llm_ready()`. **Défaut 0.4.8 : la LLM reste chargée en fin de pipeline** (`workflow.arbitration_llm.stop_after_pipeline: false`) — la VRAM est rendue à la demande par la récupération (`vram_reclaim.stop_idle_arbitrage_llm`). **TranscrIA n'arrête une LLM inactive que s'il l'a lancée** (`VRAMManager.owns_arbitrage_llm` : session du lanceur ∈ registre de PID persistant, label `arbitrage_llm`) — un serveur systemd/terminal est consommé, jamais arrêté (défaut signalé 2026-12 : sortie propre ⇒ pas de relance systemd ⇒ rechargement manuel). Avec `stop_after_pipeline: true`, l'arrêt (`stop_arbitrage_llm()`) est fait **une seule fois** en fin de pipeline par `PipelineService._release_arbitrage_llm()`, qui **prend d'abord le verrou LLM de l'allocateur** (propriétaire sentinelle `__pipeline_stop__` — correctif B3, campagne de charge 2026-07-16) : détenu par un autre job (sa correction utilise ou LANCE la LLM) → arrêt SAUTÉ (sinon SIGTERM en plein `create_tensor`, exit 143, job concurrent en échec — vécu en rafale de 3 jobs) ; pris → aucun lancement concurrent possible pendant l'arrêt. Puis vérifie `is_arbitrage_llm_running()` avant d'agir. `is_arbitrage_llm_running()` doit tester l'API OpenAI-compatible (`/v1/models` + inférence) avant tout fallback port/PID : `lsof` seul peut produire de faux négatifs sous systemd/sandbox. Ainsi la LLM reste vivante entre le résumé et la correction (CAS A garanti pour la correction si le résumé l'a démarrée).

**LLM d'arbitrage DISTANTE** (`services.arbitrage_llm_host` ≠ `127.0.0.1`/`localhost`, topologie split) : `vram_manager` honore l'hôte configuré pour TOUTES ses sondes (`_is_remote_arbitrage()`), et ne gère **PAS** le cycle de vie d'une LLM distante — il ne la lance/arrête jamais localement, il la **consomme** si saine (sinon échec explicite : c'est au nœud de la démarrer). Idem pour l'admission du scheduler (`is_arbitrage_llm_running` distant ⇒ `_llm_admissible` True, aucune VRAM locale exigée pour la LLM). Ne JAMAIS recâbler une sonde/un lancement sur `127.0.0.1` en dur (régression historique : worker CPU qui croit la LLM éteinte → boucle de dispatch différé). **Source unique** de l'hôte/port : `opencode_setup.resolve_arbitrage_endpoint` / `is_remote_arbitrage` (env > config > 127.0.0.1), partagée par `vram_manager`, `GPUAllocator` et `provision_opencode`. **Concurrence (test de charge 2026-06-23, `docs/archive/PLAN_TEST_CHARGE.md`)** : pour une LLM **distante** (vLLM qui batche), (1) le **verrou LLM de l'allocator est no-op** (`GPUAllocator._arbitrage_remote` ; le sérialiser étranglait le débit + faisait échouer `correction`), (2) `stop_arbitrage_llm` est **no-op**, (3) le health-check `ensure_arbitrage_llm_ready` se contente de `/v1/models` (pas de test-inférence qui sature sous charge), (4) `run_correction` remonte `vram_wait` (re-queue gracieux) si la LLM distante est transitoirement indisponible — JAMAIS un échec dur. Capacité d'admission du nœud = `resource_node.max_concurrent_jobs` (annoncée dans `/capabilities`) ; les moteurs in-process sérialisés (diar/voice-embed) ne bornent pas l'admission. Sweet spot ≈ 4 sur 4×3090/27B.

**Chargement de modèles torch/transformers = sous verrou.** Tout chargement (`from_pretrained`, `Pipeline.from_pretrained`, `SQUIM_OBJECTIVE.get_model`, NeMo `ASRModel.from_pretrained`…) DOIT passer par `transcria.gpu.model_load_lock.model_load_lock()`. Raison : `transformers from_pretrained(device_map=…)` déclenche `accelerate.init_empty_weights()`, un **monkeypatch GLOBAL non thread-safe** qui place les `nn.Module` sur le device `meta` ; sous concurrence il contamine l'instanciation d'un AUTRE modèle (ex. pyannote) → `Cannot copy out of meta tensor`. Le verrou sérialise la fenêtre courte d'instanciation ; l'inférence reste concurrente. (Idem : opencode tourne avec `XDG_DATA_HOME` par invocation — db SQLite isolée — sinon deux `opencode run` concurrents se figent sur le verrou writer.)

`services.arbitrage_api_model_id` dans `config.yaml` doit correspondre à l'alias rapporté par le serveur (lancer `scripts/check_arbitrage_llm.sh` pour vérifier). `services.arbitrage_llm_port` remplace `qwen_port` pour les nouvelles configs. `services.llm_cleanup_ports` remplace `vllm_port` et liste les ports de backends LLM concurrents à libérer avant lancement. Les anciens noms restent lus par compatibilité. `free_all_gpus()` reste disponible pour les resets forcés uniquement.

Les références `qwen_*` encore présentes sont des aliases de compatibilité ancienne version ou des exemples de modèle local. Ne pas introduire de nouvelle dépendance fonctionnelle au nom Qwen : le contrat applicatif est "LLM d'arbitrage OpenAI-compatible configurée".

### Inférence distante (frontale + nœud de ressources)

TranscrIA peut tourner **tout-en-un** (ressources GPU locales, mode historique) ou en **frontale** dont les ressources GPU sont sur un **nœud distant**. Activé par la section `inference` de la config (`mode: local | remote | hybrid`). Détail complet : `docs/SERVICE_RESSOURCES_GPU.md`.

- **STT distant** : `RemoteTranscriber` (`transcria/stt/remote_transcriber.py`) parle le protocole **OpenAI** `/v1/audio/transcriptions` via `AsrClient` (`transcria/inference/asr_client.py`) — moteur de serving **non hardcodé** (vLLM, SGLang…). Sélection par `transcriber_factory._should_use_remote_stt` (mode remote/hybrid + `inference.stt.backends[<backend>].url`). `response_format` par backend (Cohere refuse `verbose_json` → `json`). Conversion WAV 16k mono systématique (l'endpoint rejette le MP3). Concurrence par tour via `inference.stt.concurrency` (>1, backends `concurrent_safe`).
- **Diarisation / empreinte vocale distantes** : `RemoteDiarizer`, `RemoteVoiceEmbeddingBackend` + service Flask `inference_service/` (routes `/infer/diarize`, `/infer/voice-embed`). Transport `inference.transport.audio` : `upload` OBLIGATOIRE en vrai distant (`file_ref` n'est valable qu'en filesystem partagé).
- **Autonomie VRAM du STT** (cycle A/B/C comme la LLM d'arbitrage, sans être intrusif) : `SttVramPlanner` (`transcria/gpu/stt_vram_planner.py`, sémantique vLLM = fraction × VRAM totale, pas la taille modèle) + `SttEngineSupervisor` (`transcria/gpu/stt_engine_supervisor.py`). L'admin décide du **placement** (manifeste `resource_node.engines`, scripts `launch_stt_*.sh`) ; le service décide du **quand** (réutilise / lance à la demande via `POST /engines/ensure` / 503 si saturé). `GET /capabilities` expose l'inventaire (GPU, VRAM, moteurs + santé).
- **Mode dégradé (admission §7.2)** : `resource_gate.prepare_remote_resources()` branché en pré-vol de `PipelineService.run_process` — nœud joignable → poursuit (+ ensure STT) ; injoignable → file (transitoire) ou échec explicite (au-delà de `inference.resilience.max_unavailable_s`). **Jamais d'échec silencieux ni de spin.** Panneau d'état : `GET /api/resources/status` + `dashboard_status.html`.
- **Allocator** : une phase servie à distance ne réserve **aucune** VRAM locale (`WorkflowRunner._phase_runs_remotely`).
- **`resource_node.engines[].gpu_mem`** est transmis au lanceur STT (`STT_GPU_MEM`, via `make_script_launcher`) → il pilote réellement `--gpu-memory-utilization` du moteur vLLM, pas seulement l'admission. Conséquence : pour un ASR léger (Cohere ~4 Go), mettre `gpu_mem` bas (ex. 0.5) — sinon vLLM réserve ~0.85×VRAM d'une carte.
- **Convention URL STT** : `inference.stt.backends[<b>].url` DOIT finir par `/v1` (l'`AsrClient` poste `{url}/audio/transcriptions` → sans `/v1` = 404 silencieux ⇒ transcript vide).
- **Banc E2E** : `tests/test_e2e_workflow.py --remote-stt URL [--remote-inference URL]` ; smoke réel `scripts/smoke_remote_stt.py`.
- **Banc split entièrement containerisé (vLLM)** : `docker-compose.split-gpu.yml` + `config.split.example.yaml` + `Dockerfile.worker`/`Dockerfile.resource-node` (images construites EN exécutant `install.sh`, le nœud ajoutant un venv vLLM isolé) + `scripts/launch_arbitrage_vllm.sh` (arbitrage Qwen3.6 : `--enable-auto-tool-choice --tool-call-parser qwen3_coder --reasoning-parser qwen3`) + `scripts/verify_split_topology.py` (vérif E2E sur fichier son ; `--node ""`/`--arbitrage ""` sautent le plan de contrôle → le **même** script valide aussi l'all-in-one). Plan/journal détaillé et findings : `docs/archive/PLAN_TEST_SPLIT_VLLM.md`. **Trois modes validés E2E sur images bakées** (8× RTX 3090, 2026-06-23) : all-in-one + frontale + nœud de ressources, qualité 97/100 chacun.

### Pipeline STT — chunking, pré-traitement audio, qualification du son

Détail déplacé dans le skill **`stt-pipeline-internals`** (`.claude/skills/stt-pipeline-internals/SKILL.md`) : **l'invoquer AVANT de toucher** `transcria/stt/`, `transcria/audio/`, `transcria/quality/` ou `transcria/services/pipeline_steps/`. Il porte les contrats et pièges du pipeline (mode 30s forcé sur `audio_tres_faible`, SQUIM borné et placement GPU sans éviction de la LLM, VAD final désactivé par défaut, Granite exclu sur audio dégradé, anti-hallucination par backend, nettoyage post-STT, corpus difficulté↔qualité, runtimes STT servis, fourchette de locuteurs, brief d'invitation et documents joints).

### Workflow (9 étapes affichées)
Le wizard guide l'utilisateur de l'upload au package ZIP. Chaque étape correspond à un `JobState`. Les transitions passent obligatoirement par `workflow/transitions.py`. Voir `docs/DATA_MODEL.md` pour le détail des états.

**Contrat d'état pendant le résumé :** `run_summary()` reste en `SUMMARY_RUNNING` du début jusqu'à `SUMMARY_DONE`. Sa sous-phase de diarisation appelle `run_speaker_detection(..., update_state=False)` : elle **ne doit pas** publier `SPEAKER_DETECTION_RUNNING`/`DONE` (états « en avant » du wizard, classés étape Participants), sinon `compute_statuses()` marquerait `summary=DONE` et le template afficherait un cadre « Contexte » vide avant que `meeting_context.json` ne soit écrit. La diarisation y est best-effort (un échec n'écrase pas l'état, le résumé poursuit). Les états `SPEAKER_DETECTION_*` ne sont publiés que par la détection manuelle (`POST /api/jobs/<id>/speakers/detect`), après `SUMMARY_DONE`.

**Ordre de la phase Résumé (`workflow.summary_by_turns`, défaut `true` depuis 0.4.8) :** l'ordre historique (`false`) transcrit par blocs VAD PUIS diarise — la LLM lit une transcription rapide SANS locuteurs et devine les numéros des « Participants probables » sur les seuls segments mono-locuteur (cause mesurée des descriptions sur le mauvais SPEAKER_XX). À `true` (défaut), `phases/summary.py` lance la diarisation AVANT la STT rapide (`run_speaker_detection_before_transcription`, best-effort : vram_wait/indisponible ⇒ ordre historique) et `SummaryGenerator` découpe par tours exclusifs (`transcription.chunk_by_turns`, la MÊME fonction que le pipeline final) : chaque segment porte `speaker`, `build_labeled_segments` l'honore. Mesure 2026-10 sur 3 réunions réelles (`scripts/bench/attribution_bench.py` + `attribution_report.py`, résultats sous `bench_results/attribution/`, jamais versionnés) : 18/19 descriptions justes contre 11/19, +15 à +25 % sur la durée de l'étape (la STT par tours coûte 1,3 à 1,7× la STT par blocs ; la LLM ne coûte pas plus). Cf. `docs/ATTRIBUTION_LOCUTEURS_RESUME.md` §7.

**VRAM insuffisante = attente, jamais FAILED :** une indisponibilité VRAM est transitoire. Les phases GPU (`run_transcription`, `run_diarization`, `run_speaker_detection`, `_run_quick_transcription`) renvoient un signal `{"vram_wait": True, "required_mb", "phase"}` au lieu d'appeler `update_state(FAILED)` ; seul le `except Exception` générique reste un échec réel. **File principale** : `PipelineService` propage `vram_wait`, `JobExecutorService._run_process` re-queue (`requeue_later`) + `mark_execution_waiting_vram` (statut d'exécution non terminal) — pas d'e-mail d'échec propriétaire ; le scheduler reprend dès admission VRAM possible. **STT distant** : `_run_quick_transcription` saute la réservation VRAM locale quand `summary_stt` est une phase distante (`_phase_runs_remotely`) — pas de réservation fantôme ni d'attente VRAM à tort sur un tier sans GPU (aligné sur `_reserve_gpu_phase`). **Résumé = TOUJOURS en file (2026-11-25)** : `api_summary` n'exécute plus rien dans la requête HTTP — elle **enfile** (`submit_process`, mode `summary`, profil VRAM `summary_stt`) et répond `queued` aussitôt, quel que soit le rôle ; `_run_process` exécute `run_summary` (qui pose `SUMMARY_DONE`/`FAILED`, restaure l'état et re-queue sur `vram_wait`, trace la provenance cloud, pose `summary_llm_failed`) sans marquer `COMPLETED` ni notifier le propriétaire. Le wizard poll `GET /status` et recharge à la fin (`api_summary` répond `queued` sans ré-enfiler tant qu'une entrée `summary` est active ; `409` si une AUTRE entrée occupe la file du job ; `503` sans worker). Motif : la phase dure 1 à 10 min — tenue dans la requête, elle mourait avec la connexion (redémarrage du service, proxy, onglet fermé ; vécu 2026-11-24 : « erreur réseau », job figé en `SUMMARY_RUNNING`). C'est le même véhicule que l'autostart (défaut ON) : l'enfilage respecte `max_concurrent_jobs`. **Frontal `role=web` (split, sans GPU)** : `api_speakers_detect` (détection pyannote, courte) reste synchrone en `all` et **enfile** sur le worker GPU en `web` (mode `speakers`, `JobExecutorService.STEP_MODES`) ; décision sur le **rôle**, pas le matériel. L'admin est alerté **une seule fois** par épisode (`alert_admin_vram_wait` : e-mail + log + bandeau `JobStore.count_waiting_vram`) ; anti-spam via le drapeau persistant `extra_data.vram_alert_sent`, réarmé seulement aux transitions terminales. TranscrIA **ne tue jamais** un process GPU **tiers** par défaut. En revanche, si un STT/diarisation manque de VRAM et que **notre propre** LLM d'arbitrage **inactive** la détient, on l'**arrête** proprement (verrou LLM libre — jamais une LLM en service ; relancée à la phase de correction) via le helper partagé `transcria/gpu/vram_reclaim.stop_idle_arbitrage_llm`, à **deux niveaux** : en cours de phase (`WorkflowRunner._reclaim_vram_from_idle_arbitrage_llm`, sur `GPUSessionError`) **et à l'admission du scheduler** (`QueueScheduler._resources_available`, avant dispatch — sinon un job en file reste `waiting` indéfiniment derrière notre LLM chaude). Le déclencheur du reclaim est toujours une phase **non-LLM**. **VRAM de la LLM = besoin MULTI-GPU (audit 11/06/2026)** : la LLM s'étale sur les cartes de son script (`gpu.llm_gpu_indices`, défaut tous les GPU ; `gpu.llm_vram_mb` = empreinte TOTALE — à recalibrer à chaque changement de modèle). Réservation par `GPUAllocator.try_reserve_llm` (une part = total ÷ nb cartes par GPU, tout-ou-rien, libérée d'un bloc) — JAMAIS `try_reserve` mono-GPU pour la LLM (60 Go ne tiennent dans aucune carte : c'était insatisfaisable par construction → deadlock vram_wait à toute relance). À l'admission, le drapeau stocké `llm_shared` est HÉRITÉ (il était inconditionnellement vrai) : `QueueScheduler._llm_admissible` interroge la **vérité vivante** (LLM en marche → partagée ; éteinte → `can_host_llm` requis) et `_local_required_mb` exclut toujours `llm_arbitration` du max mono-GPU. Politique **`gpu.preemption`** (réglable dans `/admin/config` → « Ressources GPU ») : `own-only` (défaut) = catégorie 1 seulement ; `aggressive` = préempte aussi les serveurs d'inférence tiers (`kill_patterns`, non trackés) **dans la fenêtre calendaire `force_gpu`** uniquement. Voir `docs/SERVICE_RESSOURCES_GPU.md` §7.2-bis.

**Pipeline reprenable (checkpoint/resume) :** `PipelineService._run_pipeline_steps` **saute les phases déjà faites** et reprend à la première incomplète, au lieu de tout refaire au re-dispatch. Source de vérité **v2 (provenance)** : une phase n'est sautée que si marqueur `extra_data.pipeline.completed_phases` **ET** artefact déclaré présent **ET** empreintes sha256 de ses **entrées** inchangées depuis son checkpoint (`extra_data.pipeline.phase_inputs`, `transcria/workflow/resume.py` : `_PHASE_INPUTS`, `phase_state_valid`). Quand une phase amont se rejoue, les empreintes des phases aval ne correspondent plus → **ré-exécution automatique** (jamais de rapport qualité/export calculé sur du périmé — régression réelle du job 4bda98cb) ; au mismatch, le marqueur est **retiré en base** (`unmark_phase`) avant d'exécuter, donc l'admission et l'UI restent vraies même si un `vram_wait` coupe la chaîne. **Règles** : toute **nouvelle phase déclare ses entrées dans `_PHASE_INPUTS`** ; fraîcheur par **contenu (sha256), jamais par mtime** (le pull `pg` ne préserve pas les mtimes) ; **doute → re-run** (marqueur sans empreintes, artefact manquant ⇒ rejouer) ; rétro-remplissage « artefact ⇒ fait » restreint à `transcription` ; l'**audio est exclu des empreintes** (délibéré, cf. doc). Le préprocess (transforms audio) est un checkpoint unique qui persiste `audio_path`. **Conséquences** : un re-queue (`vram_wait`/`deferred`) **ne refait plus** le STT ; l'admission n'exige que la VRAM des **phases restantes** (`QueueScheduler._done_profile_phases` → `_local_required_mb`) ; `run_correction` revient au contrat `vram_wait` (le re-queue reprend à la correction, sans boucle ni worker figé). L'état est **réinitialisé** à une re-soumission utilisateur (`api_process` → `reset_resume_state`) et **préservé** sur les re-queues automatiques. Depuis le chantier stockage partagé : le **checkpoint pousse les artefacts en base AVANT le marqueur** (`_checkpoint` → `artifact_store.push_job_files` puis `mark_phase_done`), et un `audio_path` mémorisé **absent du disque local** fait rejouer le préprocess (reprise portable entre workers). Voir `docs/PIPELINE_REPRISE.md` (§10 pour la v2).

**Isolation des agents LLM (AgentWorkspace) :** **aucun agent opencode ne tourne dans un répertoire canonique du job NI dans l'arbre du dépôt** — deux incidents réels. (1) job 4bda98cb : l'agent de correction (cwd=`metadata/`, Edit actif) a réécrit `transcription.srt`, l'artefact SOURCE, sapant « l'artefact fait foi ». (2) job 6f4f4cad : le scratch sous `jobs/<id>/work/` étant dans l'arbre git, opencode (qui détermine sa racine de projet en **remontant** depuis le cwd) chargeait le `AGENTS.md` (~95 Ko) dans le contexte de chaque agent étroit ET ancrait `bash`/`read`/`write` sur la racine git → l'agent de relecture déraillait (chemins relatifs cassés → `FileNotFoundError`, puis évasion `/tmp` rejetée en headless → run avorté, 2/4 fichiers en silence). Toute phase agent (correction, relecture finale, résumé) passe par `transcria/workflow/agent_workspace.py` : scratch **`<storage.agent_work_dir>/<job_id>/<phase>/` HORS de l'arbre du dépôt** (défaut : `<tempdir>/transcria-agent-work/`, via `resolve_agent_work_root(config)`) → opencode prend le scratch comme racine de projet (contexte propre sans `AGENTS.md`, chemins relatifs fiables) ; `TMPDIR` est pointé sur le scratch (temporaires réflexes in-project). Le scratch contient des **copies** des entrées (`stage`) ou du matériel de prompt transitoire (`write_input`) ; il n'est ni sous `job_dir` ni dans `SYNCED_PREFIXES` (jamais en base, jamais re-matérialisé au pull). Le runner **collecte** les sorties du scratch et écrit lui-même le canonique (atomique) ; `verify_and_restore_sources()` post-run **restaure** tout fichier stagé muté et **signale** toute altération d'un canonique surveillé (`metadata/`, `context/`, `summary/`). Scratch supprimé après succès, conservé pour diagnostic après échec ; `AgentWorkspace.purge_job()` le nettoie à la suppression du job (hors `job_dir`, donc non couvert par `rmtree(job_dir)`). **`AGENTS.md` reste à la racine du dépôt** (pour les agents de codage) : c'est le lieu d'EXÉCUTION des phases pipeline qui change, pas l'emplacement d'`AGENTS.md`. Toute nouvelle phase agent suit ce motif ET passe `work_root=resolve_agent_work_root(config)`. (3) job dbcd2bc7 (split) : même classe de panne par un autre chemin — l'agent de correction a utilisé l'outil `glob` (`**/*lexicon*`…), qui **remonte au dossier parent du scratch**, qu'opencode classe `external_directory` (permission au défaut `ask`). En headless (`opencode run`), un `ask` sans répondeur **suspend** le run → sortie jamais écrite, échec « sans production » (intermittent : ne se déclenche que si le modèle choisit de globber). Le `--dir` scratch couvre les LECTURES directes, **pas** les outils de recherche. Parade : `opencode_setup.ensure_agent_permissions(config_path, resolve_agent_work_root(config))` pose dans `opencode.json` une politique `external_directory` **déterministe** (`{"*": "deny", "<work_root>/**": "allow"}`, jamais `ask` — l'ORDRE compte : opencode applique la DERNIÈRE règle qui matche, le joker `deny` vient donc en premier) ; appelée aux DEUX sites de provisioning (`scripts/setup_opencode.py` hôte, `deploy/entrypoint.provision_opencode` Docker). **Règle headless : aucune permission opencode ne doit se résoudre en `ask`** (personne pour répondre) — toute permission requise par un agent se pré-accorde (`allow`) ou se refuse (`deny`).

**Stockage des fichiers de jobs (split sans filesystem partagé) :** en topologie `role=web` / `role=scheduler` multi-machines, les fichiers d'un job suivent le même chemin que son état : **PostgreSQL** (`storage.shared_backend: pg`, défaut `fs` = comportement historique). Module unique : `transcria/jobs/artifact_store.py` (tables `job_files`/`job_file_chunks`, chunks 8 Mo, sha256 vérifié, manifeste local `.sync_state.json`, règle « jamais écraser un fichier local modifié non poussé »). Points d'accroche — frontale : push à l'upload (`JobService.upload`), à l'enfilage (`submit_process`, préfixes `INPUT_PREFIXES`) et **après toute écriture HTTP réussie** (`after_app_request` global : tout endpoint d'écriture futur est couvert d'office) ; pull paresseux throttlé en `before_app_request` ; package zip **reconstruit localement** à la demande (exclu de la synchro, il contient l'audio). Worker : pull au début de `_run_process`, push au checkpoint de phase et en fin d'exécution, **purge des blobs `input/`** aux états terminaux du pipeline complet (pas après une étape `summary`/`speakers`). Le nœud de ressources ne stocke jamais de fichier utilisateur. **Règle d'or : ne jamais supposer un disque commun entre tiers** — tout nouveau fichier nécessaire à un autre tier doit vivre sous un préfixe synchronisé (`SYNCED_PREFIXES`) ou en base. `transcria doctor` vérifie la cohérence rôle/backend. Voir `docs/STOCKAGE_PARTAGE_JOBS.md`.

**Échec silencieux LLM (résumé) = retry ≤ 3 puis blocage relançable :** opencode peut « réussir » (exit 0) sans rien produire (0 texte, `summary.md` non réécrit). `OpenCodeRunner.run_summary` le détecte par le **mtime de `summary.md` avant/après** le run (jamais par matching de chaîne, fragile) et expose `_summary_produced`. `_run_llm_summary` retente la **seule** phase LLM jusqu'à 3 fois (pas de re-STT). Après 3 échecs : `meeting_context` non corrompu, job **non** `SUMMARY_DONE` (drapeau `extra_data.summary_llm_failed`), wizard affiche un bandeau, résumé **relançable** — la relance réutilise le transcript en cache (`_load_cached_quick_summary`, pas de STT GPU). Le placeholder de `SummaryGenerator` n'est **jamais** stocké comme résumé. Diagnostic a priori : `transcria doctor --llm-smoke`.

**Garde anti-concurrence des étapes du wizard :** `api_summary` (en file) et `api_speakers_detect` (synchrone en `all`) renvoient `409` si le job est déjà `SUMMARY_RUNNING` / `SPEAKER_DETECTION_RUNNING` — l'état `RUNNING` est publié par le runner pour toute la durée de l'étape (anti double-lancement GPU et course sur `meeting_context.json`). `api_process` garde déjà la file via `can_start_processing` + `is_execution_active`.

### Chat d'affinage des livrables (mode de file `refine`)
Post-workflow, sur la page **`/jobs/<id>/result`** d'un job TERMINÉ (tous profils) — atteignable depuis l'étape Export du wizard et les cartes de l'accueil. L'utilisateur discute des livrables avec la LLM locale puis applique des modifications. Deux modes, contrat asymétrique :
- **`discuss` = appel LLM DIRECT, lecture seule** (`workflow/refine_llm.py`) : un seul `/v1/chat/completions` (~1,6 s mesuré vs 45-55 s en boucle agentique opencode). Le system message inline les livrables (synthèse, SRT tronqué à `max_transcript_chars`, données structurées, options de rendu, points qualité `quality/review_points.json` dont variantes lexique) ; l'historique (`context_turns` derniers tours) est rejoué en VRAIS tours user/assistant. **Piège modèles thinking (Qwen3.x)** : tout le budget `max_tokens` part dans `reasoning_content`, `content` vide → payload `chat_template_kwargs: {enable_thinking: false}` (retry sans le champ si le backend le rejette) + filtre `<think>`. Chaque réponse se termine par le label CONTRACTUEL « Proposition d'application : … » (ou « aucune »), extrait côté serveur (`refine_store.extract_proposal`, tolérant label-sans-`---`) → carte + bouton « Appliquer cette proposition ».
- **`apply` = opencode dans un `AgentWorkspace`** (édition de fichiers sous garde-fous) : `_corrected_srt_integrity_error` réutilisé, JSON normalisé, `_sanitize_render_options`, **snapshot de version AVANT write-back** (`refine/versions/v<N>/` + manifeste mémorisant aussi les fichiers ABSENTS — le revert supprime les créés), restauration via API. **Périmètre par défaut = TOUS les livrables** : les prompts cadrent « la demande définit le CHANGEMENT, pas un fichier » — un terme corrigé l'est dans synthèse + SRT + structured de façon cohérente sauf restriction explicite. Best-effort intégral : tout échec = tour assistant explicatif, livrables intacts.

Règles/pièges spécifiques : (1) chaque tour transite par la **file** (mode `refine` de `STEP_MODES`) — le job étant terminé, ses blobs `input/` sont purgés : le scheduler **dispatche `refine` SANS audio** (`_dispatch_iteration`, `audio_arg=""`) alors que tous les autres modes l'exigent (warning explicite sinon) ; (2) toute phase LLM réserve via **`try_reserve_llm`** (réparti multi-GPU), jamais `try_reserve` mono-GPU ; (3) le DOCX est régénéré à CHAQUE téléchargement et le ZIP rebuilt → le write-back suffit, mais l'UI doit le dire (note `#refine-fresh-note`, message de fin d'apply) sinon l'utilisateur croit ses fichiers périmés ; (4) les aperçus SRT à l'écran passent par `_effective_srt(fs)` (corrigé sinon brut — même préférence que `/download/srt`) ; (5) les **options de rendu** (`context/render_options.json` : thème, sections) ont une route directe SANS LLM (`POST /refine/render-options`, instantané). Réf. : `docs/TECHNICAL.md` (run_refine), `docs/CONFIG_REFERENCE.md` (`workflow.refine_chat`).

### Éditeur de transcription intégré (atelier /jobs/<id>/editor)
Cf. `docs/archive/EDITEUR_SRT_INTEGRE.md` (cadrage + lots + retours utilisateur tracés). Règles :
1. **Le SRT effectif se lit corrigé-sinon-brut et s'écrit TOUJOURS en corrigé** —
   `workflow/srt_editor.py` est le SEUL parseur/sérialiseur (round-trip à l'octet,
   préfixe locuteur textuel `SPEAKER_XX(Nom):` tolérant). Jamais de garde de volume
   sur une édition HUMAINE (contrairement à la correction LLM) — garde de FORME seule.
2. **À la sauvegarde, stats et mapping locuteurs se recalculent et se versionnent AVEC
   le SRT** (`compute_speaker_stats`, snapshot RefineStore = pool COMMUN avec le chat
   d'affinage) — sinon le tableau des participants du DOCX ment (A2).
3. **Brouillon serveur** `metadata/srt_editor_draft.json` : verrou optimiste par
   `revision` (409), conflit détecté par `base_srt_sha256` si un affinage/une
   correction est passé — jamais de fusion silencieuse.
4. **Pics de waveform côté serveur** (`waveform_peaks.py`, ffmpeg+numpy) — ne JAMAIS
   décoder l'audio dans le navigateur (leçon du fork, mort à 3 h 30).
5. Chevauchements de timestamps AUTORISÉS à l'édition (signalés, jamais bloquants) ;
   lecture seule pendant un traitement/tour d'affinage ; sans audio = mode dégradé
   complet (tout reste éditable).
6. Le fork « SRT Editor EASY » est RETIRÉ (clés de config ignorées avec warning) —
   ne pas réintroduire de lien externe.
7. Statiques applicatifs : TOUJOURS via `asset_url()` (cache-busting mtime) — un
   `src="/static/…"` nu ressert les vieux fichiers aux navigateurs après mise à jour.

### Types de réunion personnalisés (catalogue en données)
Cf. `docs/archive/TYPES_REUNION_PERSONNALISES.md` (cadrage + suivi des lots). Les 18 types du
rapport Word sont de la **DONNÉE** (`transcria/data/meeting_types.yaml` — noms, champs,
thèmes, drapeaux quorum/confidentiel, indices de détection, libellés courts DOCX), plus
des types **personnalisés** en base (`meeting_type_templates`, modules
`context/meeting_type_{catalog,models,store,routes,prompts}.py`) : tout utilisateur crée
(privé), les **admins partagent** (groupe/global — décalque RBAC des lexiques
centralisés). Règles pour tout agent de codage :
1. **Aucun nom/thème/champ de type en dur** dans `meeting_context.py`/`docx_report.py`
   (garde de test sur le source) — passer par `meeting_type_catalog` ; le validateur
   `validate_type_definition` est le contrat d'entrée UNIQUE (création, import).
2. **La fiche du type choisi est MATÉRIALISÉE dans le job** à l'étape 4
   (`meeting_context["custom_type"]` + `context/type_logo.png`) : rendu/worker ne
   résolvent JAMAIS un template en base (deux privés homonymes ne sont pas ambigus,
   split-safe, suppression sans casse). Type inconnu au POST contexte → 400.
3. **Rendu DOCX = registre de sections ordonnées** : `render_options.order` (job) >
   `sections.order` (fiche) > ordre historique ; `contexte`/`pv` déplaçables, jamais
   supprimables (« une donnée extraite n'est jamais cachée ») ; défaut = rendu
   historique au pixel (fixtures de non-régression dans `test_docx_section_registry.py`).
4. **Prompt de résumé** : la liste des types et les indices ne sont PLUS en dur — trois
   placeholders substitués par `OpenCodeRunner._materialize_prompt` (copie résolue dans
   le scratch ; prompt admin sans placeholder = no-op). Les `extract_fields` d'un type
   (bornés, anti-injection) s'injectent aux RELANCES + relecture finale et traversent
   le parseur via `extra_keys` (niveaux 1 ET 2) — la normalisation par liste blanche
   les filtrerait sinon.
5. **Échange** : export sans branding (logo/pied de page = local) ; import → privé
   INACTIF « à relire » (activé par édition-enregistrement) ; `community/meeting-types/`
   = contributions par PR, chaque fichier validé par un test CI.

### Connecteurs de réunion & temps réel (paquet `connector_service/`)

Détail (état éprouvé/implémenté par plateforme, pièges Google, point de reprise) déplacé dans `connector_service/CLAUDE.md` (chargé quand on travaille sous ce paquet) ; point d'entrée du chantier : `docs/TEMPS_REEL_REUNIONS.md` § 0. Règle structurante qui reste ici : **le cœur `transcria/` n'importe JAMAIS `connector_service`** (contrat import-linter) — ce qui doit remonter jusqu'à l'UI passe par de la DONNÉE (`transcria/data/meeting_connectors.yaml`). ⚠ Inventorier le paquet AVANT d'y écrire (un module OAuth y a déjà été écrit en double).

### Modèle service/worker
`/api/jobs/<id>/process` planifie le traitement ; `JobExecutorService` l'exécute en arrière-plan. Par défaut, `workflow.queue.enabled=true` crée une entrée `job_queue` persistante et `QueueScheduler` dispatch les jobs selon priorité, calendrier et capacité (`workflow.execution.max_concurrent_jobs`, défaut 1). Supervision : `/health`, `/ready`, `/metrics`, `/api/queue/status`.

**Montée en charge (Phase B, PostgreSQL requis)** : un **rôle** sépare le tier HTTP de l'orchestrateur — `runtime.role`/`TRANSCRIA_ROLE` ∈ `all` (défaut, tout-en-un) | `web` (gunicorn -w N, n'exécute pas la file) | `scheduler` (process unique qui draine la file). Garde-fous : claim de job atomique (`QueueStore.claim`, `FOR UPDATE SKIP LOCKED`), **ordonnanceur unique** par verrou consultatif PG (`scheduler_lock.py`), réveil optionnel `LISTEN/NOTIFY` (`workflow.queue.use_listen_notify`, sinon polling), **failover actif/passif** des nœuds de ressources (`inference.nodes`). Détail : `docs/archive/CONCURRENCE_ET_CHARGE_PHASE_B.md`. Ne jamais lancer le tier `web` avec un contexte GPU : le GPU reste dans l'orchestrateur/le nœud.

**Notifications email** : `JobExecutorService._run_process()` appelle `_notify(config, job, event, error)` juste après chaque `JobStore.update_state(COMPLETED)` ou `JobStore.update_state(FAILED)`. `_notify` délègue à `send_job_notification_async()` (module `transcria/notifications/mailer.py`) qui envoie l'email en daemon thread — jamais bloquant, absorbe toute exception. La configuration SMTP est dans `notifications.email` (`enabled`, `smtp_host`, `smtp_port`, `use_starttls`, `use_ssl`, `from_address`, `base_url`). Si `enabled=false` ou si l'adresse email de l'utilisateur est vide, aucune notification n'est envoyée. **Alerte admin VRAM** : à part du flux propriétaire ci-dessus, `notifications/admin_alerts.alert_admin_vram_wait()` prévient les comptes **ADMIN** actifs (`send_admin_vram_alert_async`) quand un job entre en attente de VRAM — une seule fois par épisode (cf. contrat d'état VRAM ci-dessus).

Les états de file restent dans `job_queue.status` (`waiting`, `paused`, `running`, `done`, `failed`, `cancelled`) et dans `extra_data.execution.status`; ne pas ajouter d'états `QUEUED` ou `WAITING_RESOURCES` à `JobState` sans revoir `WorkflowState`, `WORKFLOW_STEPS` et la documentation. En mode queue, `PipelineService.run_process(..., finalize_job_state=False)` laisse `JobExecutorService` publier les états terminaux dans l'ordre `job_queue` → `extra_data.execution` → `jobs.state`; ne pas remettre un `JobState.COMPLETED` direct dans le pipeline queue, cela recrée une course visible par l'API. Les routes sensibles de file/calendrier doivent être auditées via `audit_log()`.

`transcria/queue/allocator.py` est le point de coordination GPU multi-job. Le scheduler ne réserve pas la VRAM à la place du pipeline : son admission (`_resources_available`, B6.3) vérifie le coût VRAM **local** maximal du profil (hors phases servies à distance) et, si le nœud est distant, la VRAM libre distante via `/capabilities`. Les réservations effectives se font au moment des phases dans `WorkflowRunner`/`PipelineService` via `GPUAllocator` et `GPUSession`.

Calendrier : `/admin/schedule` et `/api/schedule/windows` gèrent la table `scheduling_windows`. Règles supportées : `pause_queue`, `limit_concurrency`, `force_gpu`, `none`. `pause_queue` et `force_gpu` sont on/off ; `limit_concurrency` utilise `action_params.max_concurrent_jobs`. Ne pas ajouter de saisie "nombre de GPUs" au calendrier : avec la LLM d'arbitrage multi-GPU, seule la mesure runtime de `GPUAllocator` est fiable. `force_gpu` ne peut tuer que des processus correspondant aux `workflow.scheduling.kill_patterns` configurés, dans une fenêtre active.

Nettoyage E2E : `/admin/queue` expose aux admins globaux un bouton `Nettoyer E2E` qui supprime uniquement les jobs dont le titre commence par `E2E workflow`, leur entrée de file et leur dossier disque. Les jobs en cours sont ignorés et l'action doit rester auditée (`job_test_purge`).

### Audit de sécurité (PSSI/RGPD)
Toutes les actions sensibles des utilisateurs sont journalisées dans la table `audit_logs` via `AuditStore.log()`. Le décorateur `audit_log()` dans `audit/decorator.py` capture automatiquement `current_user`, l'adresse IP (`X-Forwarded-For` ou `request.remote_addr`) et le User-Agent. La rétention est configurable via `security.audit_retention_days` (défaut 1095 jours) et `security.audit_retention_by_family` (auth, job, lexicon, voice, config, other). La purge est exécutée automatiquement à chaque accès à la page d'accueil. Les entrées d'audit ne sont jamais supprimables par l'interface (pas de route DELETE). L'export CSV est disponible dans `/admin/audit` pour le DPO/responsable PSSI et doit journaliser `audit_export`. Toute nouvelle route sensible doit appeler `audit_log()` ou `@audit_action`.

Les routes qui servent des artefacts job ou déplacent des données hors application doivent être auditées : SRT/ZIP/audio complet, extraits audio, clips locuteurs et push SRT Editor. Les détails d'audit doivent rester des métadonnées techniques (format, durée, destination, identifiants) sans citation transcript, contenu SRT, titre de job supprimé ou chemin fichier complet.

Les lexiques peuvent contenir des noms propres. Les actions `lexicon_term_add`, `lexicon_term_modify`, `lexicon_term_delete`, `lexicon_import`, `lexicon_export`, `lexicon_scope_change`, `lexicon_job_assign` et `job_lexicon_save` doivent journaliser uniquement des métadonnées : compteurs, catégories, priorités, groupe/job, source et signaux `contains_probable_person_names`. L'export CSV lexique doit rester une route `POST`; `security.lexicon_export_admin_only=true` le réserve aux admins globaux. Ne jamais écrire les termes, variantes ou commentaires en clair dans `audit_logs.details_json` ni dans les logs applicatifs.

### Groupes utilisateurs et visibilité des jobs
Les jobs restent propriétaires d'un utilisateur (`Job.owner_id`). Les groupes (`Group`, `GroupMembership`) ajoutent une visibilité croisée : un membre voit les jobs des autres membres des groupes auxquels il appartient. Cette règle est centralisée dans `JobStore.list_for_user()` pour la liste et `_can_access_job()` / `_require_job_access()` pour les pages et API job.

Les admins globaux (`Role.ADMIN`) créent, renomment et suppriment les groupes. Les `group_admin` peuvent gérer les membres existants de leurs groupes, mais ne créent pas d'utilisateurs. Un admin de groupe ne peut pas se retirer lui-même ni laisser son groupe sans aucun admin de groupe.

### Gestion des mots de passe
Les utilisateurs authentifiés changent leur propre mot de passe via `/account/password`. La route vérifie le mot de passe actuel, la confirmation et une longueur minimale de 8 caractères. Le reset en cas d'oubli passe par l'admin global dans `/admin/users/<id>/edit`; ne pas ajouter de reset email sans configuration SMTP, tokens expirables et protections anti-abus documentées.
`UserStore.ensure_admin()` ne crée le premier admin QUE si `auth.first_admin_password` est configuré (jamais journalisé) ; sur sentinelle (`admin-change-me`, `CHANGE-ME`, vide), AUCUN compte n'est créé — le portail impose la page `/setup` à la première visite (backend local, base vierge, verrouillée dès qu'un compte existe ; issue #11 v2).

### Identité d'entreprise — backends d'authentification enfichables (docs/GESTION_IDENTITE.md)

`auth.backend` ∈ `local` | `oidc` | `proxy` | `ldap`, tout vit dans `transcria/auth/identity/`. Règles invariantes détaillées dans `transcria/auth/CLAUDE.md` (chargé quand on travaille sous `transcria/auth/`). Celles qui restent ici : **jamais de repli silencieux** (backend inconnu REFUSÉ, jamais rabattu sur `local`) ; **break-glass** (le formulaire local reste servi sur `/login?local=1`, doctor en FAIL sans admin local actif) ; **JIT sur `(source, external_subject)`**, jamais l'email ni le username.

### Pré-remplissage des rôles participants (LLM → section 5)
La phase summary (LLM d'arbitrage) déduit les rôles de chaque SPEAKER_XX depuis la transcription. Le flux :
1. `OpenCodeRunner._parse_structured_summary()` extrait `speaker_roles` (`{"SPEAKER_00": {"label": "Alice", "role": "..."}, ...}`)
2. `WorkflowRunner._apply_llm_suggestions()` stocke ces rôles dans `meeting_context.json["speaker_roles_llm"]`
3. `WorkflowRunner._apply_speaker_roles()` est appelé **après** la création du mapping SPEAKER_XX → participant, soit :
   - Dans le test E2E : à l'étape 7 (mapping), après `SpeakerDetector.save_mapping()`
   - En production : dans `api_speakers_map` (endpoint `/api/jobs/<id>/speakers/map`), après `SpeakerDetector.save_mapping()`
4. Le résultat est écrit dans `context/participants.json["role"]` pour chaque participant

**Important :** `_apply_speaker_roles()` nécessite que `speakers/speaker_mapping.json` existe déjà (lien SPEAKER_XX → participant_id). Ne pas l'appeler avant la création du mapping.

Le parser (`llm_parsing.parse_participant_entry`, PUR, testé par `tests/test_participant_parsing.py`) rend `{speaker_id, label (= NOM), function, role}` et tolère les surprises selon la LLM :
- `SPEAKER_XX [Prénom Nom — Fonction] : rôle détaillé` (gabarit du prompt v2.9 : le tiret long sépare TOUJOURS nom et fonction ; `split_label_function` accepte aussi « Nom (Fonction) » et « Nom, Fonction », jamais un tiret court collé — « Jean-Pierre » reste un nom)
- `SPEAKER_XX [Fonction A] : rôle détaillé` (fonction seule, sans nom)
- `SPEAKER_XX : Fonction A — rôle détaillé` (ancien gabarit) et `SPEAKER_XX : rôle`
- id en gras/code Markdown, crochets OU parenthèses, deux-points collé ou remplacé par un tiret, `speaker_xx` minuscule (canonisé ; un `PISTE_…` est repris tel quel)

Retour utilisateurs 2026-10 : la LLM mettait « Prénom Nom — Fonction » entre les crochets, le champ Nom de l'étape 5 recevait les deux et la fonction restait vide. Désormais la fonction suit sa propre voie (`speaker_roles_llm[id].function` → `speaker_projection.apply_speaker_roles` → `participants.json["function"]` ; pré-remplissage `mapped_func` en étape 5) et `normalize_speaker_role_info` rattrape aussi un label « Nom — Fonction » déjà stocké par une version antérieure. Ne pas hardcoder de métiers réels ou de domaines réels dans ces exemples ; utiliser des placeholders neutres (`Fonction A`, `Rôle A`, `Organisation A`).

### Lexique validé = consigne : le filet déterministe (2026-11-07)

Dix-sept commits de prompts (mai → novembre) n'ont jamais rendu CERTAINE l'application du lexique
validé à l'étape 6 : la LLM de correction en laissait, le titre/l'objectif/la synthèse rédigés à
l'étape 4 (AVANT le lexique) n'étaient jamais repassés, et une synthèse retouchée par l'humain
bloquait l'harmonisation de la relecture finale. Mesuré sur un job réel : « Théo » et la forme
validée mélangés dans le DOCX. Règle désormais en CODE, source unique `context/lexicon.py` :
1. **Après chaque passe LLM sur le SRT** (correction, relecture finale) :
   `phases/correction.apply_lexicon_safety_net` → `harmonize_srt` (texte des sous-titres seuls,
   jamais index/timecodes/préfixe `SPEAKER_XX(Nom):`), nombre de remplacements journalisé.
2. **Au rendu de tout livrable** : DOCX (`generate_docx_report` : titre, sujet, objectif, ordre du
   jour, synthèses — y compris celle éditée à l'étape 4 —, données structurées, verbatim),
   `summary.md` du paquet, fiche de réunion (`project_card(lexicon=…)`, CARD_VERSION 3, le lexique
   entre dans l'empreinte), sources de « Discuter » (`ask_meetings/sources`). Les FICHIERS du job
   ne sont jamais modifiés par le rendu.
3. **Ce qui ne se remplace jamais** : formes validées « A / B » (ambiguës) ; en verbatim, les
   expansions multi-mots d'un sigle ; les `mentions` ; une forme validée qui porte une
   ponctuation de phrase (« , ; : ! ? » : un bout de phrase, pas un terme) ; une variante qui
   est la forme validée d'un AUTRE terme (`sans_variantes_douteuses`, vécu 2026-11-08 job
   fd68c18b : « Cloud » saisi en variante → « Cloudé » → « cloud » → bout de phrase, 5 fois
   dans le SRT livré là où la LLM avait refusé). Les refus sont DITS dans le rapport qualité
   (`lexicon_substitution_refused`), jamais appliqués ni tus. Mot entier, casse ignorée, **une
   seule passe** (`apply_validated_forms` : la sortie d'un remplacement n'est jamais l'entrée
   d'un autre). Ces règles valent pour une saisie HUMAINE : une variante n'est « fautive par
   définition » que quand la LLM l'a observée.
4. **Vérifier sur le LIVRABLE** (DOCX, `count_remaining_variants`), jamais seulement sur le SRT —
   c'est l'erreur de méthode qui a masqué le défaut pendant six mois.

### Lexiques centralisés (admin / admin groupe → section 6)
Les lexiques centralisés sont gérés depuis `/admin/lexicons` par les admins globaux et les admins de groupe. Ils sont stockés en base (`group_lexicons`, `group_lexicon_entries`) et ne remplacent jamais le fichier de session validé par l'utilisateur.

Règles de périmètre :
- Un admin global peut créer un lexique global ou de groupe.
- Un admin de groupe ne peut créer/modifier que les lexiques des groupes qu'il administre.
- Le pré-remplissage d'un job utilise les lexiques du propriétaire du job et les lexiques globaux, même si le job est consulté par un admin ou par un membre d'un autre groupe.
- Si `context/session_lexicon.json` existe déjà et contient des entrées, il reste l'autorité UI ; les lexiques centraux disponibles sont seulement affichés comme contexte.

Flux étape 6 :
1. `web.pages_routes._central_lexicon_context()` charge les lexiques accessibles au job.
2. `context/selected_lexicons.json` limite les lexiques cochés pour ce job. Si le fichier est absent, tous les lexiques accessibles sont sélectionnés.
3. `prefilter_lexicon_entries_for_display()` réduit les entrées centrales affichées : terme/variante détecté dans le transcript ou résumé, priorité `critique`/`importante`, limite douce d'affichage. Chaque entrée gardée reçoit `_display_reason` pour l'explication UI.
4. `merge_lexicon_entries()` fusionne central filtré + termes suspects LLM ; une session existante garde la priorité.
5. `LexiconManager.save()` conserve les métadonnées `source`, `central_entry_id`, `central_lexicon_id`, `central_lexicon_name`, `_display_reason`.
6. `WorkflowRunner.run_correction()` écrit `context/session_lexicon_filtered.json` et transmet ce fichier filtré à la LLM : termes présents par forme/variante + priorités `critique`/`importante` conservées en préservation.

Ne pas envoyer un lexique central complet et volumineux à la LLM sans filtrage par SRT : cela augmente le bruit et le risque de correction hors contexte.
Ne pas écraser `session_lexicon.json` quand l'utilisateur change seulement les cases de lexiques : `/api/jobs/<id>/selected-lexicons` ne sauvegarde que la sélection et recharge le préremplissage.
Les fiches `/admin/lexicons/<id>` affichent les statistiques d'usage et les contrôles qualité calculés par `CentralLexiconStore.usage_stats()` et `quality_issues()` ; ces signaux restent informatifs et ne bloquent pas la sauvegarde.

### Récupération des opencode orphelins au démarrage
`job_executor._kill_orphaned_opencode(job_id, jobs_dir, sl)` tue les processus opencode de TranscrIA laissés vivants après un redémarrage brutal. Il lit les fichiers `.opencode.pid` dans `jobs/<id>/` (écrits par `OpenCodeRunner.run()`). La réconciliation est appelée automatiquement par `init_job_executor()` au démarrage du service.

### Config singleton
`get_config()` retourne un singleton chargé une fois au démarrage. `set_config()` le met à jour en mémoire. `save_config()` écrit sur disque. Les modules qui capturent `get_config()` au démarrage ne voient pas les mises à jour ultérieures.

### Installation et bootstrap
`install.sh` ne porte plus la logique métier : il fait le **bootstrap** (prérequis, choix de l'interpréteur, activation du venv) puis **délègue** chaque phase à `python -m transcria.installer.cli <phase|helper>` (17 phases + 9 helpers testés, à runner sous-processus injectable — l'unique point d'entrée Python du script depuis C6). Toute évolution de la logique d'installation va dans `transcria/installer/`, pas dans le shell. `scripts/bootstrap_config.py` génère `config.yaml` en fusionnant `config.example.yaml` avec les valeurs auto-détectées (`SystemDetector` : GPUs, binaires, chemins). Le fichier `.env` porte les secrets (`TRANSCRIA_SECRET`, `HF_TOKEN`).

### Déploiement conteneurisé (Docker, P5)
Un conteneur ne lance **jamais** `install.sh` : l'entrypoint applicatif est `python -m transcria.deploy.entrypoint <role>` (web|scheduler|resource-node|migrate|all) — il valide les invariants (config présente, PostgreSQL obligatoire, SQLite refusé), attend la base, puis `exec` le serveur du rôle. `migrate` est un job one-shot ; `all` = tout-en-un de test. L'accès GPU passe par **CDI** (`--device nvidia.com/gpu=…`, pas `--gpus all`) ; activation hôte via `scripts/setup_docker_gpu.sh`. Détails : `docs/DOCKER.md`.

Deux invariants d'image à respecter (vérifiés par les 3 modes en E2E, 2026-06-23) :
- **opencode dans TOUTE image dont un rôle exécute des phases LLM** (`scheduler`, `all`). Les images `install.sh` (`Dockerfile.worker`/`Dockerfile.resource-node`) l'installent via la SECTION 9 d'install.sh ; l'image de base (`Dockerfile`, construite par `pip install`) l'installe **explicitement** via l'installateur officiel (sinon les phases LLM échouent — bug corrigé). Ajouter un rôle LLM ⇒ s'assurer qu'opencode est dans son image.
- **La LLM d'arbitrage n'est JAMAIS embarquée dans l'image applicative** (ni base, ni all-in-one) : c'est toujours un endpoint OpenAI externe. En all-in-one, pour une LLM sur l'hôte → `TRANSCRIA_ARBITRAGE_LLM_HOST=host.docker.internal` + `extra_hosts: ["host.docker.internal:host-gateway"]` (cf. source unique de résolution, section opencode).

## Pièges connus

### Sentinelle `_apply_llm_suggestions` — comparaison exacte uniquement
`WorkflowRunner._apply_llm_suggestions()` (runner.py) garde un test d'early return pour détecter un résumé indisponible. Ce test est intentionnellement une **comparaison exacte** :
```python
if not summary_text or summary_text.strip() == "Résumé indisponible.":
```
Ne jamais le remplacer par `"indisponible" in summary_text.lower()` : un résumé valide peut contenir ce mot dans son corps (ex : "fallback quand X est indisponible"), ce qui causerait un faux positif silencieux — `meeting_context.json` resterait non mis à jour sans aucun log d'erreur. La sentinelle `"Résumé indisponible."` est la seule valeur retournée par `run_summary()` quand opencode ne produit rien.

### opencode — deux lignes (v1 et v2) supportées, jamais choisies pour l'exploitant
Depuis 2026-09, opencode vit en deux lignes maintenues en parallèle : v1 (`opencode-ai`,
binaire autonome) et v2 (`@opencode/cli`, clients + serveur partagé). Même nom de binaire,
non installables côte à côte, mises à jour automatiques. Règles (lu au source v2.0.19) :
- **L'invocation dépend de la version MAJEURE**, lue par `opencode --version` à chaque lancement
  (`transcria/llm_tools/opencode_cli.py`, pur, testé) : v1 = `run --dir <scratch>` ; v2 =
  `run --standalone` (JAMAIS le serveur partagé : il ignore `XDG_DATA_HOME` par run et survit au
  kill du client) + `PWD=<scratch>` (la v2 lit sa racine de projet dans `PWD` avant le cwd réel ;
  `--dir` n'existe plus et fait échouer le run). Version illisible ⇒ ligne v1.
- **Tuer = le groupe de process** (`start_new_session` + `killpg`) : wrapper npm et serveur privé
  v2 sont des enfants. Les `.opencode.pid` vivent dans le SCRATCH d'agent (`<agent_work_root>/<job>/`),
  c'est là que la réconciliation les cherche.
- **L'installeur n'écrase jamais un opencode existant** (v1 ou v2, utilisé tel quel — une v1
  trouvée est AVERTIE, événement `found-v1`) ; en son absence il pose une **copie privée épinglée**
  (`OPENCODE_PINNED_VERSION`, **ligne v2 depuis 2026-11-07**, via le script officiel v2
  `opencode.ai/v2/install` — le script v1 REFUSE une release ≥ 2 ; `install_url_for_version` choisit)
  sous `~/.transcria/opencode/` (HOME du service) avec `--no-modify-path` — rien sur le PATH, le
  pipeline lit `workflow.arbitration_llm.opencode_bin`. Le Dockerfile de base épingle la même
  version ET la même URL (garde `test_docker_sync.py`).
- **Panne RECONNUE ⇒ remède automatique, jamais silencieux** (`llm_tools/opencode_remediation.py`,
  2026-11-07) : `OpenCodeRunner.run` classe la sortie (`classify_failure` : signature
  `AI_TypeValidationError … tool_calls[0].id … received undefined` = `sdk_tool_call_incompat`, la
  v1 face au flux d'outils d'un modèle non natif chez un fournisseur cloud). Si le binaire est en
  ligne v1 et qu'un **v2 de confiance** existe sur la machine (`find_v2_binary` : propriétaire
  root / compte du service / propriétaire de `config.yaml`, non modifiable par d'autres — on
  n'exécute jamais un fichier douteux), la configuration **bascule** (`switch_binary` : config.yaml
  diff minimal + mémoire + audit `config_opencode_switch` + trace `opencode_bin_previous`, **annulable**
  depuis l'écran « LLM d'arbitrage ») et le run est rejoué UNE fois. Sans v2 : la cause est NOMMÉE
  (`cause_text`, bandeau du wizard, `summary_llm_error_kind`), les phases ne retentent pas
  (`HARD_FAILURE_KINDS`), l'écran propose « Installer opencode v2 » (copie privée épinglée) et
  « Tester la LLM maintenant » (`opencode_smoke.run_opencode_smoke`, partagé avec le doctor ; proposé
  aussi au clic « Je valide »). Le doctor avertit « ligne v1 + fournisseur cloud ». Toute nouvelle
  panne à remède mécanique suit ce motif : signature pure, remède borné, trace annulable.
- Les clés v1 de `opencode.json` (`provider`, `permission`) sont lues et traduites par la v2 :
  un seul fichier sert les deux. Format des événements `--format json` (`text`/`tool_use` avec
  `part.text`/`part.tool`) vérifié identique en v2 sur un run réel.

### opencode v1 (1.18.x) et les modèles GLM servis par Mistral — chunks `tool_calls` sans `id`
Vécu 2026-11-07 (première qualification cloud réelle) : avec le binaire v1 `opencode-ai` 1.18.22 du
service, `mistral/zai-glm-5-3` échoue à CHAQUE appel d'outil : `AI_TypeValidationError … choices[0]
.delta.tool_calls[0].id : expected string, received undefined` — Mistral streame les deltas d'outil de
GLM sans `id`, le `@ai-sdk/mistral` embarqué dans cette v1 les refuse. Les modèles natifs Mistral
(`mistral-medium-latest`…) passent avec la même v1 ; la ligne **v2** (2.2.5, `--standalone`) passe
avec GLM. Diagnostic en 3 appels payants minuscules (« écris OK dans test.txt », force un tool call).
Parade sur cette machine : `workflow.arbitration_llm.opencode_bin` → le binaire v2. Le doctor
`--llm-smoke` est le test à lancer après tout changement fournisseur/modèle — son PREMIER run avec un
binaire v2 fraîchement pointé peut dépasser 120 s (initialisation), le second répond en 9 s.

### opencode — provider `local` requis dans `~/.config/opencode/opencode.json`
`OpenCodeRunner` invoque opencode avec `--model <provider>/<model>` depuis `workflow.summary_llm.model_id` ou `workflow.arbitration_llm.model_id` (exemple : `local/arbitrage`). Dans opencode, le préfixe `local/` désigne un provider nommé `local`. Ce provider **doit** être déclaré dans `~/.config/opencode/opencode.json` pointant sur le serveur llama.cpp (port 8080 par défaut, ou `NODE_IP:8080` en topologie distribuée). Sans cette entrée, opencode ne sait pas résoudre `local/` → les appels LLM échouent silencieusement et `summary.md` conserve le placeholder.

**Hôte/port de l'arbitrage = SOURCE UNIQUE.** L'URL du provider opencode (écrite au boot conteneur par `provision_opencode` → `opencode_setup.default_base_url`) **et** la sonde/cycle de vie (`VRAMManager`) résolvent l'endpoint via la **même** fonction `opencode_setup.resolve_arbitrage_endpoint` : hôte = env `TRANSCRIA_ARBITRAGE_LLM_HOST` > `services.arbitrage_llm_host` > `127.0.0.1` ; port = `services.arbitrage_llm_port` (compat `qwen_port`) défaut 8080. **Ne JAMAIS relire `services.arbitrage_llm_host` à la main ailleurs** — sinon opencode et la sonde divergent (bug réel : opencode pointait `127.0.0.1` quand l'hôte n'était fixé que par l'env).

**Ne pas écrire ce fichier à la main** : utiliser `venv/bin/python scripts/setup_opencode.py` (idempotent, format correct, ne casse pas une config existante). Helpers sous-jacents : `transcria/llm_tools/opencode_setup.py` (`find_opencode_binary`, `ensure_local_provider`) et `transcria/gpu/arbitrage_endpoint.py` (`resolve_arbitrage_endpoint`) — découpe du rangement 2026-07-30. Format **courant** produit (≠ ancien `providers`/`type:openai`/`validate`) :
```json
{
  "$schema": "https://opencode.ai/config.json",
  "provider": {
    "local": {
      "npm": "@ai-sdk/openai-compatible",
      "name": "LLM d'arbitrage (local)",
      "options": { "baseURL": "http://127.0.0.1:8080/v1", "apiKey": "dummy-key", "timeout": 9999999 },
      "models": { "arbitrage": { "name": "LLM d'arbitrage (local)" } }
    }
  }
}
```
**Convention : alias générique `arbitrage`.** On utilise délibérément le **même nom stable** partout — clé `models` d'opencode (`arbitrage`), `model_id` de config (`local/arbitrage`), `--alias` de llama-server (`arbitrage`) et `services.arbitrage_api_model_id` (`arbitrage`). But : pouvoir **changer le modèle réellement servi** (palier VRAM : LFM2.5-8B, Qwen3.5-9B, Gemma 4, Qwen3.6-35B…) en ne touchant **qu'au script de lancement**, sans jamais modifier `config.yaml` ni `opencode.json`. L'alias ne décrit donc PAS le modèle servi — c'est voulu. llama.cpp ignore de toute façon le champ `model` de la requête et sert le modèle chargé ; `services.arbitrage_api_model_id` permet au doctor de vérifier que l'alias attendu (`arbitrage`) est bien celui rapporté par le serveur.

**Profils par palier VRAM (`scripts/arbitrage_profiles/<palier>_<modèle>.sh`).** Un profil par palier (8/12/16/24/32/48/64 Go ; 48/64 = Qwen4-35B-A3B depuis 2026-12-05 : GGUF en DEUX parties — poids + table n-gram de 21,8 Go gardée en RAM par `-ot per_layer_token_embd=CPU` ; `installer/tiers.gguf_split_parts` = toutes les parties, pour le téléchargement et la présence ; `ram_gb` du catalogue / `Tier.ram_mb` = RAM exigée, vérifiée par le planner ; `min_llama` du palier = version llama.cpp propre au modèle, passée au détecteur — v1.1.1 pour Qwen4), chacun avec les **params d'échantillonnage OFFICIELS** du modèle (source HF en en-tête — Qwen ≈ temp 0.6, Gemma ≈ temp 1.0 ; ne JAMAIS recopier les params d'un autre modèle), KV cache Q8, et un contexte calé sur la VRAM du palier (131K pour le 8 Go et 192K pour 12/32 Go → garde ≥1 Go libre ; 256K ailleurs). Les chemins sont **portables** via `${MODELS_DIR:-…}` et `${LLAMA_SERVER:-…}` : `install.sh` écrit les bons défauts pour la machine (répertoire modèles choisi, `llama-server` **détecté ET qualifié** — module PUR `transcria/llm_tools/llama_runtime.py` + CLI `scripts/detect_llama_server.py` : recherche élargie, version réelle ≥ b9630 résolue via l'**arbre git** car le numéro de `--version` est **non fiable** (un vrai b9632 affiche `579`), résolution des `.so` par `ldd` (RPATH/conda), build CUDA — un binaire trouvé mais qui *ne chargera pas* est signalé à l'install, pas au 1ᵉʳ run ; **`critical` = SEULES les libs manquantes** (= ne démarre pas, indépendant du modèle), **toute version trop basse ⇒ avertissement** (besoin ≥ b9630 relatif au modèle gated-delta/gemma4 ; rien n'est de toute façon bloquant — l'install propose quand même le binaire)) au moment de la sélection, puis `scripts/switch_arbitrage_llm.sh <palier>` recopie le profil choisi sur `launch_arbitrage.sh`. Les profils honorent un `LLAMA_LD_LIBRARY_PATH` fourni par l'environnement (escape-hatch pour un env de libs non standard). La **sélection du palier** se fait par **placement réel** (module PUR `transcria/gpu/llm_placement.py` : empreintes mesurées + faisabilité mono/split carte par carte — jamais le choix « à la somme » qui OOMait sur 2×8 Go, cartes hétérogènes, ou 2 cartes pour un profil 3-cartes), et la **calibration VRAM par carte** (`gpu.llm_vram_mb`/`llm_gpu_indices`/`llm_vram_mb_per_gpu`) est écrite par le planner (`scripts/plan_llm_placement.py … --apply` via `transcria/config/gpu_calibration.py` — round-trip ruamel non destructif, **pas** le `sed` du `switch` qui échoue en silence sur les listes YAML par blocs). `scripts/check_arbitrage_llm.sh` (mode `verify`) **mesure** ensuite la VRAM réelle par carte vs le déclaré (dérive / marge critique / débordement) **et qualifie le binaire `llama-server`** (version git / libs / CUDA, via le détecteur). **Toute nouvelle quantification/modèle de palier doit être validée par lecture** (cf. `docs/archive/BENCH_LLM_PALIERS.md`) — pas un score auto : un Q4 peut émettre des artefacts (glyphes/JSON cassés) qu'un Q5/Q6 du même modèle n'a pas.

### Prompts LLM (`configs/prompts/`) — versions courantes et contrats du parseur

Déplacé dans `configs/prompts/CLAUDE.md` (chargé quand on travaille sous `configs/prompts/`) : historique `correction_prompt.txt` v1.5→v2.2, `summary_prompt.txt` v2.0→v2.8, phase de relecture finale (A+C+D+G), rendu Markdown du DOCX. **À lire aussi avant de toucher `llm_parsing.py`, `opencode_runner.py` ou `phases/final_review.py`** : les sections `## Participants probables` / `## Termes douteux à valider` et le format des termes sont des contrats de parsing.

### Cohere ne fait PAS de diarization
`CohereTranscriber.transcribe()` retourne `{start, end, text}` — **pas de `speaker`**. Les labels de locuteurs viennent uniquement de pyannote via `_apply_speakers()`.

### `job_context.yaml` n'est pas garanti avant toutes les phases LLM
Le résumé LLM tente de lire `context/job_context.yaml`, mais ce fichier n'est construit qu'après le mapping locuteurs et le lexique. Le code tolère un chemin absent — ne pas supposer sa présence avant ces étapes.

### Mode debug et speechbrain/k2_fsa
`server.debug: true` active le reloader Werkzeug, qui recharge les modules CUDA et provoque un crash avec `speechbrain`/`k2_fsa` (importés par pyannote). **Toujours garder `debug: false` en production.**

### `exclusive_turns` absent au premier run
Lors du tout premier job, `speaker_turns.json` n'existe pas encore quand la transcription finale tourne. `Transcriber.transcribe()` bascule automatiquement en mode 30s_fallback. C'est normal : `exclusive_turns` est produit par la phase summary (étape 3), qui précède toujours la transcription finale (étape 7).

### `CohereTranscriber` — ne pas passer `audio_path=None` sans `audio_array`
Si `audio_path=None` et `audio_array=None`, `librosa.load(None)` lèvera une exception. Toujours fournir l'un ou l'autre. Le mode `audio_array` est réservé au chunking interne — les appels externes utilisent `audio_path`.

### VAD Silero — fallback transparent et activation séparée
`SileroVAD` est utilisé en pré-transcription par `SummaryGenerator` si `workflow.vad.enabled_summary=true`. La transcription finale a le VAD désactivé par défaut (`enabled_final=false`) et l'auto-activation sur audio dégradé aussi (`auto_enable_final_on_degraded=false`). Le VAD interne de Whisper (`vad_filter`) est également désactivé par défaut. Voir `docs/archive/VAD_OR_NOT.md` pour l'analyse complète. Si `faster_whisper` n'est pas installé, `SileroVAD.available` retourne `False` et les appelants basculent en chunking 30s fixe sans erreur.

### Qualité SRT — garde-fous déterministes
`QualityReporter` signale maintenant une charge de relecture (`review_load`) avec noms de locuteurs modifiés, segments marqués étrangers, segments non latins et segments courts suspects. Les marqueurs courts de bruit ASR sont configurables via `quality.asr_noise_markers`; ne pas ajouter de phrases métier ou de cas client dans le code pour ces heuristiques.

### tests/ couvre le métier, moins les intégrations GPU
La suite pytest dans les modules `test_*.py` (plus E2E) couvre stores, config, contexte, qualité, exports, routes Flask et workflow (~4 100 tests). La plupart mockent les dépendances GPU/LLM. `test_e2e_workflow.py` requiert un vrai GPU.

**Conventions posées par les vagues C4/C5 (à SUIVRE pour tout nouveau test) :**
- **Doublures officielles** : `tests/builders/` (`make_config` sur les défauts du loader + `_deep_merge`, `make_job`, `make_job_stub`, seeders d'artefacts) et `tests/fakes/` (`FakeConsole`, `InMemoryJobFilesystem`, `fake_gpu_info`, `FakeArbitrageVram`, `FakeLlmLockAllocator`, `FakeLlmExecutor`, `FakeJobStore`, `FakeWorkflowRunner`) — import top-level `from builders import …` / `from fakes import …` (tests/ est sur sys.path). NE PAS recréer de doublure locale si une officielle existe.
- **Piège de config** : le loader active `workflow.multi_stt.enabled: true` par défaut — le COUPER explicitement dans les configs de test de pipeline (divergence documentée C3).
- **Patcher LE CONSOMMATEUR, jamais la source** : les imports internes sont en tête (C5), donc `monkeypatch.setattr(module_consommateur, "symbole", fake)` — un patch sur le module SOURCE ne porte plus (13 coutures re-pointées pendant C5 en témoignent). Exceptions patchées à la source : attributs de CLASSE (`WorkflowRunner.run_summary`) et accès PAR MODULE explicites (`from x import y as module` + `module.attr`).
- **Test étoile polaire** (`tests/test_pipeline_no_infra.py`) : le pipeline complet + reprise + échec tournent SANS Flask/PG/GPU en < 1 s — le garder vert et l'imiter pour tester de l'orchestration.
- **Marqueurs** : `integration` (vrais sockets TCP), `gpu_e2e` (Docker+GPU, TRANSCRIA_GPU_E2E=1), `gpu_real` (smoke matériel RÉEL, TRANSCRIA_GPU_REAL=1, jamais en CI — filet du refactor GPU : `tests/test_gpu_real_smoke.py` doit rester vert sur la machine avant/après tout changement gpu/).
- **Charge GPU** : tout changement de concurrence GPU/verrous rejoue la campagne (`scripts/bench/load_test.py --jobs 3` en all-in-one, cf. `docs/archive/PLAN_TEST_CHARGE.md`) — elle a attrapé 5 vrais bugs de concurrence à ce jour.

### `_inject_speaker_genders` — ordre d'appel et prérequis disque
`_inject_speaker_genders(fs, audio_scene)` lit `speakers/speaker_turns.json` directement sur le filesystem du job. Elle doit donc être appelée **après** que la diarisation ait écrit ce fichier. Dans le flow résumé (`_run_pyannote_after_transcription`), ce fichier est écrit par `run_speaker_detection` juste avant — ordre garanti. Dans le pipeline qualité (`run_diarization`), ce fichier est écrit par `DiarizerService.diarize()` juste avant l'appel — ordre garanti. `audio_scene` peut être un dict vide (la méthode retourne `{}` sans erreur si `gender_segments` est absent).

### PostgreSQL — encodage UTF8 requis (jamais SQL_ASCII)
Une base héritée d'un cluster `initdb`-é sans locale est en `SQL_ASCII` : texte stocké **sans
validation d'encodage**, fonctions texte serveur byte-wise, et psycopg3 renvoie les colonnes
texte en `bytes` pour tout client qui ne force pas `client_encoding` (symptôme vu en local :
`StringDataRightTruncation` sur un INSERT avec un id en bytes). Défense en profondeur, à ne pas
détricoter : `install.sh` crée la base avec `ENCODING 'UTF8' TEMPLATE template0` (+ garde sur
base existante) ; `app.engine_options()` force `client_encoding=utf8` sur toutes les connexions
PostgreSQL (+ WARNING au démarrage si serveur ≠ UTF8) ; `doctor` a un check « Base de données
(encodage) » ; `tests/conftest.py` pose `PGCLIENTENCODING=UTF8` (les bases jetables pytest
héritent de `template1`). Migration d'une base existante : docs/INSTALL.md § « Encodage de la
base ». Ne jamais écrire un `CREATE DATABASE` (code, script ou doc) sans clause d'encodage.

### Réseau d'entreprise — proxy dans `.env`, modèles pré-téléchargés, jamais de download bloquant
Le service systemd n'hérite pas de l'environnement du shell : un proxy connu du seul shell rend
les téléchargements de modèles impossibles depuis le service — au pire la connexion directe est
**silencieusement absorbée** et le téléchargement **pend sans timeout** (incident SQUIM du
12/06/2026 : `urlopen` torchaudio gelé → préflight figé → job bloqué en `uploaded`). Défenses :
proxy persisté dans `.env` (lu par systemd ET python-dotenv ; `install.sh` le détecte et le
propose), check doctor « Modèles locaux (cache) » (`expected_model_assets()` pur, dérivé de la
config), timeout socket autour du chargement SQUIM (échec propre → préflight poursuivi sans
SQUIM, par design best-effort). Règle pour tout nouveau modèle : prévoir le pré-téléchargement
(docs/INSTALL.md § « Réseau d'entreprise »), l'ajouter à `expected_model_assets()`, et ne JAMAIS
introduire un téléchargement runtime sans timeout — un échec réseau doit être un échec rapide et
logué, pas un gel.

### E2E : utiliser impérativement `venv/bin/python`, pas `python`
Le Python système (3.13, `/usr/bin/python`) n'a pas accès aux packages du venv (`pyannote`, `torch`, `cohere_transcriber`). Lancer `python tests/test_e2e_workflow.py` depuis le système donne « pyannote non disponible » silencieusement. Toujours utiliser `venv/bin/python tests/test_e2e_workflow.py` ou activer le venv au préalable (`source venv/bin/activate`).

## Règles absolues

1. **Toujours** vérifier `_require_job_access(job, current_user)` dans les routes API qui modifient un job.
2. **Jamais** committer `config.yaml` (contient des chemins absolus de production) ni `.env` (secrets).
3. **Toujours** passer `config: dict` en paramètre aux fonctions du moteur, jamais `get_config()` direct (sauf dans les routes).
4. **Ne pas** modifier `JobState` ou `WORKFLOW_STEPS` sans mettre à jour `WorkflowState.compute_statuses()`.
5. **Ne pas** ajouter de nouveaux fichiers runtime dans l'arborescence job ou le stockage sensible (`voices/`) sans documenter dans `DATA_MODEL.md`. Fichiers existants à ne pas supprimer sans mise à jour de `DATA_MODEL.md` : `metadata/audio_scene.json`, `metadata/audio_quality_decision.json`, `metadata/audio_normalization.json`, `metadata/audio_scene_filter.json`, `metadata/audio_preflight.json`, `metadata/audio_denoise.json`, `metadata/stt_corpus.json`, `metadata/audio_excerpts/*.wav`, `speakers/diarization_audio.json`, `speakers/diarization_16k_mono.wav`, `speakers/diarization_checkpoint.json`, `speakers/speaker_embeddings.json`, `speakers/voice_matches.json`.
6. **Toujours** préserver les champs LLM dans `MeetingContextManager.save()` (la liste `llm_fields`).
7. **Toujours** garder cohérents `meeting_context.json` et `job_context.yaml/json` quand un champ alimente le LLM de correction.
8. **Toujours** protéger les endpoints système JSON avec les mêmes permissions que les pages HTML équivalentes.
9. **Toujours** passer par `workflow/transitions.py` pour la logique de lancement/annulation/reprise de traitement.
10. **Ne jamais** tuer un processus opencode par nom de processus — utiliser uniquement les fichiers `.opencode.pid` dans le répertoire du job (cf. `_kill_orphaned_opencode`). Il peut y avoir d'autres opencode sur la machine non liés à TranscrIA.
11. **Ne jamais** hardcoder un domaine métier réel dans les prompts, le code applicatif, l'UI ou les tests (exemples : organismes, sigles, produits, secteurs, métiers issus de jobs réels). TranscrIA doit rester neutre et réutilisable par tout type d'organisation. Les exemples doivent utiliser des placeholders génériques (`SIGLE_A`, `Organisation A`, `Terme métier A`, `Variante phonétique A`) et le code ne doit contenir aucun mapping métier spécifique.
12. **Toujours** appliquer la même règle d'accès groupe sur les pages et API job : si un membre peut voir un job via groupe, les endpoints job correspondants doivent passer par `_require_job_access()` ou une vérification équivalente.

## Documentation complémentaire

| Fichier | Contenu |
|---|---|
| `docs/INSTALL.md` | Guide d'installation complet (install.sh, venv, modèles, service systemd, dépannage) — version anglaise CONDENSÉE : `docs/INSTALL.en.md` (le français reste la référence exhaustive) |
| `docs/DOCKER.md` | Déploiement conteneurisé : quickstart turnkey, image, compose, GPU (CDI), variables, rollback — traduction anglaise 1:1 : `docs/DOCKER.en.md` (à maintenir en MIROIR à chaque édition du français) |
| `docs/TECHNICAL.md` | Architecture détaillée, flux de données, API REST, pipeline GPU |
| `docs/DATA_MODEL.md` | Schéma de données, états, transitions, arborescence disque |
| `docs/CONFIG_REFERENCE.md` | Référence complète des paramètres config.yaml |
| `docs/archive/VAD_OR_NOT.md` | Analyse des systèmes VAD, tests comparatifs, recommandations par type de fichier |
| `docs/archive/PARAKEET_STT_INTEGRATION.md` | Intégration du backend Parakeet TDT 0.6B v3 (NeMo) |
| `docs/SERVICE_RESSOURCES_GPU.md` | Inférence distante v1 : topologies frontale/ressources, autonomie VRAM du STT (A/B/C), `/capabilities`, mode dégradé |
| `docs/MIGRATION_API_SERVEUR_GPU.md` | Contrat d'API du nœud de ressources distant (implémenté ; renvois §4bis depuis `inference_service/`) |
| `docs/archive/UI_REUNIONS_WORKFLOW.md` | Plan directeur du parcours RÉUNIONS (vagues 0-5, toutes livrées) : planification, runner, étape 5 |
| `docs/archive/VAGUE5_PISTES_SEPAREES.md` | Pistes séparées, STT par piste, sous-diarisation des micros partagés, suivi en direct provisoire |
| `docs/VISIO_ZOOM_RUNNER.md` | Bots Visio (LiveKit) et Zoom (SDK) sur le parcours complet + bancs de gates automatisés |
| `docs/ZOOM_GRATUIT_ADMIN.md` | Guide admin Zoom : créer l'app Meeting SDK (compte gratuit ET entreprise), diagnostic |
| `docs/MEET_TEAMS_ADMIN.md` | Guide admin Meet et Teams (connecteurs post-réunion) : permissions, pannes MUETTES, ordre conseillé |
| `docs/RUNNER_DISTANT_KIT.md` | Poser un meeting-runner sur une AUTRE machine (script généré depuis /admin/connecteurs) |
| `docs/TEMPS_REEL_REUNIONS.md` | Plan directeur temps réel & connecteurs : les trois voies d'ingestion, étude comparée par plateforme |
| `docs/BOT_REUNION.md` | Le bot de réunion : cycle de vie, états, capture, identité affichée, gardes |
| `docs/SECURITY_MODEL.md` | Modèle de sécurité : rôles, sessions, en-têtes, secrets, durcissement HTTP(S) opt-in |
| `docs/GESTION_IDENTITE.md` | Identité d'entreprise : OIDC, proxy de confiance, LDAP/AD, jetons d'API, break-glass |
| `docs/AUDIT_DPO.md` | Traçabilité et rétention pour un délégué à la protection des données |
| `docs/API_REFERENCE.md` | Surface HTTP complète (GÉNÉRÉE — `scripts/generate_api_reference.py`) |
| `docs/UPGRADE.md` | Montée de version : sauvegarde, migration, restauration, rollback |
| `docs/RELEASE.md` | **Mainteneurs** — procédure de PUBLICATION d'une version : gates, E2E réel, gate d'installation en distro vierge, règle C7, revue documentaire et critères d'archivage, tag, images, notes de release. Partie mécanique exécutable : `scripts/release_check.py` |
| `docs/STOCKAGE_PARTAGE_JOBS.md` | Magasin de fichiers partagé via PostgreSQL (topologie split sans disque commun) |
| `docs/PIPELINE_REPRISE.md` | Reprise du pipeline : checkpoints, empreintes de provenance, invalidation aval |
| `docs/LLM_BACKENDS.md` | Backends LLM d'arbitrage : script local, Ollama, HTTP compatible OpenAI |
| `docs/LLM_TIERS.md` | Profils LLM par palier de VRAM (12 → 64 Go) |
| `docs/EXTERNAL_STT_RUNTIMES.md` | Runtimes STT servis (audio.cpp, parakeet.cpp) : cycle de vie, santé, VRAM |
| `docs/BENCHMARKING.md` | Méthode de banc : protocole, métriques, reproductibilité |
| `docs/STT_BENCHMARK_REAL_MEETINGS.md` | Banc sur réunions réelles (anonymisé) : WER/CER par backend |
| `docs/STT_CORPUS.md` | Constitution du corpus de référence |
| `docs/PISTES_AMELIORATION.md` | Backlog technique : ce qui est identifié, pas encore décidé |
| `docs/LLM_CLOUD.md` | **Plan + statut (lots A-C livrés, D docs en cours, E qualification réelle à faire)** : LLM d'arbitrage chez un fournisseur externe (passe-plat) — `services.backend: cloud`, clé par variable d'env, validation admin en base, bandeau permanent, interdiction par groupe, provenance par job, palier zéro GPU |
| `docs/DISCUTER_REUNIONS.md` | **Plan + statut (lots 0 à C livrés : fiches, demandes/worker, pages /meetings/ask et /meetings/actions ; D docs, E qualification réelle à faire)** : « discuter avec mes réunions » — demandes consommées par le worker (jamais de LLM depuis le web), escalade fiches → synthèse effective → SRT, citations vérifiées, vue « Mes actions » ; § 6 = journal des lots et écarts mesurés avec le plan |
| `docs/ATTRIBUTION_LOCUTEURS_RESUME.md` | Descriptions LLM sur le mauvais SPEAKER_XX à l'étape Résumé : cause (transcription rapide sans étiquettes), contraintes (> 8 voix, numéros stables), 5 options, **mesure sur 3 réunions réelles** (option A `workflow.summary_by_turns` : 18/19 justes contre 11/19, +15 à +25 % de durée) — activée PAR DÉFAUT (0.4.8), `false` = repli rapide |
| `docs/DIARISATION_ETUDE_2026_12.md` | Étude de la diarisation au-delà de 8 voix (21 enregistrements, dont les corpus publics ICSI et AMI) : pyannote au plafond de ses empreintes, onze pistes essayées sans gain, **défaut mesuré** du regroupement de secours de pyannote quand un nombre ou une fourchette de locuteurs est saisi, signal « les deux diariseurs divergent » ; suites retenues et pistes à ne pas entreprendre |
| `docs/TESTERS.md` | Guide des testeurs externes |
| `docs/PRESENTATION.md` / `.en.md` | Présentation non technique (français / anglais) |
