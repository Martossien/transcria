# Sauvegarde, restauration et mise à niveau

> Chantier d'origine : C1.1/C1.2 (docs/archive/RELEASE_0.2.0.md). Tout est **local** (pas
> de destination distante de sauvegarde). Les commandes s'exécutent avec le venv du projet
> et la même configuration (`TRANSCRIA_CONFIG`, `TRANSCRIA_DATABASE_URL`) que le service.

## Ce qui est protégé

| Donnée | Contenu | Dans la sauvegarde |
|---|---|---|
| Base | PostgreSQL (`pg_dump -Fc`) ou SQLite (copie à chaud) | ✅ |
| `jobs/` | Livrables, artefacts, brouillons de l'éditeur | ✅ (audio original optionnel) |
| `voices/` | Empreintes biométriques (sensible) | ✅ |
| `config.yaml` | Configuration | ✅ |
| `configs/prompts/` | Prompts personnalisés | ✅ |
| `.env` | Secrets (HF_TOKEN…) | ❌ jamais copié — **seule son empreinte** figure au manifeste |

Chaque archive porte un **manifeste** (version de l'app, révision Alembic, sommes
sha256) et des permissions `600` (elle contient config + données).

## Sauvegarder

```bash
# Archive horodatée dans ./backups, en gardant les 7 plus récentes :
venv/bin/python -m transcria.maintenance.cli backup --dest ./backups --keep 7

# Sans les audios originaux (archives plus légères) :
venv/bin/python -m transcria.maintenance.cli backup --exclude-audio

# Base SEULE (dump pg_dump -Fc / copie SQLite à chaud) — quelques secondes,
# idéal en quotidien ; l'archive porte le scope dans son nom (…-db-…) :
venv/bin/python -m transcria.maintenance.cli backup --db-only --keep 30

# Fichiers seuls (jobs/voix/prompts/config), le complément pour une stratégie
# à deux fréquences (base : quotidien ; fichiers : hebdomadaire) :
venv/bin/python -m transcria.maintenance.cli backup --files-only --keep 8
```

La **restauration est pilotée par le manifeste** : restaurer une archive `--db-only`
ne touche que la base (les fichiers en place sont conservés), et inversement. La
rotation `--keep` est comptée **par scope** : une rafale d'archives base-seule ne
peut pas expulser une sauvegarde complète. Attention en backend `pg` avec
`job_files` en base : `--db-only` embarque alors AUSSI les artefacts des jobs (ils
vivent dans la base) — une seule archive, mais un dump plus lourd.

**Toujours vérifier une sauvegarde** (une sauvegarde non testée n'existe pas) :

```bash
venv/bin/python -m transcria.maintenance.cli backup-verify ./backups/transcria-backup-AAAAMMJJ-HHMMSS.tar.gz
```

### Automatiser (timer systemd)

La commande `schedule` **génère et installe** le couple d'unités
`transcria-backup.{service,timer}` à partir de la config (`maintenance.schedule`), recharge
systemd et arme le timer — plus besoin de rédiger les unités à la main :

```bash
# Cadence / rotation dans config.yaml (section maintenance) :
#   maintenance:
#     backup_dir: /var/backups/transcria
#     schedule: { enabled: true, on_calendar: "*-*-* 02:00:00", keep: 14, exclude_audio: false }

# Installer + activer (à lancer en root — écrit dans /etc/systemd/system) :
sudo HOME=/root venv/bin/python -m transcria.maintenance.cli schedule --enable

# Vérifier / désactiver :
venv/bin/python -m transcria.maintenance.cli schedule           # statut
sudo venv/bin/python -m transcria.maintenance.cli schedule --disable
```

Le service oneshot appelle la CLI `backup` (rotation `--keep`, `--exclude-audio` selon config) ;
le timer utilise `Persistent=true` (une exécution manquée pendant une coupure est rattrapée).
Pilotable aussi depuis **Administration → Maintenance** (carte « Sauvegarde planifiée »).

### Mot de passe admin perdu

`maintenance reset-admin-password <utilisateur>` (exécution **locale** : l'accès
shell fait autorité) génère un mot de passe temporaire fort, affiché **une seule
fois**, et journalise l'action dans l'audit. Le changer immédiatement après
connexion — il n'y a pas de changement forcé au premier login (aucune migration
de schéma).

```bash
venv/bin/python -m transcria.maintenance.cli reset-admin-password admin
```

La **purge de rétention** se planifie de la même façon avec `--purge` (unités
`transcria-purge.{service,timer}`, cadence `maintenance.schedule.purge_on_calendar`,
défaut 03:30 — après la sauvegarde, pour n'effacer qu'une fois l'archive du jour
produite). Sans ce timer, la purge ne tourne qu'au chargement de la page d'accueil
ou à la main :

```bash
sudo HOME=/root venv/bin/python -m transcria.maintenance.cli schedule --enable --purge
venv/bin/python -m transcria.maintenance.cli schedule            # statut des DEUX timers
sudo venv/bin/python -m transcria.maintenance.cli schedule --disable --purge
```

Les **fiches de réunion** (table `job_cards`, donnée dérivée des fichiers de contexte) se
rattrapent seules au démarrage du service. Pour les reconstruire à la main — après une
restauration de fichiers sans la base, par exemple — la commande est idempotente et n'affiche
que des compteurs. À lancer **sous le compte du service** (en stockage partagé `pg`, elle
matérialise `context/` dans le dossier des jobs) :

```bash
sudo HOME=/root venv/bin/python -m transcria.maintenance.cli rebuild-job-cards
```

## Restaurer

La restauration est **irréversible** : commencez toujours par une simulation.

> 🖱️ **Depuis l'interface** (Administration → Maintenance) : chaque archive a un bouton
> « Restaurer… » qui affiche un aperçu (version/base/contenu) et exige une **confirmation forte**
> (ressaisie du nom exact + case à cocher). Comme l'UI tourne dans une instance vivante, elle ne
> restaure pas directement : elle déclenche l'unité oneshot privilégiée `transcria-restore.service`
> (`User=root`) qui **arrête le service → restaure (`--force`) → rechown → redémarre**. Requiert
> donc un service dont le worker peut lancer `systemctl start` (déploiement root, ou règle sudoers
> dédiée). En CLI, le déroulé manuel reste ci-dessous.

> ⚠️ **Arrêtez le service avant de restaurer** (`sudo systemctl stop transcria`) :
> écraser une base vivante risque la corruption. La commande **refuse** d'ailleurs de
> s'exécuter si le service répond encore à `/ready` (contournable par `--force` en
> connaissance de cause). Le `config.yaml` de l'archive n'écrase JAMAIS le vôtre : il
> est déposé en `config.restored.yaml` à côté, à réconcilier à la main. La restauration
> vers une cible non vide FUSIONNE les fichiers (les homonymes sont remplacés, le reste
> demeure) — pour une reprise à l'identique, restaurez vers une cible vierge.

```bash
# 1. Voir ce que contient l'archive, sans rien écrire :
venv/bin/python -m transcria.maintenance.cli restore ./backups/transcria-backup-….tar.gz --dry-run

# 2. Restaurer vers une instance VIERGE (base cible vide) :
venv/bin/python -m transcria.maintenance.cli restore ./backups/transcria-backup-….tar.gz

# 3. …ou écraser une instance existante (DANGER : perte des données actuelles) :
venv/bin/python -m transcria.maintenance.cli restore ./backups/transcria-backup-….tar.gz --force
```

Garde-fous : refus si la base cible n'est pas vide (sauf `--force`), vérification
d'intégrité de l'archive avant d'écrire, restauration vers le **même type de base**
que la sauvegarde. Après restauration, vérifiez l'alignement du schéma :

```bash
venv/bin/python scripts/doctor.py
```

## Mettre à niveau

La commande `upgrade` enchaîne, dans l'ordre sûr : **sauvegarde de sécurité →
bascule du code → migration Alembic → redémarrage des services → contrôle de santé**.
Le rollback en cas de pépin, c'est la restauration de la sauvegarde créée à l'étape 1.

```bash
# Prévisualiser les étapes (rien n'est exécuté) :
venv/bin/python -m transcria.maintenance.cli upgrade --check

# Passer au dernier tag publié (ex. v0.3.0) :
venv/bin/python -m transcria.maintenance.cli upgrade --ref v0.3.0 \
    --units transcria.service --ready-url http://127.0.0.1:7870/ready

# …ou simplement récupérer la branche courante :
venv/bin/python -m transcria.maintenance.cli upgrade
```

Si une étape échoue, la mise à niveau **s'arrête** et affiche les étapes déjà faites ;
restaurez la sauvegarde initiale pour revenir en arrière.

### Depuis l'interface (page Maintenance)

La page *Administration → Maintenance* porte une carte **Version** : comparaison avec la
dernière publication GitHub (bouton « Vérifier maintenant » — aucun appel réseau sans votre
action ; `maintenance.update_check.enabled` ajoute une vérification automatique quotidienne)
et, sur une installation **systemd** (install.sh), un bouton de mise à niveau qui déroule
exactement le plan ci-dessus.

Mécanique : le worker web ne se met pas à niveau lui-même (le restart le tuerait en plein
vol) — l'UI dépose une demande et déclenche l'unité one-shot privilégiée
`transcria-upgrade.service` (même patron que la restauration), qui exécute
`maintenance.cli upgrade-apply` et journalise sa progression dans un fichier d'état sondé
par la page. Pendant le redémarrage, la page affiche « reconnexion… » puis se recharge sur
la nouvelle version. Seul le **tag vérifié** peut être déployé (jamais une ref arbitraire).

En **conteneur**, la carte affiche à la place la marche à suivre (`docker compose pull`,
cf. `docs/DOCKER.md`) : l'image est immuable, le portail ne se réécrit pas lui-même.

### Notes spécifiques 0.4.7 → 0.4.8

Une migration de base légère (voir ci-dessous, appliquée au démarrage). Choses à savoir :

- **Étape Résumé plus lente, mais juste.** La diarisation passe désormais AVANT la
  transcription rapide (`workflow.summary_by_turns`, activé par défaut) : les descriptions des
  « Participants probables » tombent sur la bonne voix (mesure : 18/19 contre 11/19 sur trois
  réunions réelles), pour **+15 à +25 % sur la durée de cette seule étape**. Pour retrouver
  l'ordre historique : `workflow: { summary_by_turns: false }` dans `config.yaml`.
- **LLM d'arbitrage cloud (opt-in, rien ne change si vous ne l'activez pas).** La migration
  `a7c3e9f1b2d4` (table `llm_cloud_acknowledgements` + colonne `groups.llm_cloud_forbidden`)
  est appliquée automatiquement au démarrage. **Basculer local ↔ cloud
  (`services.backend`) exige un redémarrage du service** (et de l'ordonnanceur en split) ; les
  jobs en file sont traités par le nouveau backend. La clé du fournisseur se met dans `.env`,
  jamais dans `config.yaml`. Sur une installation existante, `share: disabled` (aucune session
  d'agent envoyée au service en ligne d'opencode) n'apparaît dans `opencode.json` qu'après
  `venv/bin/python scripts/setup_opencode.py`. Détail : `docs/INSTALL.md` § « LLM d'arbitrage
  chez un fournisseur cloud ».
- **Portugais (variante brésilienne)**, contribution native : interface, prompts et livrables.
  Proposé d'office aux configurations neuves ; sur une installation existante, ajouter `"pt"`
  à `i18n.available_locales` puis recompiler les catalogues
  (`venv/bin/python -m transcria.installer.cli i18n-compile`, fait par `install.sh`).
- **Planchers de dépendances relevés pour des correctifs de sécurité** (`requirements.txt` :
  pypdf 6, authlib 1.9.1, urllib3 2.8, certifi, aiohttp, pillow, pytorch-lightning 2.6.6 ;
  `requirements-connectors.txt` : cryptography 50, PyJWT 2.15, msgpack 1.2.3). Le
  `pip install -r requirements.txt` de la procédure ci-dessus les applique : pip remplace tout
  paquet installé qui ne satisfait plus le plancher. **Ce qu'il ne fait pas** : remonter les
  autres paquets transitifs d'une installation ancienne (il n'installe que ce qui manque). Pour
  les connaître : `venv/bin/pip install pip-audit && venv/bin/pip-audit`. Ne lancez PAS
  `pip install --upgrade -r requirements.txt` : il réinstallerait `torch` depuis PyPI sans la
  variante CUDA choisie à l'installation.
- **Lexique de session, plus lisible** : la « forme à écrire » (orthographe finale quand elle
  diffère de la forme reconnue) est désormais un champ visible ; les priorités saisies sous une
  autre forme (« normal », « important », « critical ») sont reconnues au lieu d'être rabattues
  en silence ; une forme validée écrite « A / B » est signalée comme ambiguë (elle n'est jamais
  remplacée, seulement signalée) ; le rapport qualité liste les formes attendues absentes du
  SRT corrigé quand une variante avait été vue — c'est le signal « lexique pas appliqué ».
- **Transcription par défaut des installations neuves : `cohere2`** (Cohere Transcribe 2.0 servi
  par audio.cpp, GPU ≥ 12 Go). Votre installation garde son moteur. Pour l'adopter :
  `venv/bin/python -m transcria.installer.cli audiocpp --force` (runtime v0.9.8, les poids sont
  conservés) puis `venv/bin/python -m transcria.installer.cli default-stt --config config.yaml`
  (poids, vérification du démarrage, bascule ; votre moteur actuel devient le repli), et
  redémarrez le service.
- **Moteurs amont remontés** (état final de la 0.4.8 : audio.cpp **v0.9.8**, llama.cpp **v1.1.1**,
  opencode **v2 2.2.6** pour la copie privée ; les étapes intermédiaires sont décrites ci-dessous) :
  audio.cpp v0.9.3 puis v0.9.8 (précompilé CPU et build CUDA ; trois
  changements marqués cassants chez l'amont sur la normalisation des options et le routage des
  requêtes serveur, re-fumés sur nos deux usages : diarisation Nemotron 3 et STT servi
  `qwen3asr`), parakeet.cpp du 2026-10-30 (checkpoint Nemotron unifié hors ligne et en streaming
  tamponné), llama.cpp v0.8.0 dans les images et le précompilé d'`install.sh` (le port par
  défaut de `llama-server` passe à 9931 chez l'amont : nos profils passent `--port 8080`
  explicitement, rien ne change pour vous ; vérifiez vos scripts maison), opencode v1 1.19.5
  pour la copie privée (Bun 1.4.4 avec correctifs de sécurité). Rejouer `./install.sh` (ou les
  phases `audiocpp`, `parakeetcpp`, `nemotron-diar` de `transcria.installer.cli` avec `--force`)
  pose les nouveaux binaires ; un opencode déjà présent n'est jamais remplacé.

### Notes spécifiques 0.4.6 → 0.4.7

Aucune migration de base. **Rien ne change tout seul** dans une installation existante :
votre `config.yaml` porte `diarization_backend: "pyannote"` (ou `sortformer`) en clair, et
cette valeur est respectée. Ce qui change, c'est ce qu'on vous **propose** :

- **Diarisation « auto »** (défaut des configurations neuves) : Nemotron 3 de 1 à 8 voix
  (non gated, quelques secondes, **sur CPU dès l'upload** — plus d'attente de carte graphique ni
  d'interruption de la LLM pour la détection des locuteurs), pyannote conservé au-delà de 8 voix
  ou pour un comptage exact saisi. Pour l'adopter : *Administration → Modèles* → télécharger les
  deux lignes « recommandé » (runtime audio.cpp précompilé 55 Mo + poids 199 Mo) → **« Activer la
  diarisation auto »**, sans redémarrage. En ligne de commande :
  `venv/bin/python -m transcria.installer.cli nemotron-diar` puis
  `models.diarization_backend: auto`. Un `./install.sh` rejoué le pose aussi (`--no-nemotron-diar`
  pour s'en passer). Le bilan d'accueil et `scripts/doctor.py` vous le rappellent jusqu'à ce que
  vous activiez « auto » ou cliquiez « Garder mon réglage actuel »
  (`models.diarization_suggest_auto: false`).
- **Docker** : l'image GPU slim télécharge le GGUF Nemotron 3 au premier démarrage (le binaire est
  dans l'image) ; la bundled l'embarque. Le quickstart ne bascule plus la diarisation sur Sortformer
  sans token : « auto » n'en a jamais besoin.
- Un build CUDA d'audio.cpp existant (`runtimes/audiocpp/bin`) est préféré au précompilé ; rien à
  reconstruire. S'il ne se charge plus (bibliothèque CUDA de l'hôte changée), le diariseur bascule
  de lui-même sur le précompilé et le doctor le signale.
- **PyAV épinglé `< 19`** dans `requirements.txt` : PyAV 19 casse faster-whisper 1.2.1
  (`TypeError … metadata_errors`). Un venv existant garde son PyAV 17/18 et n'est pas concerné ;
  si vous aviez mis PyAV à jour à la main, `venv/bin/pip install 'av<19'`.

### Notes spécifiques 0.4.5 → 0.4.6

Aucune migration de base. Quatre moteurs externes montent de version ; rien ne casse
une installation existante, mais trois choses sont à savoir :

- **Palier 32 Go : nouveau modèle recommandé (Qwen3.8-27B)**. Votre Qwen3.6-27B reste
  servi tel quel — son profil est conservé et le script généré le lance toujours. La page
  « Modèles » affiche le 3.8 comme **recommandé** (pas « absent ») : téléchargez-le puis
  « Activer (servir) » quand vous voulez basculer. Les autres paliers ne changent pas.
- **llama.cpp v0.5.0** : l'amont a retiré l'option `--no-mmap`. Les profils livrés ne la
  passent plus (chargement par défaut, +1,5 s mesuré). **Si vous avez copié un profil ou écrit
  votre propre script de lancement**, retirez-y `--no-mmap` avant de mettre `llama-server`
  à jour, sinon il ne démarre plus (« invalid argument »). Le binaire précompilé proposé par
  `install.sh` est désormais la release `v0.5.0` (l'amont numérote en semver).
- **Runtimes STT servis** (audio.cpp v0.9.0, parakeet.cpp) : les épinglages changent — les
  reconstruire (`python -m transcria.installer.cli audiocpp --force`, idem `parakeetcpp`) ;
  audio.cpp livre maintenant aussi `audiocpp_cli`, requis par la nouvelle diarisation
  `nemotron_diar` (8 locuteurs, non gated, opt-in via `models.diarization_backend`).
- **opencode** : si vous utilisez la v2 (`@opencode/cli`), elle est désormais reconnue et
  appelée correctement (`--standalone`) ; rien à faire. Sans opencode, `install.sh` en pose
  une copie privée épinglée sous `~/.transcria/opencode/` au lieu de `~/.opencode`.

### Notes spécifiques 0.4.3 → 0.4.4

Aucune migration de base. Pour une installation **existante** (des comptes en base),
rien ne change : la nouvelle page de création du premier compte (`/setup`) ne concerne
que les bases vierges, et vos identifiants restent les vôtres. Deux points d'attention :

- **Images Docker GPU (CASSANT)** : les images 0.4.4 passent en torch **cu130**
  (CUDA 13, support natif RTX 50xx) et exigent un **driver NVIDIA ≥ 580**. Driver plus
  ancien : rester sur les images taguées 0.4.3 le temps de mettre à jour le driver.
- **Backend fédéré (SSO) + base vierge** : plus aucun compte local n'est créé
  automatiquement — configurer `auth.first_admin_password` pour l'admin de secours
  (cf. docs/GESTION_IDENTITE.md §3.9).

### Notes spécifiques 0.4.2 → 0.4.3

Aucune migration de base, aucune action requise. Un point d'attention :

- **Nouvelles langues bêta (de/es/it)** : le **défaut** de `i18n.available_locales`
  les inclut désormais, mais un `config.yaml` existant qui épingle cette liste la
  garde telle quelle — pour proposer les nouvelles langues, ajoutez `"de"`, `"es"`,
  `"it"` à `i18n.available_locales` (elles apparaissent badgées « bêta » dans le
  sélecteur). Ne rien faire est aussi un choix valide : l'instance reste FR/EN.

### Notes spécifiques 0.4.1 → 0.4.2

Aucune migration de base, aucune action requise. Trois changements de comportement à
connaître :

1. **Le résumé démarre à l'upload par défaut.** Si votre `config.yaml` ne porte pas la
   clé `workflow.summary_autostart.enabled`, le résumé (et la transcription qui le
   nourrit) démarre désormais dès l'audio déposé, sans attendre la fin de l'assistant —
   le compte-rendu est souvent prêt avant la relecture. Une clé déjà présente (quelle
   que soit sa valeur) est respectée ; pour revenir à l'ancien comportement :
   `workflow.summary_autostart.enabled: false`.
2. **`install.sh` passe en mode express par défaut** : détections automatiques, un
   récapitulatif, une confirmation. Le pas-à-pas historique reste disponible via
   `./install.sh --expert`. Sans effet sur une installation existante tant que vous ne
   relancez pas l'installateur.
3. **Conteneurs : palier LLM automatique sous 12 Go.** Sans `TRANSCRIA_LLM_TIER`
   explicite, une carte < 12 Go reçoit désormais le palier 8 (Qwen3.5-4B) au lieu
   d'échouer à charger le 9B. Un palier explicite est toujours respecté ; au-delà de
   12 Go, rien ne change (jamais de montée automatique).

### Notes spécifiques 0.4.0 → 0.4.1

Aucune migration de base, aucune action requise. Deux changements de comportement à
connaître :

1. **Suppression des hallucinations STT confirmées, active par défaut.** Un segment n'est
   supprimé que si une signature du catalogue par moteur correspond **et** que
   l'acoustique corrobore (probabilité de non-parole élevée, ou zone silence/musique) ;
   chaque suppression est tracée dans `metadata/removed_hallucinations.json` et listée au
   rapport qualité — le texte reste récupérable via l'éditeur SRT. Pour revenir au
   comportement 0.4.0 (signaler sans supprimer) :
   `workflow.segment_reliability.delete_confirmed_hallucinations: false`.
2. **Un audio sans parole détectable échoue tôt et clairement** (« Aucune parole
   détectée ») au lieu de produire des livrables vides après un long passage LLM. Un job
   qui « réussissait » hier sur un fichier muet échouera désormais — c'est voulu.

Trois clés de configuration **sans effet** ont par ailleurs été retirées du schéma —
`voice_enrollment.audit.log_match_suggestions`, `voice_enrollment.audit.log_match_scores`
et `workflow.scheduling.poll_interval_s` : elles étaient validées mais consommées nulle
part par le code (le poll de la file est `queue.poll_interval_s`). Si votre `config.yaml`
les porte encore, elles sont **ignorées avec un avertissement** au démarrage — retirez-les
à l'occasion.

### Notes spécifiques 0.3.9.x → 0.4.0

Aucune migration de base. **Un changement cassant, et il ne concerne pas tout le monde.**

1. ⚠️ **Le service d'inférence refuse désormais de démarrer sans posture d'authentification
   explicite.** Il échouait auparavant *ouvert* : sans clé configurée, la garde était un
   no-op — et comme la clé se lit d'abord dans une variable d'environnement, une variable
   disparue au déploiement transformait en silence un service authentifié en service ouvert,
   sur un port qui écoute en `0.0.0.0:8002`.

   **Vous n'êtes concerné que si vous faites tourner `transcria-inference`** (topologies
   « frontale + nœud GPU » ou nœud de ressources). Le portail tout-en-un ne l'est pas.

   Avant de redémarrer, vérifiez l'un des deux :

   ```bash
   # soit la clé existe réellement dans l'environnement du service
   systemctl show transcria-inference -p Environment | grep TRANSCRIA_INFERENCE_API_KEY
   # soit vous assumez le mode ouvert (développement, écoute en loopback UNIQUEMENT)
   #   config.yaml → inference.auth.allow_unauthenticated: true
   ```

   Note : `inference.auth.api_key_env` **vide** est désormais le défaut. La déclarer est un
   acte volontaire — et si elle est déclarée sans que la variable existe, le service refuse,
   y compris avec le mode ouvert. C'est délibéré : la configuration se contredirait.

2. **`file_ref` est borné.** Le transport de fichiers du service d'inférence n'accepte plus
   n'importe quel chemin : sans `inference.allowed_audio_roots` explicite, la borne est
   déduite de `storage.jobs_dir`. Si vous rangez l'audio ailleurs, déclarez la racine.

3. **Scripts exécutés depuis la configuration.** `services.arbitrage_script`,
   `services.stop_script` et `resource_node.engines[].script` ne peuvent plus désigner
   n'importe quel fichier : ils doivent vivre sous `<dépôt>/scripts` ou sous une racine
   déclarée dans la variable d'environnement **`TRANSCRIA_SCRIPT_ROOTS`** du service (jamais
   dans `config.yaml` — ce serait laisser l'administrateur applicatif fixer ses propres
   limites). Si vos lanceurs sont ailleurs, ajoutez la ligne à l'unité systemd.

4. **Connecteurs de réunion** — tout est opt-in, rien ne change sans action de votre part.
   `connectors.meetings.enabled: true` ouvre l'API et la carte « Réunion » ; les identités de
   plateforme se saisissent depuis `/admin/connecteurs`. Si vous activez **Zoom RTMS** ou
   **Teams**, le diagnostic **échoue** tant que le transport n'est pas sécurisé : ce sont les
   deux seuls connecteurs qui exigent un point d'entrée HTTPS public, et un webhook en clair
   transporte des jetons de plateforme.

### Notes spécifiques 0.3.7 → 0.3.8

Aucune migration de base. Tout est opt-in, trois points d'attention :

1. **Site MOSS** : le défaut `moss.moss_site` devient `./runtimes/moss_site`
   (persistant). Si votre config pointait `/tmp/transcria_moss_site` (ancien
   défaut), déplacez le site puis mettez la clé à jour — sinon il disparaîtra au
   prochain reboot (la validation de config vous en avertit désormais).
   Regénération au besoin :
   `venv/bin/python -m transcria.installer.cli moss-site --dir ./runtimes/moss_site`.
2. **Watchdog opencode** : le défaut `opencode_first_contact_grace_s` passe de
   45 à 120 s (kills en boucle mesurés sur machines lentes). Si vous aviez posé
   une valeur explicite, elle est respectée.
3. **Nouveautés à activer si souhaitées** : `workflow.summary_autostart.enabled`
   (résumé dès l'upload), `moss.enabled` (profil `srt_moss`),
   `inference.stt.backends.<nom>.extra_urls` + page **/admin/hardware** pour le
   multi-instance STT (préconisation et application en un clic),
   `workflow.transcription_cleanup.non_latin_short_max_s: 2.0` recommandé avec
   un backend servi qwen3asr.

### Durcissement de sécurité (0.3.9.1)

Rien à faire : **aucune migration de base, aucun changement de comportement par
défaut**. Cette version ajoute des durcissements **opt-in** (section
« Durcissement HTTP(S) » de Administration → Configuration, ou clés `security.*`) :
proxy TLS (`behind_tls_proxy`) + cookie `Secure` + HSTS ; protections CSRF
(`csrf_origin_check`, `csrf_tokens`) ; Content-Security-Policy (`csp: off |
report-only | enforce`). Détail et ordre de déploiement recommandé (report-only →
enforce) : `docs/SECURITY_MODEL.md` §§ 2-3 et 7. Corrige aussi une course de
premier démarrage concurrent (création de l'admin) rendue idempotente.

### Identité d'entreprise (0.3.9)

Rien à faire pour une installation existante au-delà du redémarrage :
`auth.backend: local` reste le défaut et aucun comportement ne change. Pour
activer l'OIDC, un proxy d'authentification (Authelia, oauth2-proxy —
`auth.backend: proxy`) ou un annuaire LDAP / Active Directory en direct
(`auth.backend: ldap`), voir `docs/INSTALL.md` § « Identité d'entreprise » et
`docs/GESTION_IDENTITE.md` ; tout est aussi configurable depuis Administration →
Configuration.

**Migration de base (additive).** Cette version ajoute les colonnes d'identité
sur `users` (`identity_source`, `external_subject`, `last_identity_sync`) et la
table `api_tokens` (jetons d'API personnels, page « Mon compte »). Elles
s'appliquent **automatiquement** au redémarrage du service (ou via le service
one-shot `migrate` en Docker). Pour les appliquer manuellement :

```bash
venv/bin/alembic upgrade head
```

**Nouvelles dépendances runtime** : `authlib` (client OIDC, BSD) et `ldap3`
(connecteur LDAP, LGPL-3.0 — optionnelle, chargée seulement en `auth.backend:
ldap`). Installées par `pip install -r requirements.txt` (déjà fait par
l'installeur et les images Docker).

## Mettre à jour opencode

opencode s'installe de plusieurs façons (installateur officiel dans `~/.opencode/bin`, `npm i -g
opencode-ai`, `brew`). La commande `opencode-upgrade` **détecte** la méthode utilisée par le
binaire réellement résolu et lance le bon updater — utile notamment quand le service (root)
tourne un opencode npm périmé alors que votre compte a une install officielle plus récente.

```bash
# Prévisualiser (détecte le type d'install et affiche la commande, sans l'exécuter) :
venv/bin/python -m transcria.maintenance.cli opencode-upgrade --check

# Appliquer (à lancer avec le HOME du service pour cibler SON install — cf. piège root/user) :
sudo HOME=/root venv/bin/python -m transcria.maintenance.cli opencode-upgrade
```

- **npm** (symlink → `node_modules/opencode-ai`) → `npm install -g opencode-ai@latest`
- **officiel** (`~/.opencode/bin/opencode`) → `opencode upgrade` (self-update, `HOME` ciblé)
- **brew** → `brew upgrade opencode`

### Notes de migration par version

- **0.3.9 → 0.3.9.1** : durcissement de sécurité **opt-in** (proxy TLS + cookie Secure + HSTS,
  protections CSRF `csrf_origin_check`/`csrf_tokens`, Content-Security-Policy `csp`) et fix
  d'une course de premier démarrage (`ensure_admin` idempotent). **Aucune migration Alembic,
  aucune nouvelle dépendance, défaut inchangé.** Détail : § « Durcissement de sécurité (0.3.9.1) ».
- **0.3.8.1 → 0.3.9** : identité d'entreprise (SSO OIDC, proxy de confiance, LDAP/AD direct,
  jetons d'API). **Migration Alembic additive** (colonnes d'identité sur `users` + table
  `api_tokens`) appliquée au redémarrage, ou `venv/bin/alembic upgrade head`. Nouvelles
  dépendances `authlib` (BSD) et `ldap3` (LGPL-3.0, optionnelle). Opt-in : `auth.backend:
  local` par défaut, aucun changement de comportement. Détail : § « Identité d'entreprise
  (0.3.9) » ci-dessus.
- **0.3.5 → 0.3.6** : runtimes STT servis (audio.cpp `qwen3asr`, parakeet.cpp `nemotron`)
  gérés par le produit — démarrage à la demande, santé, admission VRAM, repli natif.
  **Aucune migration Alembic, aucune nouvelle dépendance Python.** Tout est opt-in :
  `venv/bin/python -m transcria.installer.cli audiocpp --with-model` et/ou `parakeetcpp`,
  puis les blocs de config commentés de `config.example.yaml` (backends + manifeste
  `resource_node.engines`). Les images Docker GPU embarquent les binaires épinglés
  (`/opt/runtimes`, `TRANSCRIA_RUNTIMES_DIR`) — modèles par volume. Un `config.yaml`
  existant reste valide (nouveaux champs facultatifs `health_path`/`health_mode`/
  `fallback_backend`). Cf. `docs/EXTERNAL_STT_RUNTIMES.md`.
- **0.3.4 → 0.3.5** : deux nouveaux backends STT (`kroko` — CPU pur, sans GPU ; `moss` —
  transcription + locuteurs + timestamps en une passe) et l'éditeur SRT qui propose la
  **resynchronisation de la synthèse** après corrections (passe LLM au choix, jamais
  automatique, versionnée). **Aucune migration Alembic**, aucun changement de schéma. Une
  nouvelle dépendance Python (`sherpa-onnx`, wheel autonome ~20 Mo) : relancer
  `venv/bin/pip install -r requirements.txt` (fait automatiquement par `install.sh` et les
  images Docker). Les modèles restent opt-in : Kroko via la page « Modèles » (~3,2 Go les
  10 langues) ; MOSS via la page « Modèles » (~3,7 Go) **plus** son site Transformers 5
  isolé — `venv/bin/python -m transcria.installer.cli moss-site --dir ./runtimes/moss_site`
  (l'image `:bundled` bake les deux). Un `config.yaml` existant reste valide (nouvelles
  sections avec défauts sûrs).
- **0.3.3 → 0.3.4** : moteurs STT & benchmarks (backend Voxtral, multi-STT ciblé expérimental,
  benchmark publié). **Aucune migration Alembic**, aucun changement de schéma. Une nouvelle
  dépendance Python (`mistral-common[audio]`) est requise : relancer
  `venv/bin/pip install -r requirements.txt` (fait automatiquement par `install.sh` et les
  images Docker). Le modèle Voxtral (~9,3 Go) n'est téléchargé que si vous activez le backend
  (page « Modèles » ou `hf download mistralai/Voxtral-Mini-3B-2507`).
- **0.3.2 → 0.3.3** : finitions bilingues (dernières surfaces d'interface localisées, langue des
  livrables alignée sur le choix d'interface) + durcissement CI. **Aucune migration Alembic**,
  aucun changement de schéma ni de config : une mise à niveau se limite à récupérer le nouveau
  code (et recompiler les `.mo`, fait automatiquement par le job `migrate`/l'entrypoint/`install.sh`).
- **0.3.1 → 0.3.2** : interface, livrables, installateur, `doctor` et PDF de consentement
  deviennent **bilingues FR/EN** (défaut `fr` inchangé). **Migration Alembic requise** :
  colonne `users.locale` (nullable, additive, sans perte) — appliquée automatiquement par le job
  `migrate` (Docker) ou `install.sh --postgres` ; en mise à niveau manuelle, lancer
  `alembic upgrade head`. Deux clés de config facultatives (`i18n.default_locale` /
  `i18n.available_locales`) avec défauts sûrs — un `config.yaml` existant reste valide.
- **0.2.0 → 0.3.0** : nouvelles dépendances Python (`pypdf`, `python-pptx`, pur-Python,
  sans paquet système) — l'upgrade les installe via `requirements.txt` (`pip install -r
  requirements.txt` si mise à niveau manuelle). **Aucune migration Alembic** : la feature
  « documents présentés » stocke tout dans `extra_data` (JSON). Trois clés de config
  facultatives sont ajoutées avec des valeurs par défaut sûres (`security.
  allowed_document_extensions` / `max_document_size_mb` / `max_document_chars`) — un
  fichier de config existant reste valide sans modification.
- **beta.7+ → 0.2.0** : les clés de configuration obsolètes sont ignorées avec un
  avertissement (le lien vers le fork externe « SRT Editor EASY » —
  `services.srt_editor_easy_url`, `workflow.enable_external_srt_editor_link`). Retrait
  définitif du warning ensuite. Aucune migration de données destructive.
- Les migrations Alembic sont **additives** entre versions mineures. Toute exception
  est signalée ici en gras.
