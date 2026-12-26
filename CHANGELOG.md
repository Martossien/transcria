# Changelog

Toutes les évolutions notables de ce dépôt doivent être documentées ici.

Le format suit une logique proche de Keep a Changelog. Les versions suivent le SemVer ;
la série `0.x` est une phase de **stabilisation** (l'API, le schéma de configuration et le
modèle de données peuvent évoluer sans garantie de rétrocompatibilité jusqu'à `1.0.0`).

## Prochaine version (0.4.9, non publiée — à renommer en `## [0.4.9] — date` avec la montée de `__version__`)

### Ajouté

- **Mots horodatés avec `cohere2`** : le moteur servi Cohere Transcribe 2.0 rend désormais
  l'horodatage de chaque mot (résolution 10 ms). Le lanceur active l'option du modèle dans la
  config du serveur (`STT_WORD_TIMESTAMPS=0` pour s'en passer) et TranscrIA appelle la route
  enrichie d'audio.cpp (`/v1/audio/transcriptions/details`). Effet : le réalignement
  locuteur/ponctuation au niveau du mot, jusqu'ici sans effet avec ce moteur, s'applique — un
  segment à cheval sur deux tours de parole est scindé au bon mot. Cohere 2 ne donne **pas** de
  score de confiance par mot : le contrôle qualité « mots de faible confiance » reste sans objet
  avec lui. Réglage : `inference.stt.backends.cohere2.word_timestamps: false` pour revenir au
  texte seul ; un serveur qui ne connaît pas la route est servi par la route standard (signalé
  une fois dans le journal).

### Modifié

- **audio.cpp v0.9.9** (précompilé CPU et build CUDA, trois Dockerfiles) : pour `cohere2`,
  horodatage moins coûteux et VRAM réduite ; diarisation Nemotron 3 à mémoire bornée. Mise à
  jour d'une installation existante : `venv/bin/python -m transcria.installer.cli audiocpp --force`
  (les poids sont conservés).

### Corrigé — diarisation

- **Le nombre de locuteurs saisi ne dégrade plus la diarisation pyannote.** Quand la fourchette
  (ou le nombre exact) saisie à l'étape Résumé ne correspondait pas au nombre de voix trouvé,
  pyannote rebasculait sur un regroupement de secours qui découpait les voix déjà trouvées.
  Mesuré sur 21 enregistrements : jusqu'à 35 points de temps de parole mal attribué en plus,
  même avec le nombre exact. L'indication n'est plus imposée à pyannote ; elle sert toujours
  à choisir le moteur (Nemotron 3 jusqu'à 8 voix, pyannote au-delà). Les diarisations déjà
  faites ne sont pas recalculées. Étude complète : `docs/DIARISATION_ETUDE_2026_12.md`.

### Sécurité

- **XSS stocké dans les types de réunion personnalisés** (signalé par Ugur Celik, uc.surf — merci).
  Le libellé d'un champ d'un type personnalisé était inséré sans échappement à l'étape Contexte du
  wizard : un utilisateur connecté pouvait faire exécuter du script dans le navigateur de quiconque
  ouvrait son job (membre de son groupe, administrateur). Corrigé (`wizard.js`), avec un test qui
  exécute le fichier. **Mise à jour recommandée à toute instance multi-utilisateurs.**
- Audit de la même classe sur tout le front, dans la foulée : le titre d'un job (qui peut venir du
  nom du fichier déposé) entrait brut dans le HTML des e-mails, dont l'alerte « attente de VRAM »
  adressée aux administrateurs — échappé, et le nom de fichier est désormais nettoyé comme un titre
  saisi ; messages d'erreur du serveur échappés avant affichage dans le wizard ; valeurs du nœud de
  ressources échappées sur la page Système.

### Corrigé

- **Télémétrie de pyannote coupée.** La bibliothèque `pyannote.audio` transmettait à son éditeur,
  à chaque diarisation, la durée du fichier et le nombre de locuteurs demandé (ni audio ni texte) —
  activé par défaut, à l'insu de l'exploitant. TranscrIA pose désormais
  `PYANNOTE_METRICS_ENABLED=false` avant tout chargement ; la variable à `true` la réactive.
  Concerne toutes les versions antérieures utilisant pyannote : sans mise à jour, poser la
  variable dans `.env`.
- **Installation neuve : torch borné sous 2.16** (installateur, `requirements.txt`, Dockerfile de
  base). torch 2.16 retire `torch.jit.script`, que NeMo 2.7.3 appelle à l'import : les backends
  Sortformer et Parakeet ne se chargeaient plus sur une installation faite après sa sortie.
- **authlib borné sous 1.10** : le flux OIDC n'est plus prouvé au-delà (le fournisseur factice
  des tests casse sous 1.10).

## [0.4.8] — 2026-12-11

### Ajouté

#### Activation graphique de la LLM d'arbitrage (écran « LLM d'arbitrage »)

- **Panne opencode reconnue → remède automatique** (`llm_tools/opencode_remediation.py`) : la
  signature « v1 face au flux d'appels d'outil d'un modèle non natif chez un fournisseur cloud »
  (vécu : GLM servi par Mistral, `tool_calls` sans `id`) est classée (`sdk_tool_call_incompat`) ;
  si un opencode v2 **de confiance** existe sur la machine (propriétaire root, compte du service ou
  propriétaire de `config.yaml`, non modifiable par d'autres), le pipeline bascule dessus
  (config.yaml + mémoire, audité, **annulable** depuis l'écran) et rejoue le run une fois. Sans v2 :
  la cause est nommée dans le wizard et les journaux, plus de triple tentative inutile.
- **Écran « LLM d'arbitrage » — carte « Moteur opencode »** : binaire et ligne (v1/v2) affichés,
  avertissement v1 + fournisseur externe, boutons **Tester la LLM maintenant** (appel réel minuscule
  avec outil, même mesure que `doctor --llm-smoke`), **Utiliser l'opencode v2 trouvé**, **Installer
  opencode v2** (copie privée épinglée, sans redémarrage), **Annuler la bascule** ; au clic « Je
  valide », le test part aussitôt (case cochée par défaut) : la panne se voit là, pas sur le
  premier traitement. Doctor : avertissement « ligne v1 avec un fournisseur cloud ».
- **Installateur / Dockerfile épinglés sur opencode v2** (2.2.6, script officiel v2 —
  le script v1 refuse une release ≥ 2) ; un opencode déjà présent reste utilisé tel quel, une v1
  trouvée est avertie.
- **Modèles cloud proposés depuis le catalogue d'opencode** : la liste des modèles du fournisseur
  choisi se déroule sous le champ (identifiants, avec le nom affiché), et un identifiant inconnu du
  catalogue est refusé avant toute écriture, avec la bonne graphie proposée (« GLM-5.3 » saisi →
  « zai-glm-5-3 »). Route `GET /admin/llm-cloud/models/<fournisseur>`.

- **Trois modes déclarés** dans `/admin/llm-cloud` : *sur cette machine*, *serveur de mon
  organisation* (OpenAI-compatible sur le réseau de l'organisation, http ou https, clé
  facultative — une LLM **locale**, sans gouvernance cloud), *fournisseur externe* (avertissement
  sur le choix, validation administrateur ensuite). La nature de la LLM est **déclarée**, jamais
  déduite de l'adresse. Clé saisie dans le formulaire → `.env` 0600, jamais réaffichée ;
  `config.yaml` écrit par diff minimal avec schéma revérifié ; `opencode.json` réaligné ; retour
  en local par photographie `services.local_llm_snapshot`. Bouton « Redémarrer le service »
  (one-shot systemd privilégié) + bandeau « changement enregistré, pas encore appliqué ».
- **`workflow.arbitration_llm.api_key_env`** : le backend `http` accepte enfin une clé
  (`Authorization: Bearer` sur les sondes et l'appel direct, `apiKey: {env:VAR}` pour opencode)
  et le schéma https de `api_base`. Audit `config_llm_mode_change`, `maintenance_service_restart`.

#### Moteurs STT servis (audio.cpp / parakeet.cpp) : activation en un clic

- **Plus de YAML à recopier** : carte « Moteurs STT servis » sur la page Modèles (« Activer
  (transcription) » / « Résumé seul »), auto-configuration à l'enregistrement dans Réglages
  quand un moteur servi est choisi sans route, et déclaration par l'installateur en fin de
  phase (`--config`). Conventions en source unique (`stt/served_runtimes.py` : port 8021/8022/8024,
  modèle servi, lanceur, repli, admission VRAM) ; fragments posés sans écraser un réglage
  existant ; runtime absent = refus guidé avec la commande. Doctor : « Moteur STT servi choisi
  (route ↔ moteur) ».
- **Listes STT et diarisation lisibles** dans Réglages : chaque moteur dit sa nature (CPU seul,
  runtime servi auto-configuré, une passe, GPU/jeton) ; les runtimes servis sont proposés dans
  le backend principal.

#### LLM d'arbitrage « cloud » (fournisseur externe, opt-in)

- **`services.backend: cloud`** — résumé, correction, relecture finale et affinage confiés à un
  fournisseur d'inférence choisi par l'administrateur ; TranscrIA est un **passe-plat**
  (`docs/LLM_CLOUD.md`). Table de fournisseurs en données (`mistral`, `ollama-cloud`,
  `openrouter`, `opencode`) ; les deux `model_id` s'écrivent `<fournisseur>/<modèle>` ; clé
  d'API **uniquement** dans `.env` ; fournisseur hors table via `api_base` +
  `workflow.llm_cloud.api_key_env` ; `workflow.llm_cloud.extra_request_fields` pour les appels
  directs. Aucune VRAM, aucun lancement local, verrou LLM sans effet, chien de garde
  d'inactivité désactivé ; panne = une reprise puis échec explicite relançable. Redémarrage
  requis à la bascule.
- **Gouvernance** : écran *Administration → LLM cloud* (validation administrateur en base,
  **caduque** si le texte d'information change, case « réunions de connecteurs »), bandeau
  permanent, case « LLM cloud interdite » par groupe (refus à la soumission et au worker),
  provenance par job (`metadata/llm_provenance.json`, pied de page du DOCX, audit
  `job_external_llm`). Migration `a7c3e9f1b2d4`. `share: disabled` posé dans `opencode.json`.
- **Doctor** : check « LLM d'arbitrage cloud » (clé, `opencode.json`, catalogue, `GET /models`,
  validation non caduque) ; `--llm-smoke` annoncé comme appel payant. Le verdict sur la clé dit
  ce que la sonde prouve vraiment, **mesuré** à chaque passage (second appel sans clé) :
  « acceptée » seulement si la liste des modèles exige la clé (Mistral) ; « présente mais NON
  vérifiée » quand la liste est publique (Ollama cloud, OpenRouter) ; sans liste (opencode, 404),
  rien n'est vérifiable et le fournisseur reste disponible dès que son serveur répond.
  **Fournisseurs du catalogue models.dev d'opencode** (cache local, 192 résolvables : URL https
  littérale, une seule variable, SDK OpenAI) : résolus sans dérogation de config (URL + variable
  de clé dérivées, `api_key_env` refusé), affichés « non qualifié » dans l'écran d'administration
  et le doctor ; `install.sh --llm-cloud` les accepte sur demande explicite. **Appels directs** :
  un `message.content` en liste de parts (Mistral Large 4 : raisonnement puis texte) est lu
  correctement (texte des parts `text` seulement — il arrivait en chaîne brute au chat
  d'affinage, à la relecture multi-STT et à l'extraction des champs de type) ; une panne réseau
  devient une erreur lisible « fournisseur injoignable ». **Rapport Word** : les rôles et
  fonctions des participants sont harmonisés au rendu sur le lexique validé (variantes → forme
  de référence, mot entier) — le texte de la LLM de résumé, écrit sur la transcription rapide
  encore fautive, imprimait des graphies que l'utilisateur avait lui-même déclarées fautives
  (mesuré : 29 jobs réels sur 65) ; `participants.json` reste intact. **Lexique : formes
  « A / B » tranchées à l'entrée et mentions séparées des variantes** (mesure sur 65 jobs :
  497 termes douteux sur 1319 proposés avaient une forme « A / B » que la correction ne peut
  pas appliquer ; 789 variantes « non résolues » dans les rapports qualité, dont 84 % venaient
  de là ou de mentions légitimes comptées comme fautes). À l'arrivée des termes dans le job,
  `llm_parsing.normalize_suspect_terms` tranche « A / B » par la transcription rapide (la forme
  absente du brut est la bonne), scinde deux entités distinctes en deux entrées, et range dans
  une clé `mentions` les formes qui ne sont pas des graphies fautives (« semestre 2 » pour
  « S2 », « PEI 25 » pour « PEI ») : affichées à l'étape 6, comptées pour la présence, jamais
  remplacées ni comptées « non résolues ». Rejoué sur le corpus : 0 forme « A / B » restante,
  non résolues 789 → 262. Aucun prompt modifié. **Docker** : entrypoint
  sans GGUF en cloud, quickstart `--cpu` honorant `TRANSCRIA_LLM_BACKEND=cloud`. Durées des
  phases LLM cloud historisées à part dans le modèle de temps.
- **Palier zéro GPU** (LLM cloud + Kroko + Nemotron 3 CPU) et option d'installation
  `install.sh --llm-cloud` : voir `docs/INSTALL.md` § « LLM d'arbitrage chez un fournisseur
  cloud » pour l'état exact livré.
- **Image CPU Docker** : binaire `audiocpp_cli` précompilé (≈ 55 Mo, téléchargé au build,
  sha256 vérifié) — diarisation Nemotron 3 CPU dans l'image CPU.

#### « Discuter avec mes réunions »

- **Table `job_cards`** — une fiche courte par réunion (titre, type, date, confidentialité,
  participants, sujet, objectif, ordre du jour, abrégé de la synthèse, décisions, actions),
  recalculée à chaque écriture du contexte et supprimée avec le job. Mesuré sur 92 réunions :
  ≈ 600 tokens en médiane, contre ≈ 9 500 pour `meeting_context.json`. Migration
  `b4d1f6a8c2e9` ; les réunions existantes sont rattrapées au démarrage, et à la demande par
  `python -m transcria.maintenance.cli rebuild-job-cards`.
- **Demandes consommées par le worker** (`ask_requests`, `ask_turns`, migration `c7e2a9d4f1b6`) :
  une question sur l'ensemble des réunions visibles, filtrées AVANT la LLM (visibilité,
  confidentiel, groupes interdits et connecteurs en cloud), présélection pure en Python,
  réponse citée par numéro et **vérifiée** (une citation hors liste est retirée ; sans
  citation, la LLM lit les synthèses des trois réunions les plus proches ; la transcription
  d'une réunion n'est lue que sur demande explicite). Même verrou LLM que les jobs, jamais
  d'appel depuis le web. Prompt `ask_meetings_prompt.txt` en six langues, section
  `workflow.ask_meetings.*`, audit `job_ask_meetings`, rétention des conversations 30 jours.
- **Pages** : entrée de menu « Discuter » → `/meetings/ask` (question, case « inclure les
  réunions confidentielles que je vois », réponse avec son niveau et les cartes des réunions
  citées, bouton « chercher dans la transcription de cette réunion », conversation reprise au
  rechargement) et `/meetings/actions` (les actions des réunions visibles, par réunion ou par
  responsable, filtres type et dates — sans LLM). Interrupteur « Discuter avec mes réunions »
  dans `/admin/config`. Six langues. Banc Playwright `scripts/bench/ask_meetings_walkthrough.py`
  (`docs/DISCUTER_REUNIONS.md`).

#### Étape 6 « Lexique de session » : voir le sens de chaque remplacement avant de valider

- **Aperçu du sens, par fiche** : « “variante” → “forme validée” : N occurrence(s) dans la
  transcription rapide », recalculé à la frappe (même règle mot entier / casse ignorée que le filet).
  Une variante absente du texte alors que la forme validée y est pose la question « la ligne
  est-elle à l'envers ? » — vécu : une fiche retournée de travers (variante = la bonne forme).
- **Bouton « C'est une faute : la bonne forme est… »** : déplace la forme dans les variantes et
  laisse écrire la bonne graphie — plus de couper-coller pour les fiches « mot suspect » que la LLM
  livre à l'envers (11 sur 40 sur un job réel) ; mis en avant sur ces fiches.
- **Avertissements, jamais bloquants**, alignés sur le filet déterministe : forme validée qui
  ressemble à une phrase (ne remplacera rien), variante qui est la forme validée d'une autre ligne
  (ne sera pas appliquée), variante fréquente dans le texte (mot courant ?). L'écran dit ce que le
  code fera. JS dans `static/js/lexicon_hints.js` ; banc Playwright `scripts/bench/lexicon_step_walkthrough.py`.

#### Qwen4-35B-A3B sur les paliers 48 et 64 Go

- **Paliers 48 et 64 Go : Qwen4-35B-A3B** (Apache-2.0, 3B actifs) remplace Qwen3.6-35B-A3B
  (UD-Q6_K_XL sur 2 cartes, UD-Q8_K_XL sur 3). Qualifié sur une réunion réelle déjà traitée par
  Qwen3.6, Qwen3.8 et une LLM cloud : E2E 17/17, livrables relus côte à côte. Les anciens
  profils restent pour les installations existantes ; 8 à 32 Go inchangés.
- **GGUF en deux parties** : la 2ᵉ partie est une table n-gram de 21,8 Go gardée en **RAM
  système** (VRAM mesurée : 45,6 Gio sur 3 cartes pour le 64, 34,9 Gio sur 2 cartes pour le 48 ;
  RAM ≈ 21,7 Gio). Téléchargement (installateur, page Modèles) et contrôle de présence
  couvrent toutes les parties ; le planificateur de placement refuse ces paliers sous
  22 + 16 Go de RAM et propose le palier inférieur, avec la raison.
- **llama.cpp v1.1.1** (premier tag qui charge Qwen4) : images Docker all-in-one et binaire
  précompilé d'`install.sh` épinglés dessus ; le contrôle du binaire `llama-server` vérifie la
  version exigée **par le modèle du palier** (`scripts/detect_llama_server.py --min-semver`),
  plus seulement le seuil général. Le précompilé ai-dock v1.1.1 a été servi par le profil 48 Go
  (mêmes VRAM, appel d'outil et débit que le build local). La tête MTP (plus rapide) n'est pas
  activée : qualité avant vitesse.
- **Détection de `llama-server`** : la sonde (`--version`, `ldd`) tourne avec le même
  `LD_LIBRARY_PATH` que les profils (dossier du binaire en tête). Sans cela, le précompilé
  v1.1.1, dont les `.so` sont à côté du binaire, était déclaré « ne se chargera pas » à tort.

#### Cohere Transcribe 2.0 (moteur servi `cohere2`) et audio.cpp v0.9.8

- **`cohere2` devient la transcription par défaut des installations neuves avec GPU ≥ 12 Go**
  (mode express et installation non interactive `-y`). L'installateur compile audio.cpp en CUDA, télécharge les poids, vérifie que le
  serveur démarre, puis seulement bascule ; à la moindre étape en échec, le moteur natif (whisper
  sans token, Cohere natif avec) reste en place et sert de repli. `--no-served-stt` pour s'en
  passer. **Une installation existante n'est jamais basculée** : pour l'adopter,
  `venv/bin/python -m transcria.installer.cli audiocpp --force` puis
  `venv/bin/python -m transcria.installer.cli default-stt --config config.yaml`, ou la page Modèles.
  Sans GPU et sur les petites cartes : Kroko, inchangé.
- **Docker : `scripts/docker_quickstart.sh` pose aussi `cohere2`** sur une configuration qu'il vient
  de générer (mode GPU, carte ≥ 12 Go) : poids tirés dans le volume `models`, serveur audio.cpp de
  l'image lancé pour vérification, puis bascule ; `TRANSCRIA_SERVED_STT=0` pour s'en passer. L'image
  `:bundled` (zéro téléchargement) garde whisper. Les poids d'un moteur servi peuvent désormais
  vivre dans `MODELS_DIR` quand le runtime est livré en binaires seuls.
- **Un moteur STT servi fait libérer la LLM d'arbitrage inactive** quand la VRAM manque, comme un
  moteur natif. Jusqu'ici il attendait sans fin derrière une LLM laissée chargée.
- **Admission VRAM des moteurs servis calée sur la taille réelle de la carte** : sur une carte de
  12 Go, la fraction par défaut sous-estimait le besoin (moteur admis puis lancement en échec).

- **Nouveau moteur STT servi `cohere2`** : Cohere Transcribe 2.0 (2B, Apache-2.0, **non gated** —
  aucun token Hugging Face) servi par audio.cpp. Mesuré sur nos 8 fenêtres de réunion réelle :
  **WER 0,377, le meilleur du banc**, ~6 s par fenêtre de 5 min, ~3,1 Gio de VRAM (témoin
  Qwen3-ASR le même jour : 0,402) quand la fenêtre lui est envoyée entière ; dans le pipeline,
  découpé par tours de parole : 0,443 (Whisper 0,437, Cohere natif 0,460), deux fois plus vite. Opt-in comme les autres moteurs servis : page Modèles ou
  Réglages (port 8025, `scripts/launch_stt_cohere2.sh`). Le backend par défaut ne change pas.
- **audio.cpp v0.9.8** (précompilé CPU et build CUDA, trois Dockerfiles). Fumé contre la
  v0.9.3 : tours de diarisation Nemotron 3 identiques (CPU et CUDA), texte Qwen3-ASR identique.
  Après mise à jour, reconstruire le runtime : `installer.cli audiocpp --force` (les poids sont
  conservés) et `installer.cli audiocpp --prebuilt`.
- `scripts/stop_stt.sh` couvre aussi les ports 8024 et 8025.

#### Retours utilisateurs

- **Notifications** : bilan d'accueil admin (SMTP désactivé, hôte manquant, comptes sans
  adresse), bandeau « N réunions attendent votre validation », e-mail de pré-analyse et
  messages du lancement automatique plus explicites.
- **`workflow.summary_by_turns` activé par défaut** : diarisation avant la STT rapide ; 18/19
  descriptions de participants justes contre 11/19, pour +15 à +25 % sur la durée de l'étape
  Résumé (`false` pour l'ordre historique).
- **Portugais (Brésil)** : interface, prompts et livrables (contribution native).
- Lexique : forme à écrire visible, priorités tolérantes, formes « A / B » signalées.
- **Étape 5, écoute des locuteurs** : les extraits s'ouvrent dans le cadre du locuteur cliqué,
  juste sous ses champs — plus tout en bas de la liste, ce qui obligeait à descendre puis
  remonter. Ouvrir un second locuteur ne referme plus le premier.
- Plafond absolu des phases LLM porté à 7200 s (un agent qui produit n'est plus tué) ;
  inventaire VRAM sans contexte CUDA ; moteurs mis à jour (audio.cpp 0.9.3, parakeet.cpp,
  llama.cpp 0.8.0 puis 1.1.1, opencode 1.19.5) ; planchers de dépendances relevés.

### Corrigé

- **Retour en LLM locale refusé depuis l'écran « LLM d'arbitrage »** quand la configuration locale
  d'origine n'avait pas de `services.backend` explicite : `cloud` restait en place et le schéma
  refusait `local/…`. Le retour pose désormais le backend local (script, ou Ollama s'il est configuré).
- **Délai de démarrage de la LLM locale** porté de 600 à 900 s et réglable
  (`services.arbitrage_llm_start_timeout_s`) : un modèle des paliers 48/64 Go chargé à froid depuis un
  disque occupé dépassait 600 s, et le résumé partait en échec alors que le modèle finissait de charger.

- **TranscrIA n'arrête plus une LLM d'arbitrage qu'il n'a pas lancée, et la laisse chargée
  après un traitement.** Vécu : une LLM servie par un service systemd était arrêtée en fin de
  traitement ; sortie propre ⇒ pas de relance (`Restart=on-failure`) ⇒ rechargement manuel.
  Désormais (1) la fin de pipeline ne l'arrête plus par défaut (`workflow.arbitration_llm.
  stop_after_pipeline: false`) : le job suivant la réutilise, la VRAM est rendue à la demande
  quand un STT/une diarisation en manque ; (2) seule une LLM LANCÉE par TranscrIA (registre de
  PID persistant, session du lanceur) est arrêtée, en fin de pipeline comme à la récupération
  de VRAM — un serveur démarré ailleurs est consommé, jamais arrêté (le job attend, l'admin est
  alerté). `stop_after_pipeline: true` rétablit l'arrêt systématique.
- **Plus d'annotations de doute dans la synthèse livrée.** Vécu sur un job réel (LLM cloud) : la
  synthèse portait 25 parenthèses « (transcrit « X », probablement Y) » / « (probablement Z, à
  valider) », toutes retirées à la main. Trois défenses : le prompt de résumé l'interdit (v2.10, six
  langues — le doute va dans les termes douteux, jamais en ligne), la relecture finale les retire
  (v1.1, seule suppression autorisée), et le rapport qualité compte celles qui restent dans la
  synthèse EFFECTIVE (`synthesis_inline_annotations`, point de relecture en six langues). L'étape 4
  dit aussi qu'il est inutile de remplacer les SPEAKER_XX à la main : le rapport y met les noms
  validés à l'étape 5.

- **Le résumé de contrôle ne meurt plus avec la connexion.** La phase (STT rapide, locuteurs, LLM :
  1 à 10 min, davantage en cloud) tournait DANS la requête HTTP du bouton « Générer le résumé » ; un
  redémarrage du service, un proxy ou un onglet fermé la coupait net — vécu : « Erreur réseau » à
  l'écran, job figé « résumé en cours ». `POST /api/jobs/<id>/summary` met désormais TOUJOURS le résumé
  en file (le véhicule déjà utilisé par l'autostart, l'attente de VRAM et le frontal split) et répond
  aussitôt ; le worker exécute, le wizard suit l'état et recharge la page à la fin. Vous pouvez quitter
  la page. Une file déjà occupée par un autre traitement du job est dite (409), un worker absent aussi
  (503). Le bandeau d'échec du résumé distingue maintenant la LLM injoignable (diagnostic `transcria
  doctor`) de la production vide. Attrapé au banc Playwright en passant : le suivi d'une étape serveur
  appelait `/status` en POST (405) et rechargeait la page à l'instant ; et le bandeau d'attente affichait
  l'état brut du job (« analyzed ») — il nomme désormais l'étape en file (`execution_mode`, champ additif
  de `GET /api/jobs/<id>/status`). Banc : `scripts/bench/summary_queue_walkthrough.py`.

- **Filet déterministe du lexique : plus de substitution faussée par une saisie humaine.** Vécu sur
  un job réel (LLM cloud, 2026-11-08) : une fiche de l'étape 6 portait « Cloud » comme variante d'un
  bout de phrase ; le filet enchaînait « Cloudé » → « cloud » → ce bout de phrase, 5 fois dans le SRT
  livré et dans la synthèse du DOCX, là où la LLM de correction avait justement refusé l'entrée.
  Désormais (`context/lexicon.sans_variantes_douteuses`, source unique partagée avec le lexique
  transmis à la LLM) : une forme validée qui porte une ponctuation de phrase ne remplace rien ; une
  variante qui est la forme validée d'un autre terme est écartée ; les remplacements se font en UNE
  passe (jamais d'enchaînement). Les refus sont dits dans le rapport qualité et les points à vérifier
  (« Lexique : N substitution(s) non appliquée(s) automatiquement — … »), dans la langue des
  livrables. Les variantes légitimes restent remplacées : le filet reste entier pour les LLM locales.

- **Le lexique validé s'applique partout, de façon déterministe.** Après la LLM de correction et la
  relecture finale, un filet remplace dans la transcription toute variante déclarée fautive par sa
  forme validée (texte des sous-titres seuls). Au rendu, le rapport Word (titre, objectif, ordre du
  jour, synthèse même retouchée, décisions/actions, verbatim), le `summary.md` du paquet, la fiche
  de réunion et les sources de « Discuter » portent les formes validées — fichiers du job intacts.
  Formes « A / B » et, en verbatim, expansions de sigles exclues. Vécu : « Théo »/« TéHOU »
  mélangés dans le DOCX malgré un lexique validé.
- **Un job qui attend dit pourquoi** : l'ordonnanceur pose la raison du report (mémoire GPU locale
  avec le besoin en Mo, LLM d'arbitrage, nœud distant) dans l'état d'exécution, exposée par
  `GET /api/jobs/<id>/status` et affichée par le wizard ; journal une fois par raison (une heure
  d'attente muette vécue le 2026-11-07).
- **Nemotron 3 en `auto` n'attend jamais une carte** : aucune VRAM exigée à l'admission, la
  diarisation finale bascule sur CPU faute de GPU libre ; le choix GPU/CPU est désormais dans
  Réglages (« Nemotron 3 : calcul »).
- **Plus de résumé en double** : l'analyse audio lancée en arrière-plan n'écrase plus l'état d'un
  résumé déjà en cours (deux résumés tournaient en parallèle sur le même dossier).
- **Serveur de mon organisation = consommé, jamais géré** : un backend `http` déclaré n'est plus
  lancé, arrêté ni préempté par TranscrIA, même sur `127.0.0.1` (un vLLM de l'admin a été tué par
  le script d'arrêt puis remplacé par llama-server). Cohérence à tous les points de décision :
  cycle de vie, verrou, admission VRAM, sondes du chien de garde (schéma https + clé), doctor
  (script/placement « sans objet », sonde à l'URL déclarée), page Modèles (ligne d'information,
  bascules refusées).
- **Le worker suit la configuration vivante** : un changement de moteur STT/diarisation dans
  Réglages vaut pour le job suivant (le résumé partait encore avec l'ancien moteur).
- **Diariseur sans torchcodec** : extraits et empreintes locuteurs lus par libsndfile depuis le
  WAV PCM (segfault réel dans le décodeur AAC appelé par torchcodec).
- **`config.yaml` garde son propriétaire** quand le service (root) le sauvegarde depuis
  l'interface.

- Plus d'animation « en cours » après la fin d'un traitement ; participants : nom et fonction
  séparés à l'étape 5.

## [0.4.7] — 2026-10-10

La détection des locuteurs change de défaut : « auto » retient Nemotron 3 de 1 à 8 voix
(sans token, en quelques secondes, sur CPU dès l'upload) et garde pyannote au-delà — avec
un binaire précompilé pour que rien ne se compile, une page Modèles qui le propose aux
installations existantes, et un doctor qui le dit.

### Ajouté

#### Diarisation « auto » : Nemotron 3 de 1 à 8 voix, pyannote au-delà

- **`models.diarization_backend: auto`** (défaut des configurations neuves) — règle pure et
  résolue **par job** (`diarizer_factory.resolve_auto_backend`) : fourchette absente ou
  ≤ 8 voix → Nemotron 3 ; > 8 voix → pyannote ; comptage **exact** saisi → pyannote (seul
  backend qui honore `num_speakers`) ; Nemotron non installé → pyannote (comportement
  historique) ; aucun token HF → Nemotron quoi qu'il arrive plutôt qu'un échec. Les
  configurations existantes gardent leur valeur explicite.
- **La passe lancée dès l'upload ne touche plus la carte graphique** : `run_speaker_detection`
  réserve selon le backend résolu (plus un « pyannote » figé), et Nemotron 3 y tourne sur CPU —
  zéro VRAM, jamais de préemption de la LLM d'arbitrage ; la diarisation finale du pipeline
  réutilise le checkpoint. C'est le remède au « traitement qui attend la VRAM dès le
  téléversement » remonté par des utilisateurs.
- **Binaire audio.cpp précompilé** (`installer.cli audiocpp --prebuilt`, 55 Mo, archive CPU
  « portable » de la release épinglée, **sha256 vérifié** avant extraction, posé sous
  `runtimes/audiocpp/prebuilt/` à part du build CUDA) : aucune chaîne de compilation. Vérifié :
  tours **identiques** au build CUDA local, 73 s d'audio en 2 s. Ce binaire est **CPU seul**
  (il refuse `--backend cuda`) : le diariseur le sait et ne réserve alors aucun GPU, à aucune
  phase. Un build CUDA existant reste préféré.
- **Phase `nemotron-diar`** (`installer.cli nemotron-diar`) : binaire (CUDA s'il existe, sinon
  précompilé) + GGUF 199 Mo — ce que `install.sh` fait désormais **par défaut**
  (`--no-nemotron-diar` pour s'en passer).
- **Page Modèles** : deux lignes (runtime + poids) pour `auto`/`nemotron_diar` ; pour une
  installation en `pyannote`/`sortformer`, une carte « recommandé » avec **« Activer la
  diarisation auto »** (refusé tant que les deux pièces manquent) et « Garder mon réglage
  actuel » (`models.diarization_suggest_auto: false`). Bilan d'accueil et doctor
  (`check_diarization_auto_suggestion`, et `check_nemotron_diar_runtime` qui nomme le repli
  pyannote d'un `auto` incomplet) relaient la même recommandation, depuis la même source.
- **Docker** : l'image GPU slim tire le GGUF au premier démarrage (`provision_diarization_model`,
  best-effort) ; la bundled l'embarque avec sa licence (`licenses/OpenMDW-1.1.txt`, NOTICE §3 bis)
  et `release_bundled.sh` le vérifie ; le quickstart n'impose plus Sortformer sans token.

### Modifié

- **Qwen 3.8-27B sur Ollama et vLLM aussi** : la 0.4.6 ne l'avait validé qu'en llama.cpp.
  Deux essais réels de plus — `qwen3.8:27b` sur Ollama 0.35 (le démon charge le modèle avec
  son contexte natif de 262 144 jetons, 700 lignes correctement comptées sur 18 k jetons) et
  `Qwen/Qwen3.8-27B-FP8` sur vLLM 0.23 (TP=4, FP8 Marlin sur Ampere, parser d'outils
  `qwen3_xml` de la recette Qwen 3.8), E2E 17/17 chacun. Les paliers Ollama 24/32 et vLLM
  48/96 basculent ; vLLM n'a pas eu besoin de monter de version. Limite connue de la voie
  vLLM : l'effort de réflexion reste celui du modèle (xhigh, appliqué par requête) — les
  phases LLM y sont nettement plus longues qu'en llama.cpp, où le profil règle `medium`.
- **Mode express** : le duo sans token devient whisper (ou Kroko) + diarisation « auto »
  (Sortformer n'est plus le défaut sans token ; il reste sélectionnable).

### Corrigé

- **PyAV épinglé `< 19`** : PyAV 19.0 (29 septembre) retire l'argument `metadata_errors` de
  `av.open()` que faster-whisper 1.2.1 passe encore — toute transcription whisper d'un venv
  **neuf** échouait (`TypeError`) ; les venv existants gardent leur PyAV 17/18 et n'étaient pas
  touchés. Attrapé par la gate d'installation vierge, même classe de panne que SQLAlchemy 2.1
  en 0.4.6 (la CI et les installations neuves résolvent les dépendances fraîches).
- **Build CUDA d'audio.cpp qui ne se charge plus** (bibliothèque CUDA de l'hôte changée) : le
  diariseur Nemotron 3 bascule sur le précompilé CPU s'il est posé (signalé dans le journal),
  la phase `nemotron-diar` ne fait confiance à un build CUDA que s'il démarre, et le doctor
  nomme un binaire présent mais qui ne démarre pas.
- **`install.sh`** : les blocs opt-in runtimes STT servis et meeting-runner appelaient des
  fonctions de journal inexistantes (`log`, `warn`) — code 127 sous `set -e` dès qu'on les
  activait.

## [0.4.6] — 2026-10-01

La version des moteurs à jour : audio.cpp, parakeet.cpp, llama.cpp et opencode remontés à
l'amont, Qwen 3.8 sur le palier 32 Go, une diarisation à huit locuteurs sans token, et
opencode v1 comme v2 reconnus — chaque mise à niveau validée par un essai réel, et
quelques pièges d'amont absorbés au passage.

### Ajouté

#### Diarisation Nemotron 3 : huit locuteurs, sans token, GPU ou CPU

- **Backend `nemotron_diar`** (`models.diarization_backend`, opt-in) : NVIDIA Nemotron 3
  Diarization, jusqu'à **8 locuteurs** en ordre d'arrivée, licence OpenMDW 1.1, **non
  gated** — là où pyannote exige un token et où Sortformer plafonne à 4. Mesuré sur trois
  réunions réelles : **7 locuteurs exacts** sur une réunion de 1 h 52 en ~15 s (pyannote met
  des minutes), 4/4 sur 46 min, et sur un extrait de 15 min un troisième locuteur réel que
  pyannote fusionnait. Tourne aussi sur **CPU** (~57× le temps réel) : aucune VRAM réservée
  quand `nemotron_diar.backend = cpu`.
- Servi par le binaire `audiocpp_cli` du runtime audio.cpp en **sous-process** — aucun
  serveur, aucun port : NeMo 3.0.0 (PyPI) ne sait pas instancier ce modèle (encodeur RoPE),
  et parakeet.cpp aborte à la fermeture sur GPU. La sortie brute chevauche (6 à 11 % du
  temps de parole) : post-traitement pur et testé — tours exclusifs (la voix la plus
  confiante l'emporte, à égalité celle qui parlait déjà), locuteurs fantômes rattachés à
  leur voisin (rien n'est jeté), renumérotation par ordre d'arrivée.
- Page « Modèles », doctor, formulaire de configuration et fourchette de locuteurs (bascule
  pyannote au-delà de 8, comme Sortformer au-delà de 4) connaissent le nouveau backend.

#### Qwen 3.8-27B sur le palier 32 Go

- **Nouveau modèle recommandé du palier 32 Go** (`unsloth/Qwen3.8-27B-GGUF`, UD-Q5_K_M,
  Apache-2.0), validé par l'E2E réel 17/17 sur llama.cpp v0.5.0 ; 28 462 Mio mesurés à
  192K de contexte (moins que le 3.6). Les autres paliers restent en Qwen3.6 : la famille
  3.8 n'a pas de 35B-A3B. Le profil 3.6-27B **reste livré** pour les installations qui le
  servent — la recherche du profil d'un palier suit désormais le modèle du catalogue, pas
  l'ordre alphabétique.
- Qwen 3.8 réfléchit beaucoup par défaut (`reasoning_effort` xhigh : 37 min de LLM pour
  73 s d'audio). Le profil règle **`medium`** par la variable `LLAMA_ARG_REASONING_EFFORT`
  (résumé 8,7 → 2,6 min, relecture finale 13 → 5 min, mêmes 17/17) — variable et non
  drapeau, car `--reasoning-effort` n'existe que depuis llama.cpp b10434 et ferait échouer
  un binaire plus ancien.
- **Page « Modèles » honnête après une montée de version** : quand la LLM recommandée du
  palier manque mais qu'une autre est servie et fonctionne, elle est affichée
  « recommandé » (avec la LLM en service nommée), plus « absent » — et le bilan de premier
  démarrage ne la compte plus comme manquante.

#### opencode v1 et v2, tous deux supportés

- opencode vit en deux lignes depuis septembre : v1 (`opencode-ai`) et v2 (`@opencode/cli`,
  serveur partagé), même binaire, non installables côte à côte, mises à jour automatiques.
  TranscrIA **lit la version à chaque lancement** et adapte sa ligne de commande : la v2 est
  appelée en `--standalone` (jamais le serveur partagé, qui ignorerait l'isolation par run et
  survivrait au kill) avec `PWD` posé sur le scratch, `--dir` n'existant plus. Vérifié par un
  run réel v2.0.19 ; le doctor affiche la ligne détectée.
- **L'installeur n'écrase plus jamais votre opencode** : un binaire présent (v1 ou v2) est
  utilisé tel quel ; en son absence, une **copie privée épinglée** est posée sous
  `~/.transcria/opencode/` (rien sur le PATH, `--no-modify-path`). Le Dockerfile de base épingle
  la même version (garde en test).

#### Le doctor suit

- **Deux vérifications de plus** : la diarisation `nemotron_diar` (binaire `audiocpp_cli` ET
  GGUF présents — le backend tourne en sous-process, rien ne le découvrirait avant le premier
  job) et les **options liées à une version** dans le script de lancement de la LLM
  (`--no-mmap`, `--mmap`, `--mlock`, `--load-mode` — lues aussi dans le profil qu'un wrapper
  généré exécute) : exactement ce qu'une mise à niveau de llama.cpp casse en silence. Le
  doctor affiche aussi la ligne d'opencode détectée (v1/v2).

### Modifié

- **audio.cpp v0.9.0** (342 commits) et **parakeet.cpp** du 2026-09-30 : nouveaux
  épinglages, images Docker synchronisées, `audiocpp_cli` livré à côté du serveur. La règle
  « requalification sur le banc à chaque bump » devient « **test de fumée réel** » (lancer le
  moteur, transcrire un fichier) — la requalification est réservée à un changement de modèle.
- **llama.cpp v0.5.0** : l'amont numérote désormais en semver ; le détecteur de version lit
  les deux schémas (`bNNNN` et `vX.Y.Z`, tout semver descendant de b9630), le binaire
  précompilé d'`install.sh` est épinglé par tag (`v0.5.0`, sha256 vérifié, correspondance
  exacte — plus de « build voisin »), les images Docker compilent la même release.

### Corrigé

- **`--no-mmap` a disparu de llama.cpp v0.5.0** (remplacé par `--load-mode`, lui-même absent
  avant b10105) : aucun des deux drapeaux ne couvre la plage de versions supportée, les neuf
  profils de lancement ne le passent plus (chargement par défaut, +1,5 s mesuré, mémoire
  égale) et un test refuse tout drapeau lié à une version.
- **Politique de permission opencode dans le bon ordre** : opencode applique la dernière
  règle qui correspond, dans l'ordre des clés — le `"*": "deny"` final écrasait l'`allow` de
  l'arbre de travail (en v1 comme en v2). Inversé, réparé sur les configs existantes.
- **Récupération des opencode orphelins** : les `.opencode.pid` vivent dans le scratch
  d'agent depuis l'isolation des agents, pas sous `jobs/<id>/` — la réconciliation ne les
  trouvait plus. Cherchés au bon endroit, et le signal vise le groupe de process (wrapper
  npm, serveur privé v2).
- Le profil de lancement d'un palier est celui qui charge le modèle du catalogue, dans
  l'installeur comme dans l'entrypoint Docker.

## [0.4.5] — 2026-08-26

La version du banc des règles : une campagne de ~35 parcours complets sur des réunions
réelles a mesuré ce que chaque règle de prompt fait vraiment — et transformé les leçons
en code. L'animateur validé entre dans le compte rendu, le prompt de correction est
refondu pour parler à ceux qui corrigent, et une série de gardes déterministes attrape
ce qui échappait à tout le monde.

### Ajouté

#### L'animateur, validé par l'humain, structure le compte rendu

- **Case « ★ Animateur » à l'étape des participants** : un choix humain explicite,
  transmis à la LLM comme **fil de structure** de la synthèse (ordre du jour,
  transitions, décisions) — jamais comme autorité de contenu : les faits de chaque
  locuteur pèsent à égalité. Règle répliquée dans les cinq langues de prompts.
- **Suggestion d'animateur** d'après les rôles détectés (« anime », « dirige la
  réunion »…) : une proposition à un clic, jamais cochée d'office — le devinage
  statistique par tours de parole a été essayé puis retiré, le corpus réel l'ayant
  montré non discriminant.
- **Réancrage de la synthèse sur la transcription corrigée** : la synthèse est rédigée
  sur la transcription rapide, d'avant correction ; la phase de correction délègue
  désormais sa réécriture factuelle (noms, chiffres, dates) à un subagent dédié qui
  lit le SRT corrigé — best-effort, jamais bloquant, l'édition humaine toujours
  souveraine. La relecture finale fait ensuite arriver sa version harmonisée dans le
  document quand l'humain n'a pas touché au texte.
- **Longueur de synthèse ancrée sur la durée** : la durée mesurée de l'audio est
  injectée dans l'instruction, avec un plancher vérifié par le code (un paragraphe
  par quart d'heure et par point d'ordre du jour). Mesuré avant : la synthèse
  plafonnait à ~4 000 caractères, sur 15 minutes comme sur 2 heures.

#### Ce que le pipeline n'arrivait pas à dire, il le dit

- **Diff factuel annexé à chaque rapport de correction** : le rapport de l'agent est
  une auto-déclaration ; l'annexe calculée mécaniquement montre CE QUI a changé —
  une modification absente du rapport se voit immédiatement. Cinq langues.
- **Segments fortement réécrits signalés à l'éditeur SRT** (« fortement réécrit par
  la correction ») : l'humain arbitre là où la machine a le plus touché, au lieu de
  relire 1 500 segments.
- **Passes LLM muettes visibles** : une correction qui n'a rien modifié ou une
  relecture finale sans sortie (gel amont, moteur tombé) levait zéro signal — le
  job se terminait « avec succès ». Les deux rapports qualité (léger et complet) le
  disent désormais, gardés par le profil de traitement.
- **Marquage exigé par les hints vérifié** : tout segment signalé fortement douteux
  doit porter son marqueur `[INCERTAIN]` — les manquants remontent en point à
  vérifier.
- **Synthèse éditée à la main signalée** : quand l'utilisateur modifie la synthèse à
  l'étape 4, son texte est conservé tel quel par conception (réancrage et
  harmonisation s'abstiennent) — le rapport le dit, avec les variantes du lexique
  validé encore présentes dans son texte, exemples à l'appui.

### Modifié

#### Le prompt de correction, refondu pour son vrai lecteur (v4)

- Relire le prompt **depuis le siège de l'agent qui fait le travail** a montré qu'il
  parlait à un lecteur qui n'existe pas : les subagents — les seuls à corriger — ne
  voyaient que quatre lignes de consigne, pendant que le catalogue des corrections
  autorisées restait chez l'orchestrateur, qui a interdiction de corriger. La v4
  (180 lignes contre 336, cinq langues) : consigne ouvrière autosuffisante, plages
  de délégation **calculées par le code** (segments, lignes, intervalle temporel),
  réancrage délégué, rituels morts supprimés. Validée sur quatre parcours réels :
  interprétations hasardeuses en baisse, durée en baisse, conformité stable.
- **Les trois prompts allégés** : justifications, récits d'incident et en-têtes de
  changelog retirés après mesure (aucune garantie ne bouge) — seules les contraintes
  portent, la rhétorique dilue. Un marqueur d'attention subsiste, sur le seul point
  où il aide : les marqueurs d'attention conviennent aux ordres binaires (lancer une
  étape), jamais aux règles de dosage — mesuré dans les deux sens.
- **La relecture finale traite ses plages séquentiellement**, comme la correction :
  face à un serveur LLM mono-slot, deux sessions simultanées se bloquent.

#### Moteurs et modules externes à jour

- **audio.cpp** remonté à l'amont du jour (164 commits) : sélection d'arch CUDA
  corrigée, robustesse du chargement concurrent, allocateur de graphes ASR réécrit —
  validé en réel (WAV de 15 minutes transcrit en 24,6 s). **parakeet.cpp** et
  **opencode** (1.18.22) à jour. Épinglages synchronisés dans les trois Dockerfiles.

### Corrigé

#### Des gardes déterministes là où les consignes ne tenaient pas

- **Une forme validée « A / B » ne pilote plus de remplacement** : mesuré sur des
  rejeux réels, une entrée de ce genre substituait un nom par la fonction qu'il rend.
  Refusée en code — dans le lexique transmis à l'agent ET dans la copie de contexte
  (la seconde porte, découverte quand la première ne suffisait pas). L'entrée reste
  visible pour l'humain.
- **L'expansion en toutes lettres d'un sigle n'est plus une « variante »** à
  substituer : la correction remplaçait des mots réellement prononcés par le sigle,
  sur ordre des données. Même trajectoire : règle de prompt mesurée inefficace,
  refus en code.
- **La garde d'intégrité du SRT vérifie aussi la structure des blocs** : un SRT aux
  segments éclatés par des lignes vides passait la parité et le ratio.
- **Un marqueur qui a dévoré le mot est réparé** : texte d'origine restauré, doute
  conservé en fin de segment — l'humain doit pouvoir lire ce qui a été dit.
- **Le filet `[INCERTAIN]` de l'éditeur SRT était mort depuis l'origine** (il
  cherchait le marqueur sans sa raison) ; la numérotation du document sautait un
  numéro sur une section vide ; l'avertissement de longueur lisait le marqueur
  français sur tous les livrables. Corrigés.

#### Un watchdog qui ne tue plus sur un seul capteur

- Le plafond de silence tuait des relectures finales **en plein travail** (34 à
  84 minutes de travail réel détruites) : le kill exige désormais silence ET moteur
  LLM inactif, **corroboré par l'activité des GPU de la LLM** — détectés par
  port → PID → VRAM sur toute topologie, la config n'étant plus qu'un repli. Sept
  faux kills évités en une seule relecture longue, mesuré en production.
- **Les libellés techniques ne sont plus des noms** : `SPEAKER_01` devient
  « Locuteur 1 » dans le compte rendu, un rôle nu (« Animateur ») ne se propage plus
  comme nom de personne, et « Score qualité » devient « Fiabilité de la
  transcription » — le score mesure la transcription, pas la prestation.
- **La garde vie privée ne publie plus ce qu'elle protège** : liste en empreintes
  SHA-256, identifiants snake_case éclatés, sentinelle fictive qui prouve le
  mécanisme. Elle a intercepté une récidive avant le dépôt public depuis.

## [0.4.4] — 2026-08-14

La version des premiers retours externes : deux installations de testeurs, deux vrais
bugs trouvés et corrigés à la racine, une première contribution native — et le support
natif des RTX 50xx.

### Ajouté

#### Première connexion impossible à rater : page de création du compte

- **Page `/setup`** : sur une base vierge (backend local), la **première visite du
  portail** demande de créer le compte administrateur (identifiant + mot de passe de
  votre choix, connexion immédiate). Fini le secret d'amorçage à retrouver dans un
  journal (issue #11 : le premier testeur externe a terminé son installation sans
  pouvoir se connecter — le mot de passe généré n'était annoncé nulle part). La page
  se verrouille dès qu'un compte existe ; `auth.first_admin_password` configuré crée
  le compte au premier démarrage sans page (automatisation) ; les backends fédérés
  (SSO) ne la voient jamais. Traduite dans les cinq langues.
- **Le résumé final d'`install.sh` dit comment se connecter** (bloc « Première
  connexion »), le quickstart Docker aussi — et la **gate d'installation joue
  désormais le parcours réel** (redirection `/setup` vérifiée, formulaire posté,
  connexion avec le compte créé) au lieu d'injecter un mot de passe connu : cette
  classe de régression fera échouer la gate. Des tests de dérive verrouillent les
  sentinelles entre `store.py`, l'installateur et les scripts shell (la classe exacte
  du bug : S1.4 avait changé le défaut Python sans que le shell suive).

#### ffmpeg : le script propose de l'installer

- `install.sh` détecte ffmpeg absent et, sur apt (TTY + sudo/root), **propose de
  l'installer** — une question, consentie, puis re-vérification complète (issue #9,
  la seconde friction du même testeur : le script savait quoi faire et le faisait
  taper). Refus ou mode non-interactif : message clair et arrêt, comme avant (le
  message mentionne désormais aussi `dnf install ffmpeg-free` pour Fedora).

#### RTX 50xx (Blackwell) : support natif dans les images GPU

- Les images all-in-one passent en base **CUDA 12.8.1 + torch cu130** (le couple déjà
  éprouvé de l'image resource-node) et toutes les compilations CUDA (llama.cpp,
  audio.cpp, parakeet.cpp) embarquent le **SASS `sm_120`** : les RTX 5060 Ti/5070/5080/
  5090 tournent nativement en Docker. **CASSANT : driver NVIDIA ≥ 580 requis** (roues
  CUDA 13) — driver plus ancien : rester sur les images 0.4.3 ou mettre à jour. Le
  préflight GPU du quickstart refuse tôt avec un message actionnable.

### Corrigé

- **`install.sh` s'arrêtait en silence sans ffmpeg** (issue #9) : sous `set -e`,
  l'échec du check tuait le script avant l'affichage du message. Corrigé, puis audit
  de la classe entière (28 sites `VAR=$(cmd)`) : une seconde instance vivante corrigée
  (`--install-llama-prebuilt`).
- **Catalogue espagnol relu par un locuteur natif** — 56 chaînes corrigées (registre,
  genre, idiomes), merci **@AlexMnrs** pour la première contribution externe du projet
  (#10). Le badge « bêta » de l'espagnol reste en place jusqu'à relecture native des
  prompts et libellés de documents.
- Le tableau de détection des modèles (et l'invite Cohere) honore le **backend
  configuré** : quand l'express a basculé sur whisper/sortformer, Cohere et pyannote
  s'affichent « non requis » au lieu d'un « MANQUANT » anxiogène.

## [0.4.3] — 2026-08-09

Trois langues en bêta — allemand, espagnol, italien — et Windows 11 rejoint les
plateformes d'installation, par un script guidé.

### Ajouté

#### Trois langues en bêta : allemand, espagnol, italien

- **Interface complète** dans les trois langues (catalogues gettext de 1 462 chaînes
  chacun, glossaires terminologiques imposés, registre de politesse Sie/usted/Lei) ;
  le sélecteur de langue badge ces locales **« bêta »** tant qu'un locuteur natif n'a
  pas validé la traduction — les relectures natives sont bienvenues (issue #8). Un
  exploitant peut retirer une locale de `i18n.available_locales` pour ne pas la
  proposer.
- **Livrables localisés de bout en bout** : prompts LLM `configs/prompts/de/`,
  `configs/prompts/es/` et `configs/prompts/it/` (résumé, correction, relecture
  finale, affinage), marqueurs de section par langue, libellés du compte-rendu Word,
  profils de traitement, types de réunion (adaptation institutionnelle : CSE →
  Betriebsrat / Comité de empresa / Comitato aziendale), rapports qualité et légers,
  points de relecture, messages d'affinage et formulaire de consentement vocal —
  plus un seul « if lang == en » inline dans le code, tout vit en tables par langue
  avec repli français. Validé par un E2E GPU réel sur audio allemand (fables de
  Lessing, LibriVox) : résumé, correction, rapports et DOCX sortis en allemand.
- **Garde de contrat générique** : tout répertoire `configs/prompts/<lang>/` est
  automatiquement soumis aux contrats machine (fichiers de sortie, marqueurs parsés,
  placeholders) — l'anglais lui-même n'était pas couvert.

#### Windows 11 : installation guidée (WSL2 + Docker)

- **`scripts/windows/Install-TranscrIA.ps1`** : deux commandes PowerShell à coller,
  le script vérifie la machine (Windows, carte NVIDIA, RAM, espace par disque), pose
  deux questions (quel disque C:/D:/E: — Ubuntu ET les données Docker iront dessus ;
  quelle image — bundled recommandée), puis enchaîne WSL2, `.wslconfig` calculé,
  Docker Desktop silencieux, test GPU, téléchargement et démarrage — et ouvre le
  navigateur sur le portail. Idempotent : après un redémarrage Windows, on le
  relance et il reprend.
- **`docs/QUICKSTART_WINDOWS.md`** (FR/EN) : la voie guidée, le pas-à-pas manuel,
  les 5 pannes classiques (driver dans WSL, VHDX, OOM, veille, VPN/antivirus) et la
  réponse Windows Server (2022+/2025 possibles via docker-ce, Docker Desktop non
  supporté). Vérifié sur les documentations officielles Microsoft/NVIDIA/Docker ;
  la validation sur machine réelle est en cours et la page l'annonce.

## [0.4.2] — 2026-08-07

L'installation devient accessible à l'utilisateur lambda — et aux cartes gaming
8 Go, du natif au Docker bundled.

### Ajouté

#### Installation express + premier démarrage guidé

- **Mode express d'`install.sh`** (nouveau défaut) : détections automatiques (GPU →
  palier LLM, `psql` → PostgreSQL, token HF → choix des modèles), un récapitulatif
  « voilà ce que je vais faire », une confirmation. `--expert` redonne le pas-à-pas
  question par question.
- **Checklist de premier démarrage** sur l'accueil : modèles absents, GPU non vu,
  mot de passe admin à changer… chaque point avec un lien pour corriger ; la
  checklist disparaît quand tout est vert.
- **Page QUICKSTART** (FR/EN) : « de zéro au premier compte-rendu », deux chemins
  (Docker ou natif), une page.

#### Palier LLM 8 Go + profil CPU

- **Nouveau palier d'arbitrage 8 Go** : Qwen3.5-4B Q5_K_M (contexte 131K, ~6,4 Go
  chargé) — qualifié en E2E réel (correction chirurgicale, résumé fidèle). Les
  cartes gaming 8-11 Go font désormais tourner le workflow complet.
- **Profil CPU** (sans GPU) : transcription Kroko + diarisation, phases LLM
  désactivées proprement.
- **Docker bundled dès 8 Go** : l'image bake AUSSI le palier 8, et l'entrypoint
  **rétrograde automatiquement** le palier par défaut sur carte < 12 Go (jamais de
  montée automatique). Plancher preflight aligné : « dès 8 Go de VRAM » vaut pour
  toutes les images.

#### Page Modèles : Ollama de bout en bout

- La page Modèles **honore le backend Ollama** (liste des modèles servis, bascule
  de modèle en un clic) au lieu de proposer un téléchargement GGUF trompeur.

#### Éditeur SRT : couche de fiabilité

- **Indicateurs de doute par segment** (issus de la fiabilité STT et des marqueurs
  d'incertitude), **navigation « douteux suivant »**, repères sur la fresque, et
  **panneau des segments supprimés** par l'anti-hallucination — restaurables en un
  clic. La relecture devient un contrôle ciblé au lieu d'une lecture intégrale.

### Modifié

- **Résumé batché** pour les moteurs STT à worker dédié (MOSS, cohere_tf5) : un
  seul chargement du modèle pour tous les chunks (au lieu d'un par chunk —
  rédhibitoire sur les réunions longues) ; horodatages absolus conservés.
- **Le résumé démarre à l'upload par défaut** (`workflow.summary_autostart`) : le
  compte-rendu est souvent prêt avant la fin de la relecture.
- **Runtimes STT servis** mis à niveau et requalifiés en réel : audio.cpp
  release-0.5.1 (gestionnaire de modèles v2, paquet GGUF Qwen3-ASR) et
  parakeet.cpp v0.5.0.
- **Visibilité de file d'attente** revue sur les topologies hors all-in-one
  (frontale/nœud) : les estimations tiennent compte de la charge réelle du nœud.
- **Benchmark STT** : addendum long-format (réunion réelle de 99 minutes) —
  plafond une-passe MOSS mesuré (18 min 45), kroko intégral en 223 s CPU, duo
  cohere+pyannote 7× plus rapide que la une-passe à qualité supérieure ;
  cohere_tf5 scoré et écarté.

### Corrigé

- Palier 8 Go : LFM2.5-2.6B écarté après lecture réelle des livrables (corruption
  de la correction, contresens du résumé) — remplacé par Qwen3.5-4B Q5_K_M.
- Mode express : un PostgreSQL installé mais **arrêté** faisait échouer l'install en
  plein bootstrap du rôle — l'express sonde désormais le serveur (`pg_isready`) et
  replie sur SQLite avec un message explicite (trouvé au premier passage réel du
  parcours, en distro vierge).

## [0.4.1] — 2026-08-05

Le portail sait se mettre à jour lui-même, et les hallucinations STT certaines
disparaissent des livrables.

### Ajouté

#### Mise à niveau depuis la page Maintenance

- **Détection de version** : la page Maintenance peut vérifier si une version plus
  récente existe (GitHub Releases). **Opt-in strict** : aucun appel réseau tant que
  l'exploitant ne l'a pas demandé ; résultat mis en cache 24 h.
- **Mise à niveau en deux clics** : sur une installation systemd, la page propose la
  montée vers le **tag vérifié** (et lui seul — un POST forgé ne peut pas faire déployer
  une référence arbitraire). Le service se remet à jour via une unité systemd oneshot
  (sauvegarde de repli déposée dans le répertoire des sauvegardes, journal de
  progression, reconnexion automatique de la page pendant le redémarrage).

#### Anti-hallucination : les certaines disparaissent, les douteuses sont montrées

- **Catalogue de signatures par moteur** (`transcria/data/hallucination_signatures.yaml`) :
  les phrases apprises que chaque moteur « entend » sur le silence ou la musique —
  crédits de sous-titrage whisper (dont « Sous-titres par <nom> »), formules de politesse
  voxtral (« Je ne sais pas. »), tics cohere — constatées sur corpus réel (campagne de
  minage : consensus inter-moteurs + bobines de non-parole).
- **Suppression à double preuve** : un segment n'est supprimé que si une signature
  `delete` correspond **et** que l'acoustique corrobore (probabilité de non-parole
  élevée ou recouvrement majoritaire avec une zone silence/musique). Toujours tracée
  (`metadata/removed_hallucinations.json` + rapport qualité), jamais silencieuse,
  désactivable (`workflow.segment_reliability.delete_confirmed_hallucinations`).
- **Les hints de fiabilité atteignent enfin la correction** : le contexte est reprojeté
  juste avant l'appel LLM (il pouvait être périmé) et le prompt exige le marquage
  `[INCERTAIN]` des segments à hint fort — sans jamais corriger ni supprimer sur leur foi.
- **Outil de consensus multi-STT** (`scripts/bench/stt_consensus.py`) : même audio dans
  N moteurs → zones de parole sûre vs zones à hallucination ; appendice « qualité ×
  temps » ajouté au rapport de bench.

### Corrigé

- **Audio sans parole** (bruit, musique, silence) : échec clair en quelques secondes à
  l'étape concernée — « Aucune parole détectée » — au lieu d'envoyer un transcript vide
  à la LLM (résumé, transcription et correction court-circuitent chacun).
- **Rapport de correction de repli** : si l'agent LLM ne rend pas `correction_report.md`
  (rare et non déterministe), un rapport factuel par diff est généré — l'utilisateur a
  toujours un artefact, et l'occurrence est journalisée.
- **Le backend STT des métadonnées dit la vérité** : un backend servi non configuré
  repliait silencieusement sur cohere en gardant le nom demandé dans les métadonnées ;
  l'identité réelle du moteur construit fait désormais foi (métadonnées, gate E2E,
  catalogue par moteur).
- **Le repli granite→cohere sur audio dégradé** se journalise en WARNING (il était en
  INFO, invisible dans un bench) et le gate E2E vérifie le backend effectif.
- **Fausse alerte « canonique altéré »** : la reprojection du contexte s'exécutait après
  la capture des empreintes de surveillance du workspace agent — chaque job accusait
  l'agent à tort. Les écritures de préparation précèdent désormais le workspace.

## [0.4.0] — 2026-08-02

Les réunions arrivent toutes seules — **sans ouvrir un port entrant**.

### Ajouté

#### Connecteurs de réunion — quatre plateformes, validées en réel

TranscrIA sait désormais récupérer une réunion sans que personne n'exporte de fichier. La
propriété qui décide de tout : **les quatre voies validées fonctionnent en connexion
SORTANTE**. Aucune exception de pare-feu à négocier, aucun reverse-proxy à exposer, aucune
URL publique à faire valider — le service informatique n'a rien à ouvrir.

| Plateforme | Voie | Ce qui se passe |
|---|---|---|
| **Jitsi** | bot navigateur | le bot rejoint la salle, se nomme « fonction — initiateur », capte l'audio |
| **Visio (La Suite numérique)** | client LiveKit **natif** | pas de navigateur : on parle le protocole de l'instance |
| **Zoom** | **SDK officiel** | pas de scraping — le SDK Meeting, avec son état de salle d'attente |
| **Google Meet** | **pull** Pub/Sub | aucun bot dans la réunion : l'enregistrement est récupéré après coup, depuis l'agenda jusqu'au compte rendu |

Trois d'entre elles rejoignent la réunion et sont **visibles des participants** — c'est un
choix, pas une limite : un enregistrement furtif n'est pas défendable. Meet, lui, n'envoie
personne : il lit l'enregistrement que la plateforme a produit.

**Ce qui les rend utilisables au quotidien :** planification depuis l'interface (« le bot
rejoint telle réunion à telle heure »), identités de plateforme saisies par l'admin et
remises au seul exécutant qui réclame la session, code de salle protégée chiffré au repos,
états relayés sur la carte du job (« salle d'attente », « en réunion »), annulation à chaud,
et un **kit d'installation** pour poser un exécutant sur une autre machine.

**Zoom RTMS et Microsoft Teams sont livrés `implemented`, pas `validated`** — la distinction
est portée par le catalogue et visible dans l'interface. Leur logique est écrite et testée en
intégration continue ; leur branchement réseau n'a pas été confirmé, faute de locataire
Microsoft 365 et de crédits Zoom Developer Pack. Ce sont aussi les deux seuls qui **exigent
un point d'entrée HTTPS public** : les activer change la posture de déploiement, et le
diagnostic le refuse désormais sans TLS (voir Sécurité).

#### Réunions — la qualité de ce qui est capté

- **Pistes séparées** (vague 5) : le bot conserve l'audio de CHAQUE participant sur disque
  (timeline commune, RAM constante), et le pipeline transcrit **piste par piste** avant de
  fusionner par horodatage. Les mots des **chevauchements existent**, chacun sous son nom —
  là où un mixage les perd définitivement. Les pistes « salle » sont sous-diarisées
  (`PISTE_<pid>_S1`…) : une salle cesse d'être un locuteur unique. Sans pistes, comportement
  d'avant à l'octet près.
- **Suivi en direct** : pendant la réunion, la page du job affiche les tours de parole au fil
  de l'eau, marqués **provisoires**. La transcription de référence reste celle du pipeline
  (ADR-001 D5) — le direct informe, il ne fait pas foi.
- **Salle protégée et instance à compte** : code de réunion chiffré au repos et déchiffré au
  seul claim de l'exécutant ; compte d'instance Jitsi auto-hébergée par l'environnement, zéro
  saisie utilisateur quand il ne sert pas.
- **Éditeur SRT** : les identifiants de locuteur issus des pistes (noms avec espaces) sont
  reconnus partout — jamais de locuteur fantôme né d'une phrase à deux-points.

### Sécurité

> **CHANGEMENT CASSANT pour le service d'inférence.** Il refuse désormais de démarrer sans
> posture d'authentification explicite. Si vous le faites tourner (topologies « frontale +
> nœud GPU » ou nœud de ressources), assurez-vous que `TRANSCRIA_INFERENCE_API_KEY` est
> réellement posée, ou déclarez `inference.auth.allow_unauthenticated: true` pour un usage
> de développement en loopback. Le portail tout-en-un n'est pas concerné.

- **Le service d'inférence n'échoue plus OUVERT** (passe sécurité S1.1,
  `docs/archive/PASSE_SECURITE_2026-08.md`). Deux défauts fail-open sont inversés :
  - la garde de clé API était un **no-op** quand aucune clé n'était configurée. Comme la
    clé se lit d'abord dans une variable d'environnement, une variable disparue au
    déploiement transformait *silencieusement* un service authentifié en service ouvert —
    sur un port qui écoute en `0.0.0.0:8002`. La posture est maintenant décidée au
    démarrage : déclarer `api_key_env` sans poser la variable **refuse le démarrage**, y
    compris si le mode ouvert est demandé par ailleurs (la configuration se contredit) ;
  - le transport `file_ref` autorisait **n'importe quel chemin** quand
    `inference.allowed_audio_roots` était vide — or c'est le transport par défaut et cette
    clé n'avait ni valeur par défaut ni exemple. Sans allowlist, la borne est désormais
    déduite de `storage.jobs_dir`, là où vit l'audio légitime. Un chemin hors racine
    répond **403 avant 404** : sinon le service devient un oracle d'existence de fichiers.
- **Kit « exécutant distant » : URL du portail validée puis échappée** (S1.2). Elle était
  interpolée telle quelle dans le script bash, avec pour seule validation un préfixe
  `http(s)` — alors que ce script est exécuté **en root sur une autre machine**, par
  quelqu'un qui n'est pas forcément l'admin du portail. Validation de forme stricte
  (schéma, hôte, pas de userinfo ni de caractère de contrôle) **et** `shlex.quote` à
  l'injection : deux défenses indépendantes, 19 tests négatifs.
- **Séparation lecture / écriture sur les jobs** (S1.5) : un compte `VIEWER`, dont la seule
  permission est `DOWNLOAD_EXPORTS`, pouvait **réécrire le sous-titrage** d'un job qui ne lui
  appartient pas dès qu'il partageait un groupe avec le propriétaire. `can_edit_job` exige
  désormais `EDIT_SHARED_JOBS` (ADMIN / MANAGER / OPERATOR) ; 27 routes mutantes basculées.
- **Amorçage sans secret publié** (S1.4) : `config.example.yaml` livrait
  `first_admin_password: "CHANGE-ME"` et le compte était réellement créé avec. TranscrIA
  **génère** maintenant un mot de passe aléatoire, affiché **une seule fois** au premier
  démarrage. `first_admin_password` vide devient la valeur normale.
- **Scripts exécutés en root : racine allowlistée** (S1.6). Trois valeurs de configuration
  désignent un fichier lancé avec `bash` ; `/admin/config` propose un mode YAML brut, donc un
  administrateur applicatif pouvait faire exécuter n'importe quel fichier.
  **Deux durcissements successifs, après relectures externes :**
  - les racines autorisées viennent de la variable d'environnement `TRANSCRIA_SCRIPT_ROOTS`
    (unité systemd) et **non plus de la configuration** — une allowlist que l'acteur visé
    règle lui-même ne contraint personne. `<dépôt>/scripts` reste toujours autorisée ;
  - un script situé dans une zone où l'**application écrit** (`workflow.prompts_dir`,
    `storage.jobs_dir`) est refusé. Sans cela, il suffisait de pointer le répertoire des
    prompts sur `<dépôt>/scripts`, d'y enregistrer un prompt au contenu libre, puis de le
    désigner comme script.
- **Transport rattaché à l'exposition réelle** (S2.1) : un connecteur exigeant un point
  d'entrée HTTPS **public** (Zoom RTMS, Teams) configuré sans TLS fait désormais **échouer**
  le doctor, au lieu d'un simple avertissement. Détection par `path: webhook` dans le
  catalogue — tout connecteur futur est couvert sans modification.
- **Requêtes sortantes bornées** (S2.2) : le bot Visio interroge l'hôte lu dans le lien de
  réunion fourni par un utilisateur. La garde refuse la boucle locale, l'adresse « toutes
  interfaces » et le lien-local (métadonnées cloud), **décide sur l'adresse résolue** (les
  notations `2130706433`, `0x7f000001`, `127.1` la contournaient) et ne suit plus les
  redirections. Allowlist optionnelle `VISIO_ALLOWED_HOSTS` — **le seul mécanisme qui sache
  quels hôtes sont les vôtres**, un réseau local pouvant être en adressage public.
- **Sondes et exports** (S3) : `/health` et `/ready` ne divulguent plus l'URI de connexion à
  la base (réservée aux **administrateurs**) ; les exports CSV neutralisent les formules
  (`=`, `+`, `-`, `@` — le titre d'un job est une valeur d'utilisateur) ; les archives
  DOCX/PPTX ont un budget de décompression ; les uploads sont écrits par blocs au lieu d'être
  chargés en mémoire (jusqu'à 1 Gio auparavant).
- **Révocation de session épinglée par des tests** (S1.3). La protection existait, mais
  reposait entièrement sur un détail de `flask_login` (`UserMixin.is_authenticated`
  délègue à `is_active`). Elle est maintenant écrite dans le projet et testée.

### Interne — passe qualité

Invisible à l'usage, décisive pour la suite : ces corrections ont été trouvées **par des
tests écrits avant elles**, et plusieurs ont révélé des défauts que personne n'avait vus.

- **Un défaut de configuration divergeait selon le chemin d'appel** (`gpu.pyannote_vram_mb`
  valait 2 000 ici et 3 000 là) : une réservation VRAM faussée ne se voit qu'à saturation.
  Source unique désormais, et le test balayant l'arbre a trouvé un **second cas** non
  repéré — le registre de PID posé à la racine du répertoire courant, où deux processus
  pouvaient se croire seuls sur le GPU.
- **Le parcours navigateur ignorait ses propres erreurs** : il collectait les erreurs
  JavaScript, les affichait, et les excluait du verdict. Un test qui coûte son temps
  d'exécution sans mériter sa confiance.
- **Une fuite de capacité de la file** : une entrée bloquée en « en cours » pour un job
  terminé retirait **définitivement** une place d'exécution, en silence — trois
  terminaisons anormales paralysaient une file de quatre.
- **Une seule porte pour les transitions d'état** des jobs, et le pipeline renvoie
  désormais une **issue typée** de bout en bout : une faute de clé ne peut plus changer
  silencieusement le comportement de reprise.
- Socle de test JavaScript (ESLint + Vitest), paliers `ruff` triés un par un (14 `zip()`
  qui tronquaient en silence), signatures obligatoires sur `auth`, `ingestion` et `queue`,
  et couverture élargie au service connecteur — le seuil portait sur un périmètre plus
  favorable qu'annoncé.

### Corrigé

- **Cœur GPU/VRAM** (audit + tests métal) : préflight de l'arbitrage LLM mesuré et
  générique (X cartes, VRAM hétérogène), escalade « owner » configurable (arrêt de ce
  qui est sur le chemin, moteurs relancés à la demande), correction d'un interblocage
  potentiel (release sous verrou d'allocation), refus lisibles.
- La phase diarisation d'un profil qualité n'écrase plus les tours issus du manifeste
  de réunion (la segmentation exacte des pistes est préservée).

## [0.3.9.1] — 2026-07-21

Durcissement de sécurité (tout **opt-in**, défaut inchangé) et correctif de
premier démarrage. Aucune migration de base, aucun changement de comportement
par défaut.

### Ajouté

- **Durcissement HTTP(S)** (`security.*`, section « Durcissement HTTP(S) » de
  l'interface) : `behind_tls_proxy` (ProxyFix schéma seul — l'IP reste l'adresse
  socket, jamais `X-Forwarded-For`), `session_cookie_secure`, `hsts_enabled` /
  `hsts_max_age_days` (HSTS sur réponse HTTPS réelle).
- **Protections CSRF** : `csrf_origin_check` (refus des POST cookie d'origine
  croisée, en plus de SameSite) et `csrf_tokens` (jeton synchroniseur par requête
  mutante, injecté automatiquement dans les formulaires et les appels de
  l'interface ; l'API par jeton Bearer reste exemptée).
- **Content-Security-Policy** (`security.csp` : `off` | `report-only` | `enforce`) :
  `script-src` STRICT (`'self'` + nonce par requête, sans `'unsafe-inline'`) rendu
  possible par la migration de tous les gestionnaires d'événements inline vers une
  délégation ; verrouille cadres, objets, base et formulaires. Déployer d'abord en
  `report-only`.
- Préflight `doctor` : contrôle « Transport HTTP(S) » (avertit si un backend d'auth
  fédéré tourne sans cookie sécurisé ni proxy TLS).

### Corrigé

- **Premier démarrage concurrent** : au tout premier boot sur une base vierge,
  plusieurs workers gunicorn pouvaient créer l'admin en parallèle → violation
  d'unicité → le service refusait de démarrer (au redémarrage, l'admin existant
  faisait passer). `ensure_admin` est désormais idempotent (absorbe la course).

## [0.3.9] — 2026-07-20

Identité d'entreprise. TranscrIA peut désormais déléguer l'authentification à un
fournisseur d'identité d'entreprise. Fonctionnalité **opt-in** : le backend
`local` reste le défaut, aucune installation existante ne change de
comportement, et un accès local de secours reste toujours disponible.

### Ajouté

- **Authentification unique OIDC** (Keycloak, Entra ID, Authentik…) : Authorization
  Code + PKCE, validation `iss`/`aud`/`exp`/`nonce`, aucun refresh token stocké.
- **Proxy d'authentification de confiance** (Authelia, oauth2-proxy, Pomerium) :
  en-têtes `Remote-User`/`Remote-Groups` crus uniquement depuis l'adresse socket
  du proxy déclaré — jamais `X-Forwarded-For`.
- **LDAP / Active Directory en direct** : modes compte de service + recherche ou
  bind direct, LDAPS/StartTLS obligatoire avec vérification du certificat, filtres
  protégés contre l'injection, codes de résultat AD (52e/533/701/775…) remontés à
  l'audit, résolution des groupes imbriqués.
- **Jetons d'API personnels** (`tia_…`) : `Authorization: Bearer` sur les routes du
  contrat scriptable, seul le SHA-256 du secret est stocké, révocables et
  expirables, depuis une page « Mon compte ».
- **Provisionnement à la volée (JIT)** commun aux connecteurs fédérés : mapping
  groupes→rôles (premier match, `default: deny|viewer`), rôle recalculé à chaque
  connexion, veto de désactivation locale.
- **Configuration depuis l'interface d'administration** (section « Identité
  d'entreprise »), diagnostics `doctor` par backend, guides d'installation
  (Keycloak devant AD, Entra ID, Authelia/oauth2-proxy, LDAP/AD).
- **Audit complet** de tous les chemins d'authentification (connexion, déconnexion,
  provisionnement fédéré, cycle de vie et usage échoué des jetons) — famille `auth`
  pour la rétention PSSI/DPO, jamais de mot de passe/secret/email journalisé.

### Sécurité

- Anti-bourrinage durci : la clé repose sur l'adresse socket (`request.remote_addr`),
  jamais `X-Forwarded-For` (revue de sécurité adversariale du chantier).
- LDAPS/StartTLS avec certificat vérifié (chaîne + nom d'hôte) ; canal en clair
  refusé au boot sauf `allow_plaintext` explicite ; mot de passe vide refusé avant
  tout bind (anti bind non authentifié).

### Migration

Deux migrations Alembic **additives** : colonnes d'identité sur `users`
(`identity_source`, `external_subject`, `last_identity_sync`) et table
`api_tokens`. Appliquées automatiquement au redémarrage du service (ou via le
service one-shot `migrate` en Docker) ; manuellement : `venv/bin/alembic upgrade
head`. Nouvelles dépendances runtime `authlib` (BSD) et `ldap3` (LGPL-3.0,
optionnelle, chargée seulement en backend `ldap`).

## [0.3.8.1] — 2026-07-19

Micro-correctif né de l'usage réel de la 0.3.8 (chaque point vécu, corrigé et
prouvé sur les jobs mêmes qui l'ont révélé). Aucune migration, aucun défaut de
comportement modifié.

### Corrigé

- **Double résumé** : un résumé fait et frais est RESSERVI par l'étape wizard
  (18 ms mesurées au lieu d'une passe LLM complète) ; `{"force": true}`
  régénère sciemment. Côté interface, l'autostart devient transparent :
  libellé « lancé automatiquement », rechargement à la fin, bouton neutralisé
  pendant le run.
- **Calibration VRAM protégée** : l'auto-recalibrage ne peut plus inventer un
  placement mono-GPU (une mesure partielle écrasait une calibration bi-GPU
  réelle — admission faussée ×3) ; toute persistance est journalisée en
  WARNING. Le quickstart Docker ne réécrit plus `llm_vram_mb` d'une config
  EXISTANTE.
- Filtre non-latin : blocs devanagari + thaï couverts (dérive vécue).

### Ajouté

- **Reclaim des moteurs STT servis** : quand la LLM manque de VRAM parce qu'un
  moteur servi inactif occupe un GPU de son placement, les 5 phases LLM
  l'arrêtent et retentent (miroir du reclaim existant ; le moteur se relance à
  la demande) — rend viable la cohabitation grosse LLM + moteur servi sur
  machines serrées.
- **Noms de locuteurs dans le DOCX** : la synthèse et les blocs PV
  (décisions/actions/blocages) substituent au RENDU les jetons `SPEAKER_XX`
  par les noms validés — effectif aussi pour les jobs existants en
  re-téléchargeant le document.
- Dossier complet de la campagne prompts/backend (§2.4) : verdicts mesurés sur
  8 réunions réelles — prod et cohere confirmés, conditions de réouverture
  documentées (`configs/prompts/experimental/PROTOCOLE_ET_RESULTATS.md`).

## [0.3.8] — 2026-07-18

Version **vitesse & expérience opérateur**, entièrement mesurée sur réunions réelles
(45 min à 3 h 50). **Aucune migration de base de données.** Tous les nouveaux
comportements sont **opt-in** : les défauts reproduisent 0.3.7, sauf deux défauts
durcis par la mesure (voir « Modifié »).

### Ajouté

- **Multi-instance STT servie** (piste §2.9) : le serveur audio.cpp sérialisant
  l'inférence (mesuré), le débit vient d'un **pool d'instances** —
  `inference.stt.backends.<nom>.extra_urls` (client : affinité par worker, bascule
  sur instances vivantes) + `resource_node.engines[].backend` (« assurer X »
  démarre toutes les instances, all-in-one et nœud GPU). Gains mesurés :
  réunion de 2 h 313 s → 171 s (×3 instances), 3 h 50 575 s → 361 s ; **2 instances
  sur la même carte battent le bi-GPU** — les mono-GPU en profitent aussi.
- **Page admin `/admin/hardware`** (« Préconisations matériel », FR/EN) : scan des
  GPU réels vs config — plan multi-instance STT applicable **en un clic** (écriture
  ruamel ciblée, auditée), cartes consultatives palier LLM et concurrency. Pendant
  CLI : `scripts/plan_stt_instances.py plan [--apply]` ; check doctor
  `check_stt_instances_vram`. Pour l'utilisateur qui améliore son PC après l'install.
- **Profil `srt_moss`** (7e, opt-in via `moss.enabled`) : SRT + locuteurs en UNE
  passe GPU, zéro étape wizard. Gardé par la mesure : enveloppe
  `moss.single_pass_max_s` (défaut 600 s — au-delà, troncature silencieuse mesurée),
  alerte qualité « trou anormal » (relais du marqueur MOSS) et « fin tronquée ».
- **Résumé auto-démarré à l'upload** (`workflow.summary_autostart.enabled`,
  défaut false) : l'analyse et la synthèse s'enchaînent dès le dépôt du fichier —
  zéro clic, l'attente du wizard disparaît.
- **Fraîcheur des exports** : bannière « synthèse périmée » après édition du SRT
  (levée par l'affinage), mention dans le DOCX, ZIP local jamais servi plus vieux
  que ses artefacts ; **DOCX verbatim à la demande** pour les profils SRT.
- **Garde anti-dérive non-latine** (`workflow.transcription_cleanup.
  non_latin_short_max_s`, défaut 0 = off) : filtre les interjections
  mono-caractère CJK des micro-segments (26/26 attrapées, 0 faux positif sur
  réunion réelle de 62 min) — le prérequis à qwen3asr en backend principal est levé.
- **`reset-admin-password`** (CLI de maintenance) : réinitialisation hors UI,
  auditée, par le chemin officiel UserStore.
- Vitesse pipeline (lots 1-2, opt-in) : backend STT dédié du résumé
  (`models.summary_stt_backend`, ex. qwen3asr servi), LLM d'arbitrage gardée
  chaude entre jobs (`keep_warm`), pré-lancement à l'analyse, WAV canonique 16 k
  partagé, attente VRAM bornée, préflight audio réutilisé, purge planifiée.

### Modifié

- `moss.moss_site` : défaut `./runtimes/moss_site` (persistant) au lieu de
  `/tmp/...` — un site sous /tmp disparaissait au reboot (avertissement de
  validation ajouté ; les configs existantes gardent leur valeur).
- `opencode_first_contact_grace_s` : défaut 45 → **120 s** — le boot opencode
  nominal mesuré est de 12-17 s sur machine rapide ; 45 s provoquait des kills
  en boucle sur machines lentes ou sous pression IO (le vrai deadlock « port LLM
  fermé » est bloqué en amont par la pré-garde TCP).
- Image Docker `:bundled` : poids **Qwen3-ASR-1.7B bakés** au chemin du lanceur
  (backend servi prêt au premier run) ; site MOSS symlinké hors /tmp.

### Corrigé

- Le rapport qualité light relaie désormais les marqueurs d'omission du backend
  (aucun faux positif sur les autres moteurs) ; régression d'état `analyze`
  (un job analysé ne peut plus revenir en arrière) ; bannière synthèse périmée
  affichée aussi pour les profils SRT.

## [0.3.7] — 2026-07-16

Version **qualité & durcissement**. Le chantier de refactorisation qualité
(`docs/archive/REFACTORING_QUALITE.md`) est livré **en intégralité — 15 vagues** : le code est
réorganisé en couches gardées par la CI, et la campagne a débusqué puis corrigé des
**bugs réels** de concurrence et de déploiement. **Aucune migration de base de données,
aucune nouvelle dépendance Python, aucun changement de clé de configuration** — un
`config.yaml` existant reste valide tel quel.

### Fixed
- **Jobs simultanés : la LLM d'arbitrage n'est plus tuée sous le pied d'un job
  concurrent.** Un job finissant son pipeline arrêtait la LLM sans vérifier le verrou —
  si un autre job la LANÇAIT pour sa correction au même moment (SIGTERM en plein
  chargement), ce job échouait « LLM d'arbitrage non disponible ». L'arrêt de fin de
  pipeline prend désormais le verrou LLM (sinon il saute son tour). Débusqué et validé
  par la campagne de charge (rafale de 3 jobs : 2/3 → **3/3**).
- **Image Docker `resource-node` : les runtimes STT servis étaient introuvables au
  runtime** — `TRANSCRIA_RUNTIMES_DIR` était posé dans l'étage de BUILD (un `ENV`
  d'étage ne se propage pas à l'image finale). Débusqué par la nouvelle garde de
  synchronisation Docker à sa première exécution.
- **`installer.cli audiocpp --with-model` échouait après un build CUDA réussi** (#7) —
  chemin du venv outils résolu relativement au mauvais répertoire ; tous les chemins du
  runtime sont désormais absolus (parakeetcpp durci par symétrie).
- **Sonde GPU : deux visions divergentes de la même carte.** `VRAMManager` plantait sur
  un `RuntimeError` CUDA là où `GPUAllocator` tolérait tout ; la sonde unique
  (`gpu/inventory.py`) est tolérante PAR CARTE (une carte illisible est ignorée, les
  saines restent).
- **Kill patterns : l'allocateur pouvait tuer le démon Ollama** que le manager
  protégeait — protection `NEVER_KILL` unifiée (`gpu/kill_patterns.py`).

### Added
- **Référence d'API générée** : `docs/API_REFERENCE.md` (129 routes, auth, description),
  produite de `app.url_map` et **gardée en CI** — la dérive de doc d'API meurt à la
  source. Les routes du parcours scriptable upload → process → status → download sont
  marquées ⭐ (`__api_stable__`) : c'est le **contrat** des auto-hébergeurs, le reste est
  interne.
- **Gardes de synchronisation Docker en CI** (`tests/test_docker_sync.py`, sans Docker) :
  SHAs épinglés des runtimes == constantes Python, blocs de build identiques entre les
  3 images GPU, répertoires lourds couverts par `.dockerignore`.
- **`scripts/release_bundled.sh`** : le rituel de release de l'image `:bundled` scripté —
  gardes préalables, build (`:bundled` + `:vX.Y.Z-bundled`), **vérification bloquante du
  contenu dans le conteneur** (version, commits des runtimes, site MOSS, poids bakés),
  push GHCR sur `--push` explicite.
- **Marqueur `gpu_real`** : suite smoke sur GPU RÉEL (`tests/test_gpu_real_smoke.py`,
  hors CI) — allocateur vs nvidia-smi, kill de port réel, superviseur STT réel, snapshot
  identique entre les deux classes GPU.

### Changed
- **Chantier qualité 15/15** (A0→A3, B0→B3, C1→C8) : god-modules découpés (runner
  2 303 → 346 l., pipeline 1 348 → 385 l., opencode_runner 1 543 → 812 l.) ; registre
  unique des moteurs STT ; vues typées de la config ; composition d'app explicite
  (`create_app(config, start_background_services=False)`) ; imports différés 535 → **39
  tous justifiés** ; **zéro module `install_*.py` à la racine** — `installer.cli` est le
  SEUL point d'entrée Python d'`install.sh` ; sonde GPU et kill patterns uniques ;
  `mypy check_untyped_defs` en gate ; couverture 80,6 → **83,6 %** (+487 tests, dont le
  test « étoile polaire » : pipeline complet + reprise sans Flask/PG/GPU en < 1 s).
  **Tout est verrouillé par cliquet CI** (cycles — y compris via les `__init__` de
  paquets —, imports différés, fan-out, fonctions géantes, routes sans docstring) :
  rien ne peut se re-dégrader silencieusement.
- **Documentation révisée contre le code** (contrôles exécutables : 482/482 clés de
  config, 19/19 tables, chemins/liens/symboles) ; 4 documents historiques archivés dans
  `docs/archive/` ; `AGENTS.md` réaligné (arborescence complète, gates réels,
  conventions de test).

## [0.3.6] — 2026-07-12

Version **runtimes STT servis**. audio.cpp et parakeet.cpp deviennent des **moteurs de
première classe**, gérés avec la même discipline de cycle de vie que la LLM d'arbitrage
locale : builds épinglés par l'installeur, **démarrage à la demande avant les jobs** dans
les deux topologies (all-in-one et nœud GPU — vérifié E2E moteur éteint), santé par moteur,
admission VRAM, repli natif configurable. Qualifiés sur le benchmark de réunions réelles.
**Aucune migration de base de données, aucune nouvelle dépendance Python** — les runtimes
sont opt-in (une commande d'installeur chacun) et les images Docker GPU embarquent
désormais leurs binaires épinglés (`/opt/runtimes`).

### Added
- **Runtimes STT servis de première classe : audio.cpp (`qwen3asr`) et parakeet.cpp
  (`nemotron`).** TranscrIA gère leur cycle de vie comme celui de llama-server : builds
  ÉPINGLÉS par l'installeur (`installer.cli audiocpp --with-model` / `parakeetcpp`,
  idempotents, arch CUDA `native`), lanceurs `scripts/launch_stt_{qwen3asr,nemotron}.sh`,
  **démarrage automatique au pré-vol des jobs** (all-in-one : URL loopback + moteur déclaré
  dans `resource_node.engines` ⇒ le gate lance le moteur en process — vérifié E2E moteur
  éteint ; split : `/engines/ensure` inchangé), santé configurable par moteur
  (`health_path`/`health_mode` — parakeet-server n'a pas de `/v1/models` mais un `/health`),
  admission VRAM par le planner existant, arrêt par `stop_stt.sh`. Modèles via la page
  « Modèles » (Qwen3-ASR-1.7B délégué au model_manager d'audio.cpp ; GGUF Nemotron en
  téléchargement direct). Repli NATIF configurable (`fallback_backend`) — un backend servi
  sans repli échoue explicitement, jamais de chargement Cohere implicite. Qualifiés sur le
  benchmark réel : qwen3asr **0,421 WER (2ᵉ du banc)**, nemotron **0,492 à ~2 s/fenêtre**.
  Doc : `docs/EXTERNAL_STT_RUNTIMES.md` (réécrite — fini le squat de la clé whisper).
- **`install.sh --with-stt-runtimes`** : provisionne les deux runtimes en fin
  d'installation (opt-in, non bloquant en cas d'échec de build).
- **Images Docker GPU** : étage `stt-runtimes-builder` épinglé dans
  `Dockerfile.{resource-node,allinone-gpu,allinone-bundled}` — binaires bakés sous
  `/opt/runtimes` (`TRANSCRIA_RUNTIMES_DIR`), modèles en volume, licences tracées
  (`THIRD_PARTY_NOTICES.md` : audio.cpp Apache-2.0, parakeet.cpp MIT).
- **Doctor** : nouveau check « Runtimes STT servis » — moteur `qwen3asr`/`nemotron`
  déclaré sans binaire provisionné (ou commit périmé) ⇒ WARN avec la commande de
  reprise ; couvert en all-in-one/scheduler et sur le profil resource-node.

### Fixed
- **Schéma de config** : `models.stt_backend`/`stt_secondary` acceptent un backend
  SERVI (nom arbitraire) dès lors qu'il est routé (`inference.stt.backends.<nom>.url`) —
  la validation le rejetait alors que la factory le routait correctement.
- **Réservation VRAM fantôme** : `get_backend_vram_mb` retourne 0 pour tout backend
  routé distant (l'ancien défaut réservait 6 Go « cohere » pour un moteur servi hors
  process).

## [0.3.5] — 2026-07-12

Version **nouveaux moteurs & éditeur plus malin**. Deux backends STT rejoignent le catalogue
après qualification sur le corpus de réunions réelles : **Kroko-ASR**, le premier backend
**100 % CPU** (aucun GPU requis, au niveau des moteurs GPU sur nos mesures), et
**MOSS-Transcribe-Diarize**, la seule LLM audio unifiée du banc qui tient les réunions
réelles — transcription + locuteurs + timestamps **en une passe** (meilleur WER texte
mesuré). Côté utilisateur, l'éditeur SRT propose désormais, après corrections, de
**resynchroniser la synthèse** par une passe LLM au choix — jamais automatique, toujours
versionnée. **Aucune migration de base de données** ; une nouvelle dépendance Python
(`sherpa-onnx`) est installée par `pip install -r requirements.txt`.

### Added
- **Éditeur SRT → DOCX au choix : rapide ou synthèse resynchronisée.** Après « Enregistrer
  une version », si du contenu a changé (segments édités, locuteurs renommés/ajoutés),
  l'éditeur propose deux chemins : **DOCX rapide** (immédiat — le verbatim et les stats
  suivent déjà le SRT) ou **« Mettre à jour la synthèse »** : une passe LLM (jamais
  automatique) resynchronise résumé/décisions/données structurées avec le verbatim corrigé,
  en ne touchant QUE ce que le transcript contredit. La passe emprunte la phase d'affinage
  existante : versionnée (snapshot avant écriture), restaurable depuis le chat, garde-fous
  déterministes. La sauvegarde reconstruit aussi le package ZIP (best-effort) — il ne sert
  plus un DOCX antérieur aux corrections. Interface FR/EN.
- **Backend STT expérimental MOSS-Transcribe-Diarize (`moss`)** — OpenMOSS 0,9B, Apache-2.0 :
  transcription + **étiquettes locuteur + timestamps fins en une seule passe**, meilleur WER
  texte de notre banc de réunions réelles (0,41 — cf. `docs/STT_BENCHMARK_REAL_MEETINGS.md`),
  seule LLM audio unifiée qui tient les fenêtres de 5 min sans boucler. Désactivé par défaut
  (`models.stt_backend=moss` pour l'essayer). Exige Transformers 5.x → worker subprocess sur
  site isolé `moss.moss_site` (même patron que `cohere_tf5`, venv projet intact) ; voie
  batchée `transcribe_prechunked` (modèle chargé une fois pour tous les tours pyannote).
  **Garde d'omission silencieuse** : son seul vice mesuré (saut de ~22 s de parole, invisible
  au WER) est détecté par trou inter-segments (`moss.gap_alert_s`) et SIGNALÉ
  (`transcription_gap_before_s` + métadonnées) — jamais corrigé automatiquement.
  Téléchargeable depuis la page « Modèles » (snapshot ~2,5 Go, non-gated).
- **Backend STT Kroko-ASR (`kroko`) — le premier backend 100 % CPU** : modèles Zipformer2
  streaming **par langue** de Banafo (community CC-BY-SA, ~155 Mo/langue, 10 langues dont
  FR/EN) exécutés par `sherpa-onnx`. **Aucun GPU requis, aucune réservation VRAM** (garde
  `0 Mo` dans le runner). Sur le corpus de réunions réelles, la variante FR égale les
  meilleurs moteurs GPU du banc (WER 0,43 vs 0,427 pour le leader — cf.
  `docs/STT_BENCHMARK_REAL_MEETINGS.md`), sortie ponctuée et casée, ~30× temps réel sur
  8 threads CPU. La langue du job choisit le modèle ; conteneur `.data` extrait au premier
  chargement ; résolution dossier local → cache HF → téléchargement à la demande (repli de
  variante 128 → 64). Téléchargeable depuis la page « Modèles » (snapshot ~3,2 Go, les
  10 langues) ou `hf download Banafo/Kroko-ASR`. Nouvelle dépendance `sherpa-onnx`
  (wheel autonome ~20 Mo, installée par `pip install -r requirements.txt`). Utilisable
  aussi comme secondaire multi-STT à coût VRAM nul
  (`workflow.multi_stt.secondary_backend: kroko`).
- **`docs/EXTERNAL_STT_RUNTIMES.md`** : recette de branchement des runtimes STT C++
  externes ([audio.cpp](https://github.com/0xShug0/audio.cpp),
  [parakeet.cpp](https://github.com/mudler/parakeet.cpp)) sur l'endpoint distant
  OpenAI-compatible existant — **configuration seule, zéro code** ; qualifiés sur le corpus
  réel avec de très bonnes surprises (section « Bonus round » du benchmark).
- Benchmark réunions réelles enrichi : parakeet.cpp (Nemotron 0,49 — 8/8), Kroko-ASR
  (0,43 sur CPU seul), VibeVoice-ASR (vLLM), et enseignements transverses (le runtime fait
  partie du résultat ; la détection automatique de langue est le jumeau côté modèle du piège
  de la traduction silencieuse).

## [0.3.4] — 2026-07-11

Version **moteurs STT & benchmarks**. Le choix des moteurs de transcription cesse d'être une
affaire d'intuition : les backends sont désormais **benchés sur de vraies réunions françaises**
contre une transcription humaine professionnelle, les résultats sont publiés
(`docs/STT_BENCHMARK_REAL_MEETINGS.md` — corpus privé, métriques agrégées et modes d'échec
anonymisés), et deux nouveautés en découlent : le backend **Voxtral Mini 3B** (Mistral,
Apache-2.0, meilleur WER mesuré) et le **multi-STT ciblé** (retranscription arbitrée des seuls
segments acoustiquement dégradés). **Aucune migration de base de données** ; une nouvelle
dépendance Python (`mistral-common[audio]`) est installée par `pip install -r requirements.txt`.

### Added
- **Multi-STT ciblé (ACTIVÉ par défaut)** — `workflow.multi_stt` : les segments chevauchant les
  fenêtres acoustiquement dégradées du pré-vol sont retranscrits par un second moteur, puis la
  LLM d'arbitrage choisit le candidat le plus plausible (A/B strict — elle ne réécrit jamais, le
  doute conserve le principal). Coût nul sur audio sain (l'étape ne s'insère que si des fenêtres
  `degrade` existent), ~1 min au pire ; **best-effort intégral** : VRAM ou modèle secondaire
  manquants → étape sautée, pipeline intact. Secondaire par défaut : `voxtral` (candidats dans
  la langue de la réunion par construction) — s'il n'est pas présent localement, il est
  téléchargé au premier usage (pré-téléchargeable depuis la page « Modèles »). Audit par job
  dans `metadata/multi_stt.json`. Désactivable : `workflow.multi_stt.enabled: false`.
- **Backend STT Voxtral Mini 3B** (Mistral, Apache-2.0, non-gated — aucun token HF) :
  `models.stt_backend: voxtral`. Langue forcée nativement, ~9,5 Go bf16, téléchargeable depuis
  la page « Modèles » (comme désormais granite et parakeet). Sur le corpus de réunions réelles :
  meilleur WER des quatre backends contre référence humaine (0,427 vs 0,437 whisper, 0,460
  cohere), recommandé pour `workflow.quality_transcription.force_stt_backend`. Cohere reste le
  défaut de production (vitesse, VRAM, maturité).
- **Benchmark STT publié** — `docs/STT_BENCHMARK_REAL_MEETINGS.md` : 8 fenêtres avec vérité
  terrain + 18 fenêtres réelles, 4 moteurs, WER/CER, détecteur de dérive en traduction, juge LLM
  multi-passes, lecture humaine des modes d'échec (hallucination de prénom, acronymes corrompus,
  fabrication multilingue…) et les pièges de benchmarking rencontrés. Lié depuis les READMEs.
- **Biasing lexical Granite** — `granite.lexicon_keywords` : injection du lexique de session
  validé dans le prompt `Keywords:` officiel IBM (miroir des hotwords whisper / du biasing
  Cohere) ; en E2E réel, écrit les termes critiques correctement dans le SRT **brut**.
- **Garde-fou « débit de parole anormal »** — `workflow.segment_reliability` signale
  (`debit_parole_anormal`) les segments longs au débit absurde (ex. 21 s rendues par 4 mots),
  signature de remplissage des backends LLM-STT sur audio quasi muet. Signale, ne supprime jamais.
- **SRT brut dans le paquet** : l'archive ZIP embarque la transcription pré-correction à côté de
  la version corrigée.
- **Vitrine** : page de présentation métier en anglais (`docs/PRESENTATION.en.md` + diagramme),
  badge et lien vers la démo navigateur Hugging Face (pré-vol audio), guide testeurs
  (`docs/TESTERS.md`), GIF d'aperçu compact pour les catalogues.
- **Outillage bench** : `bench_eval.py --runs N` (médiane + étendue — le juge LLM mono-run a une
  variance réelle), colonnes EN% (dérive en traduction) et boucles dans
  `score_reference_bench.py`, matrice STT étendue à voxtral (S25-S30).

### Fixed
- **Granite `chunk_length_s` 300 → 30** : le défaut historique faisait halluciner le modèle sur
  les réunions longues (constat archivé jamais répercuté) ; l'E2E réel avec chunk 30 + lexique
  donne un score qualité supérieur au défaut de production sur l'audio de test.
- **E2E/bench : langue des livrables** — sans langue explicite, le repli sur la locale
  d'interface du propriétaire faisait transcrire les benchs français en mode **traduction
  anglaise** sans avertissement ; le runner E2E épingle désormais toujours la langue.
- **`bench_eval.py`** : reconnaît les IDs de matrice `S`/`V` (seuls `001`/`E01` passaient) ;
  son prompt, archivé par erreur, est restauré dans `prompts/`.

## [0.3.3] — 2026-07-09

Version de **finitions bilingues**. La 0.3.2 a rendu le produit bilingue de bout en bout ;
la 0.3.3 corrige les dernières poches de français qui subsistaient dans l'interface anglaise
(des surfaces que la 0.3.2 avait manquées) et deux bugs de langue des livrables, plus un
durcissement de la CI. **Aucune migration de base de données** (contrairement à 0.3.2) : une
mise à niveau ne requiert pas d'`alembic upgrade head`.

### Fixed
- **i18n — surfaces d'interface restées en français en mode anglais** : profils de traitement
  (étape 1 du wizard), diagnostic audio (étape 2), états SRT de l'éditeur (« aucune modification »…),
  libellés d'état des jobs (« Terminé » → « Completed »), règles de planification GPU (« Prioriser
  les traitements… »), mentions « Extrait N » et **priorités de lexique** (« critique » → « critical »).
  Localisation d'**AFFICHAGE** : les clés logiques (id de profil, valeurs d'état/priorité) restent
  inchangées (stockées, comparées) ; seul le libellé visible est traduit — même principe que les
  types de réunion.
- **Langue des livrables alignée sur le choix d'interface** : quand aucune langue n'est
  explicitement fixée sur un job, la transcription rapide, le résumé, la transcription complète et
  les rapports suivent désormais la **locale du propriétaire** (la langue choisie dans l'interface)
  au lieu d'un français codé en dur. Le sélecteur de langue de l'étape 3 ne retombe plus
  implicitement sur « français ». Conséquence concrète : un audio anglais n'est plus transcrit en
  charabia franco-anglais par défaut.
- **Résumé de contrôle anglais** : le champ « Résumé » éditable de l'étape 3 n'affiche plus le
  markdown brut (en-têtes, participants, bloc JSON) — la synthèse est extraite avec le marqueur de
  section de la langue du job (repli robuste sur tous les marqueurs connus).
- **Cache-busting** : `wizard.js` / `wizard-api.js` passent par `asset_url` (`?v=mtime`) — une
  mise à jour de ces scripts n'exige plus de vider le cache du navigateur.
- **CI** : le job de tests saturait le disque du runner GitHub (« No space left on device ») lors
  de l'installation de `torch` (wheels CUDA) puis de l'exécution de la suite — une étape de
  libération d'espace disque est ajoutée en amont.

### Docs
- README **anglais** entièrement illustré en anglais : jeu de captures d'écran dédié
  (`docs/screenshots/en/`) et gif d'aperçu en anglais ; le README français conserve ses visuels.

## [0.3.2] — 2026-07-08

Version **« bilingue de bout en bout »** : interface, livrables générés, **installateur**,
**doctor** et **formulaire de consentement vocal** parlent français **ou** anglais. Le défaut
reste `fr` (comportement strictement inchangé) ; l'anglais est un choix explicite (sélecteur
navbar, préférence par utilisateur, réglage par job, et **choix de langue en tête d'installation**).

### Added
- **Interface multilingue (i18n) — socle (français + anglais)** : l'interface se traduit via
  **Flask-Babel** (gettext). Un **sélecteur de langue** apparaît dans la barre de navigation ;
  le choix est mémorisé en session **et** persisté par utilisateur (`users.locale`, migration
  Alembic), donc conservé d'un appareil à l'autre. Résolution de la locale : `?lang=` >
  préférence utilisateur > en-tête `Accept-Language` du navigateur > défaut d'instance
  (`i18n.default_locale`). Nouvelles clés de config `i18n.default_locale` / `i18n.available_locales`.
  Les catalogues (`.po`) sont versionnés ; les `.mo` sont **compilés** en CI, au **build Docker**
  et à l'**entrypoint** (jamais un binaire périmé en git). La **langue des livrables générés**
  (résumé, correction, DOCX) est un réglage distinct PAR JOB, traité par l'axe B ci-dessous.
  Voir `docs/archive/I18N_MULTILANGUE.md`. **Couverture** : toute l'interface (navigation, connexion,
  accueil, file, résultats, **assistant wizard complet** + son JS, **toutes les pages
  d'administration** — utilisateurs, groupes, voix, lexiques, audit, planification, configuration,
  maintenance, modèles, système, éditeur SRT, types de réunion — messages `flash`/erreurs Python,
  pages d'erreur) **et les emails de notification** (rendus dans la langue du **destinataire**).
  Catalogue de ~970 chaînes.
- **Langue des livrables générés (Axe B) — livrable anglais de bout en bout** : le sélecteur
  **« Langue »** de l'étape Contexte pilote désormais AUSSI toute la chaîne de production du
  livrable. Défaut `fr` = comportement strictement inchangé. En anglais :
  - **Prompts LLM dédiés** `configs/prompts/en/` (résumé, correction, relecture finale ; repli
    français si absent ⇒ aucune régression). Les **parsers** du résumé sont pilotés par langue
    (table de marqueurs FR/EN, chemins isolés) ; le marqueur de segment étranger et l'extraction
    de la synthèse dans le DOCX sont bilingues.
  - **STT du résumé** : la transcription rapide suit la langue du job (corrige un
    `language="fr"` codé en dur qui transcrivait l'anglais en charabia phonétique).
  - **DOCX entièrement localisé** : bandeau, métadonnées, sections, données structurées,
    tableau des participants, points à vérifier (libellés **et** descriptions), badges, et
    **nom/badge/bannière du type de réunion** (la clé du type reste française pour la logique,
    seul l'affichage est traduit). Zéro français côté utilisateur quand l'anglais est choisi.
  - **Validé par un E2E GPU réel** (audio anglais, pipeline complet 13/13) : résumé, SRT
    corrigé, rapports et DOCX produits en anglais.
  - Nouveau : option `--language` du harnais E2E, migration `users.locale` appliquée.
  *Autres langues : le socle est prêt (repli français partout) ; il suffit d'ajouter un dossier
  `configs/prompts/<lang>/` et les traductions d'affichage.*
- **La langue = choix produit de premier plan à l'installation** : `install.sh` demande la langue
  en **toute première question** (ou `--locale fr|en`, ou l'env `TRANSCRIA_DEFAULT_LOCALE`), écrit
  `i18n.default_locale` et l'exporte à tous les sous-process. **Toute la sortie de l'installateur
  ET du `doctor` est bilingue** : `install.sh` + les modules Python (`transcria/install_*`,
  `transcria/installer/*` : prérequis, chemins, modèles, Cohere/pyannote, LLM d'arbitrage, opencode,
  systemd, PostgreSQL, phases) + `transcria doctor` (toutes les vérifications, le rapport et l'aide).
  Socle autonome `transcria/cli_i18n.py` (catalogues fr/en, sans dépendance) ; défaut `fr` =
  sortie octet-pour-octet inchangée. Nouvel env `TRANSCRIA_DEFAULT_LOCALE` = override de
  `i18n.default_locale` (ergonomie Docker/CI).
- **Page Configuration (`/admin/config`) entièrement localisée** : libellés et aides du formulaire
  de réglages (`lazy_gettext`) et de l'éditeur de prompts ; l'éditeur de prompts devient
  **langue-aware** (édite `configs/prompts/<lang>/` selon la locale de l'interface).
- **Galerie et sélecteur des types de réunion localisés** (`/meeting-types` + étape 4 du wizard) :
  nom/badge/bannière des types **intégrés** traduits à l'affichage (la clé du type reste française
  pour la logique — comparaisons, lookups, valeur postée).
- **Formulaire de consentement vocal (PDF) bilingue** (`/admin/voices/new`) : le PDF vierge et son
  nom de fichier suivent la langue de l'interface (`voice-consent-v1` reste la clé de consentement).

### Fixed
- **Page Configuration — binaires hors PATH affichés « absents »** : `nvcc` (`/usr/local/cuda/bin`)
  et le `llama-server` compilé maison (`~/llama.cpp/build/bin`, hors PATH) apparaissaient en rouge
  alors qu'ils sont présents, quand le service tourne avec un PATH réduit (root). La détection sonde
  désormais les **emplacements connus hors PATH** en plus du PATH (idem pour la version CUDA).
- **Page Modèles — cache HF non lisible faisait planter le rendu** : un cache HuggingFace inaccessible
  (ex. `/root/.cache` sondé mais non lisible par le process) levait une `PermissionError` au lieu de
  considérer le modèle « absent » (6 tests CI rouges). Détection rendue résiliente aux dossiers non
  lisibles (parité avec la branche GGUF).
- **Page Modèles — détection trop rigide** : des modèles pourtant présents s'affichaient
  « absent » quand ils vivaient à un emplacement non standard (bug : segment `hub/` manquant pour
  le cache HF ; LLM cherchée uniquement sous `MODELS_DIR`). La détection cherche désormais à
  **plusieurs endroits** : le `--model` du **script de lancement d'arbitrage** (source la plus
  fiable pour le GGUF servi, avec expansion de `${MODELS_DIR}`), plusieurs **caches HF**
  (`HF_HOME`, `~/.cache`, `/root/.cache`, tous en `…/hub/`), plusieurs **racines de modèles**
  (`MODELS_DIR`, `/root/models`, `~/models`, `./models`) avec **glob** du fichier GGUF où qu'il
  soit — résilient aux dossiers non lisibles (ex. `/root/models` pour un process non-root).

## [0.3.1] — 2026-07-06

### Added
- **Gestionnaire de modèles dans l'interface** : nouvelle page **Administration → Modèles**
  (`/admin/models`, `MANAGE_CONFIG`) qui liste les modèles **nécessaires à cette installation**
  (palier GGUF LLM recommandé pour le VRAM détecté, STT + diarisation selon le backend configuré),
  leur **statut** (présent/absent + taille), la **place disque** (HF_HOME / MODELS_DIR) et permet de
  **les télécharger** en un clic — téléchargement en **sous-process détaché** (worker web non
  bloquant), **barre de progression** par polling (taille sur disque / total du repo), **check
  d'espace** avant lancement. Modèles *gated* (Cohere, pyannote) : champ **token HuggingFace**
  (repris de `HF_TOKEN` s'il est configuré, jamais passé en argv) + lien vers la licence à accepter ;
  non-gated (Qwen GGUF, Whisper) : sans token. En Docker, les téléchargements atterrissent dans les
  volumes montés (`HF_HOME`/`MODELS_DIR`) → persistants sur l'hôte. Modules purs/testés
  `transcria/models_catalog.py` + `transcria/models_download.py` + CLI interne `model-download`.
  Bouton **« Activer (servir) »** sur la tuile LLM présente : bascule le profil llama.cpp sur le
  GGUF téléchargé (`switch_arbitrage_llm.sh`) — relie enfin le téléchargement au *serving*.
- **Sauvegardes dans l'interface (admin)** : nouvelle page **Administration → Maintenance**
  (`/admin/maintenance`, permission `MANAGE_CONFIG`) pour **créer une sauvegarde** (lancée en
  sous-processus détaché — le worker web ne bloque jamais), **lister** les archives (nom, taille,
  date) et les **télécharger** (garde anti path-traversal). S'appuie sur la CLI `maintenance`
  déjà testée ; journalisé à l'audit (`maintenance_backup_create`). Le dossier des archives suit
  `maintenance.backup_dir` (défaut `./backups`).
- **Sauvegarde planifiée (timer systemd)** : nouvelle section de config `maintenance.schedule`
  (`enabled`, `on_calendar`, `keep`, `exclude_audio`) et commande
  `python -m transcria.maintenance.cli schedule --enable/--disable` (+ statut par défaut) qui
  installe/retire un couple d'unités `transcria-backup.{service,timer}` (oneshot lançant la CLI
  `backup`, `OnCalendar` + `Persistent=true` pour rattraper une exécution manquée). Pilotable
  aussi depuis la page **Maintenance** (carte « Sauvegarde planifiée »).
- **Restauration depuis l'interface (one-shot privilégié)** : la page Maintenance permet de
  restaurer une archive avec **aperçu** (version/base/contenu du manifeste) et **confirmation
  forte** (ressaisie du nom exact + case à cocher). Restaurer par-dessus une instance vivante
  corromprait la base : l'UI ne restaure donc pas elle-même — elle dépose une demande et déclenche
  une unité systemd oneshot `transcria-restore.service` (`User=root`) qui **arrête le service →
  restaure (force) → rechown les fichiers → redémarre**. Le worker web rend la main immédiatement
  (`systemctl start --no-block`). Journalisé (`maintenance_backup_restore`) ; garde anti
  path-traversal + vérification d'intégrité avant déclenchement.
- **Mise à jour opencode outillée** : nouvelle commande `python -m transcria.maintenance.cli
  opencode-upgrade` qui **détecte le type d'install** du binaire opencode (npm via symlink →
  `node_modules/opencode-ai` ; officiel `~/.opencode/bin` ; brew) et lance l'updater adapté
  (`npm install -g opencode-ai@latest` / `opencode upgrade` / `brew upgrade opencode`), avec
  rapport de version avant/après. `--check` affiche la commande sans l'exécuter. Gère le piège
  root ≠ utilisateur de service (self-update officiel : `HOME` ciblé sur le bon `.opencode`).
  Motivé par le service tournant un opencode npm périmé (1.17.4) alors que l'install officielle
  était en 1.17.14.

### Changed
- **Modèles Ollama par palier VRAM corrigés** (`llm_profiles.yaml`) : les choix renseignés
  pendant l'enquête sur le gel d'opencode étaient inadaptés (12 Go = `qwen3.5:4b` trop faible ;
  16 et 24 Go = `gemma4:12b`, doublon qui gâchait la VRAM du 24). Réalignés sur les paliers
  llama.cpp bench'és (famille **Qwen** : meilleur multilingue FR + agentique/tool-use pour
  opencode, cf. MCPMark Qwen3.6 ≫ Gemma4) en tenant compte du Q4_K_M d'Ollama :
  12/16 → `qwen3.5:9b`, 24/32 → `qwen3.6:27b`, 48/64 → `qwen3.6:35b`. Tags vérifiés au registre
  Ollama. (Le 35B-A3B en Q4 ne rentrant pas dans 24 Go, ce palier sert le 27B.)

### Fixed
- **Backup planifié — `PermissionError` sur les données root** : l'unité `transcria-backup.service`
  était rendue avec `User=` = propriétaire du dossier d'install, alors que le service prod tourne
  souvent en **root** et crée des fichiers `jobs/` root que ce compte ne peut pas lire (le backup
  échouait avec `Permission denied`). L'unité tourne désormais comme le **service principal**
  (`User` résolu via `systemctl show transcria.service`, défaut root). Découvert en validant le
  timer pour de vrai (archive 1,1 Go produite + vérifiée après correction).
- **Gel opencode au démarrage — CAUSE RACINE identifiée + court-circuit** : diagnostiqué au
  batch E2E 2026-07-05, **cause prouvée en repro isolé le 2026-07-06**. `opencode run`
  **DEADLOCKE au boot** (process Bun ~52 threads, 48 en `futex`, 0 socket, 0 sortie, ∞) quand
  le provider LLM local **refuse la connexion** (ECONNREFUSED) — au lieu d'échouer proprement.
  Un endpoint vivant, même LENT (répondant en plusieurs s), NE fige PAS : le seul trigger est
  « rien en écoute sur le port ». Bug amont présent en **1.17.4 ET 1.17.13** (pistes réseau
  models.dev / proxy / version toutes ÉCARTÉES par test). En prod le gel n'apparaît qu'en
  BATCH CONCURRENT : le jonglage VRAM (relance de llama-server) ouvre une brève fenêtre « port
  pas encore bindé » où un boot opencode d'un job chevauchant tombait et figeait ~45 s. Fix :
  **(0) pré-garde TCP `_wait_llm_endpoint_ready`** — avant de lancer opencode, on sonde le port
  d'arbitrage en laissant une courte fenêtre (`opencode_preflight_wait_s`, défaut 10 s) à une
  relance en cours de binder ; si toujours refused → erreur transitoire immédiate (la phase
  retente) au lieu de figer. Filets résiduels conservés : **(1)** le watchdog détecte le gel en
  ~45 s (`opencode_first_contact_grace_s`) ; **(2)** la phase de **correction RETENTE** sur gel
  transitoire (« opencode interrompu … »), comme le résumé.
- **Résumé LLM malformé accepté sans retry** : le retry du résumé se basait sur « la LLM
  a-t-elle réécrit `summary.md` » (mtime), pas sur « le résultat est-il exploitable ». Un
  résumé produit mais MALFORMÉ (gabarit non suivi, reasoning déversé → aucun champ
  critique titre/type/sujet) passait le check et était accepté, faisant échouer tout le
  parsing aval (sections `## Termes douteux` / `## Données structurées` introuvables,
  relecture finale non harmonisée). Constaté ~1 run sur 2 en batch E2E (35B, reasoning).
  Le retry se fait désormais tant que le résumé n'est pas exploitable (`_summary_usable` :
  produit ET ≥ 1 champ critique extrait), puis échec relançable après 3 tentatives.
- **Rôle participant** : `_strip_role_gender` ne supprime plus un adjectif de genre
  lowercase légitime en fin de rôle (« le vestiaire masculin » restait tronqué en « le
  vestiaire ») — l'indice capitalisé « Masculin/Féminin » reste retiré.
- **Éditeur SRT** : une valeur `revision`/`edited_count` non entière envoyée par le
  client ne provoque plus un HTTP 500 (`int()` non protégé) — traitée de façon tolérante
  via `_client_int`. Le second cas survenait APRÈS l'écriture du SRT (état incohérent).
- **Rapport Word** : durée de réunion de 3599 s (59 min 59 s) affichée « 60 min » au lieu
  de « 1 h » (`_fmt_duration` : l'arrondi des minutes à 60 ne basculait pas en heure quand
  h == 0).
- **Relecture finale** : le SRT relu n'était gardé que par un ratio de taille, sans la
  parité de segments que la correction impose. Une fusion/perte de segment à longueur
  quasi constante passait en silence — sur le **dernier** fichier avant export.
  `_apply_final_review` réutilise désormais la même garde déterministe
  (`_corrected_srt_integrity_error` : parité des `-->` + ratio).
- **Matching de voix** : une empreinte moyenne dégénérée (deux extraits contradictoires
  d'un même locuteur → vecteur nul) faisait remonter `embedding_norme_nulle` hors garde,
  faisant échouer TOUT le matching du job. Le locuteur concerné est désormais ignoré
  (avertissement), le reste du job continue.
- **Enrôlement de voix (RGPD)** : sur échec d'embedding, l'audio source consenti restait
  sur disque en fichier orphelin (non tracé en base). Il est désormais supprimé sur le
  chemin d'échec (si `delete_source_audio_after_embedding`), cohérent avec le chemin
  succès et la minimisation des données.
- **Verrou LLM (concurrence)** : `GPUAllocator.release_llm(job_id)` passe en propriété
  **stricte** — il ne libère le verrou que si le job en est le propriétaire courant.
  Fenêtre de course corrigée : un release de filet de sécurité d'un ancien job pouvait,
  quand l'owner du nouveau détenteur n'était pas encore posé, voler son verrou (deux jobs
  sur la LLM mono-GPU). Le check et le release sont désormais atomiques sous `owner_lock`.

### Added / Hardening
- **Documents joints ↔ reprise** : changer l'invitation ou les documents (texte, ajout,
  suppression) invalide la phase de correction déjà faite (`unmark_phase`), pour qu'une
  re-exécution du pipeline reprenne le nouveau contexte. La provenance de reprise ne trace
  que des fichiers, pas ce contenu dérivé d'`extra_data`.
- **Documents joints** : borne du nombre de documents par job
  (`security.max_documents_per_job`, défaut 15) pour limiter le contexte LLM agrégé ;
  message d'erreur clair côté UI en cas de dépassement de la taille serveur (413).

## [0.3.0] — 2026-07-05

Ingestion des **documents présentés** en réunion pour enrichir le résumé et la
correction, plus un durcissement de la garde anti-fuite de genre.

### Added — documents présentés joints au contexte
- **Joindre les supports de réunion** (PDF, Word `.docx`, PowerPoint `.pptx`, texte) à
  l'étape « Résumé de contrôle » du wizard. Leur texte est extrait
  (`context/document_extractor.py`, 100 % pur-Python : pypdf / python-docx / python-pptx)
  et injecté dans le même canal que l'invitation (`meeting_invite.md`). Les **images sont
  ignorées** pour l'instant (analyse visuelle par la LLM différée) ; les binaires hérités
  `.doc`/`.ppt` ne sont pas gérés. Minimisation PII : e-mails retirés, **fichiers jamais
  conservés** (seul le texte assaini et plafonné). Routes `POST`/`DELETE`
  `/api/jobs/<id>/meeting-invite/document[/<index>]` (côté web/CPU) ; aucune migration de
  schéma (documents stockés dans `extra_data`).
- **Résumé mieux ancré** : ordre du jour, terminologie et structure des documents cadrent
  la synthèse (indicatif — la transcription prime).
- **Candidats lexique issus des documents (B1)** : le résumé peut proposer, comme termes à
  valider, les entités nommées des documents divergentes dans la transcription
  (`source: document`, badge « issu des documents fournis » à l'étape Lexique). Suggestion
  validée par l'humain, jamais appliquée d'office.
- **Correction — référence d'orthographe (A)** : la correction du SRT reçoit les documents
  comme référence d'orthographe des entités nommées uniquement (jamais autorité de
  contenu), pour aligner p. ex. une graphie de produit ou de sigle sans altérer ce qui a
  été dit.
- Nouvelles dépendances : `pypdf`, `python-pptx` (pur-Python, sans dépendance système ;
  reprises automatiquement par `install.sh` et les images Docker via `requirements.txt`).
- Nouvelles clés de configuration : `security.allowed_document_extensions`,
  `security.max_document_size_mb`, `security.max_document_chars`.
- Retouche UI : le bouton de promotion d'un terme vers un lexique central reçoit un
  libellé explicite (« Au lexique central »).

### Fixed
- **Fuite de genre dans les rôles participants** : `OpenCodeRunner._strip_role_gender()`
  retire désormais l'indice de genre vocal **où qu'il apparaisse** (label, parenthèse,
  appositif, symboles ♂/♀), et plus seulement en fin de ligne — un genre accolé à un nom
  (« équipe féminine ») reste préservé. Corrige l'échec `role_gender_clean` observé en E2E.

## [0.2.0] — 2026-07-04

Première version **stable**. Consolidation de la série `0.1.x` : outillage de
diagnostic, sauvegarde/restauration/upgrade, classification de configuration, revue
macro du workflow et de l'UI, modèle de temps calibré machine, durcissement du mode
frontale/nœud GPU, et refonte de la documentation.

### Fixed — durcissement mode frontale/nœud GPU (revue macro split, 2026-07-04)
- **Temps d'attente de la file en split** : la durée audio est désormais portée par
  l'entrée de file (DB, dans le profil VRAM) à l'enfilement — la page File (non
  job-scoped, donc sans tire des fichiers en mode frontale) calcule l'attente sans
  dépendre du disque. Repli fichier conservé en tout-local.
- **Watchdog opencode sur vLLM** : `_llm_is_processing` sonde désormais `/slots`
  (llama.cpp) PUIS `/metrics` (vLLM : `num_requests_running`/`num_requests_waiting`) —
  signal d'activité précis aussi en topologie split-vLLM (avant : repli idle pur seul).

### Added — estimation de temps calibrée machine + emails (revue macro, 2026-07-04)
- **Modèle de temps calibré machine** (remplace la formule fixe `(audio×0.35+130)×1.25`,
  aveugle au profil et à la machine) : chaque étape terminée est historisée
  `(profil, étape, durée_audio, durée_machine)` en base (`job_timing`, fenêtre glissante) ;
  l'estimation devient **spécifique au profil choisi et apprise de CETTE machine** (les
  étapes LLM portent naturellement la vitesse du palier). Régression linéaire par étape
  dès assez d'historique, ratio médian sinon, **formule en démarrage à froid** (étiquetée
  « estimation initiale » → « calibré · N jobs »). Fourchette honnête plutôt que fausse
  précision. Source unique : wizard, emails (et, à venir, ETA live / file d'attente).
- **Email « pré-analyse prête, à vous de jouer »** (nouveau) : envoyé quand le résumé est
  prêt et que le workflow attend l'utilisateur — type détecté, locuteurs, durée, **temps
  de traitement estimé**, lien vers l'étape contexte. Comble un trou de flux (un job
  restait en attente d'input sans jamais prévenir).
- **Email « terminé » enrichi** : temps réel de traitement, score qualité, nombre de
  points à vérifier, et lien direct vers **`/result`** (au lieu du wizard).
- **ETA live pendant le traitement** : le polling de statut expose un temps restant
  calibré (estimation du profil × fraction restante) — l'utilisateur voit décroître
  « ~8 min ».
- **Temps d'attente de la file** : chaque job en attente affiche son attente estimée =
  cumul des durées des jobs en amont (remplace le `1800 s` forfaitaire).

### Added — revue macro workflow/UI (2026-07-04)
- **Champs sur-mesure des types de réunion dans « Word structuré »** : les
  `extract_fields` d'un type personnalisé sont désormais extraits pour les profils qui
  font le résumé mais pas la relecture finale (micro-étape LÉGÈRE `run_type_field_extraction`,
  prompt court dédié + appel LLM direct, best-effort). Elle ne tourne que si un type avec
  `extract_fields` est choisi — coût GPU nul autrement. Comble un trou silencieux repéré
  à l'analyse macro : ces champs n'étaient peuplés que par la relecture finale.
- **Watchdog anti-gel opencode** : détection d'INACTIVITÉ (silence opencode + slot
  llama.cpp idle, avec repli idle pur) qui interrompt et relance un `opencode run` gelé
  (bug amont connu opencode#17516) en ~2 min au lieu d'attendre le timeout. **Sans**
  timeout total agressif : un gros job légitime peut durer plus de 30 min tant que la
  LLM travaille (le slot reste occupé).

### Added — stabilisation 0.2.0 (vague 2)
- **L'installeur recommande le moteur LLM en l'expliquant** : sur les petits paliers
  VRAM, llama.cpp sert un modèle d'une classe supérieure (ex. à 12 Go : Qwen3.5-9B
  contre qwen3.5:4b côté Ollama) — la recommandation, pilotée par le catalogue de
  paliers (`engine_recommendation`), est affichée avec sa raison et pré-remplit le
  choix sans jamais l'imposer (`transcria.installer.cli recommend-llm`).
- **Discussion avec les livrables : budget réel + honnêteté** : le budget de
  transcription est dérivé du contexte réel du backend (60 000 → 714 000+ caractères
  sur un palier 24 Go : une réunion de 4 h 30 tient entière) ; si troncature il y a,
  elle conserve début ET fin, et une notice dans le fil indique la période non visible.
- **Classification des clés de configuration** (garde CI) : les 423 clés des défauts
  sont classées (exposées / internes justifiées / différées) — toute clé nouvelle non
  classée fait échouer la CI.

### Changed
- **Page Système : sources locales** (psutil CPU/RAM, NVML/torch GPU) — le projet
  externe « llmdashboard » n'est plus utilisé ; module retiré, clé
  `services.dashboard_llm_url` obsolète (ignorée avec avertissement).
- **Diagnostics réseau** : les échecs vers les backends LLM distinguent désormais
  timeout / connexion refusée / DNS / statut HTTP / JSON invalide, journalisés avec
  anti-inondation (un poll sur démon éteint ne spamme plus les logs).

### Fixed
- **Relances du résumé robustes** : si le serveur LLM meurt entre deux tentatives
  (SIGTERM ponctuel observé), les relances re-vérifient et relancent la LLM au lieu
  d'attendre le timeout complet dans le vide.

### Added — stabilisation 0.2.0 (vagues 0-1)
- **Sauvegarde / restauration locale** (`python -m transcria.maintenance.cli`) :
  `backup` (pg_dump ou SQLite à chaud → tar.gz horodaté, manifeste avec sha256,
  rotation, `--exclude-audio`), `backup-verify` (intégrité gzip + empreintes),
  `restore` (garde-fous : base vide sauf `--force`, `--dry-run`, même type de base) —
  couvre base + `jobs/` + `voices/` + `config.yaml` + prompts (le `.env` n'est jamais
  embarqué, seule son empreinte figure au manifeste). Validé E2E sur SQLite ET
  PostgreSQL. Voir `docs/UPGRADE.md`.
- **Mise à niveau outillée** (`… cli upgrade`) : sauvegarde de sécurité → bascule du
  code → migration Alembic → redémarrage → contrôle `/ready`, séquencés ; `--check`
  pour prévisualiser. Rollback = restauration de la sauvegarde initiale.
- **Diagnostic** : `doctor` gagne un contrôle d'espace disque du dossier des jobs
  (< 2 Go = échec, < 10 Go = alerte) avec action recommandée.
- **Outillage qualité** : jeu de démonstration (`scripts/seed_demo_dataset.py`) et
  walkthrough Playwright étendu (41 → 57 checks : assertions de fond par état + parcours
  par rôle) ; banc « fuzz formulaire » (`scripts/form_fuzz.py`, 410 soumissions aux
  limites, oracle « jamais de 500 ») — tous deux en CI.

### Fixed
- **API JSON robustes** : un corps JSON de mauvais type racine (ex. une chaîne au lieu
  d'un objet) renvoyait un 500 ; un corps mal formé renvoyait une page HTML au lieu de
  JSON. Helper `_json_body` typé et tolérant appliqué aux 7 routes concernées (trouvé
  par le banc fuzz).

## [0.1.0-beta.9] — 2026-07-03

L'**éditeur de transcription intégré** : la troisième et dernière grande fonctionnalité
issue des retours utilisateurs avant la stabilisation 0.2.0 — corriger le texte, les
locuteurs, le découpage et les timings sans quitter TranscrIA, avec la boucle complète
que l'outil externe ne fermait jamais : les corrections alimentent directement les
livrables.

### Added
- **Ajout au lexique central depuis l'étape 6** : chaque forme validée du lexique de
  session porte un bouton « Ajouter à un lexique central » (existant ou créé à la
  volée, groupe choisi si nécessaire) — réservé aux gestionnaires de lexiques ;
  l'admin global peut créer un lexique global. Le vocabulaire validé en réunion
  alimente ainsi le patrimoine du groupe sans ressaisie.
- **« Signaler sans corriger »** : le rapport qualité détecte les formes incohérentes
  HORS glossaire (ex. émental/emental — accents/orthographe, la casse de début de
  phrase est ignorée) et les remonte en points à vérifier **ancrés** : un clic dans
  l'éditeur lance la recherche sur la forme à trancher. Détection déterministe,
  aucune correction automatique — le périmètre de la relecture finale reste le
  glossaire validé.
- **Éditeur de transcription intégré** (`/jobs/<id>/editor`, cadrage
  `docs/archive/EDITEUR_SRT_INTEGRE.md`) : correction du texte, des locuteurs, du découpage et
  des timings SANS quitter TranscrIA — le SRT édité alimente directement les livrables
  (Word/ZIP régénérés). Le texte est le champ (pause auto de l'audio à la frappe),
  fresque ↔ timeline par locuteur, forme d'onde zoomable (pics serveur, fluide à 4 h 30),
  couper au curseur, fusion/attribution/suppression en sélection multiple, écoute SOLO
  d'un locuteur (réparation de diarisation), repères, recherche, décalage en cascade,
  points qualité ancrés cliquables (`review_points_anchors.json`), jauge de relecture.
  **Trois filets** : undo/redo, brouillon serveur ~5 s avec reprise après crash (verrou
  optimiste multi-onglets), versions restaurables dans le POOL COMMUN du chat d'affinage
  (stats locuteurs et mapping recalculés et versionnés ensemble — le tableau des
  participants du Word reste juste). Mode dégradé sans audio de première classe.
  Statiques servis avec cache-busting (fini les CSS/JS périmés après mise à jour).

### Fixed
- **Le résumé édité à l'étape 4 n'atteignait que le rapport Word** : le
  `summary/summary.md` du package ZIP restait la sortie LLM brute. Le package embarque
  désormais le résumé EFFECTIF (édition manuelle, sinon synthèse harmonisée, greffée
  dans la structure markdown) — le fichier interne reste la référence brute des
  phases aval.

### Removed
- **Lien vers le fork externe « SRT Editor EASY »** (bouton, envoi de fichiers, route
  `push-to-editor`, module d'intégration) — remplacé par l'éditeur intégré, qui fait le
  chemin inverse : les corrections REVIENNENT dans le job. Les clés de configuration
  `services.srt_editor_easy_url` et `workflow.enable_external_srt_editor_link` sont
  obsolètes et ignorées avec un avertissement (retrait définitif à la 0.2.0).

## [0.1.0-beta.8] — 2026-07-03

Deux fonctionnalités issues des retours utilisateurs : **discuter avec le document**
(chat d'affinage des livrables sur la page résultats) et **types de réunion
personnalisés** (créer, partager et échanger ses propres modèles de compte-rendu).

### Added
- **Types de réunion personnalisés** (demande utilisateurs) : les 18 types du rapport
  Word sortent du code vers un catalogue en données (`transcria/data/meeting_types.yaml`)
  et deviennent duplicables — page « Types de réunion » (tous utilisateurs) avec galerie,
  éditeur dupliquer-d'abord, aperçu vivant de la page de garde et exemple Word
  téléchargeable AVANT enregistrement ; partage par les admins (groupe/global, décalqué
  des lexiques centralisés) ; palette/bannière/badge/champs/sections réordonnables
  (« synthèse exécutive en premier »), logo et pied de page ; la LLM peut SUGGÉRER un
  type personnalisé (indices de détection) et RELEVER des extractions supplémentaires
  déclarées par le type (bornées, zéro invention) ; export/import
  `.transcria-type.json` + répertoire communautaire `community/meeting-types/`
  (3 exemples, README de contribution, format validé par la CI). La fiche du type est
  matérialisée dans chaque job : supprimer un type ne casse aucun traitement passé.
- **Affinage : une correction couvre par défaut TOUS les livrables** (retour utilisateur :
  la synthèse fait partie du produit final) — les prompts discuss/apply cadrent désormais que
  la demande définit le CHANGEMENT, pas un fichier : un terme corrigé l'est dans la synthèse,
  la transcription ET les données structurées (sauf restriction explicite). **Validé E2E réel
  piloté par l'UI** (Playwright + LLM réelle, 15/15 checks) : question → proposition couvrant
  les 3 artefacts → « Appliquer cette proposition » → synthèse + SRT + structured + DOCX
  téléchargé tous corrigés, structure SRT intacte, version v1 restaurable.
- **Affinage : note « documents à jour »** sous les boutons de téléchargement dès qu'une
  version d'affinage existe (« Affinage appliqué (version vN) — les documents ci-dessus sont
  régénérés à chaque téléchargement et incluent vos modifications »).
- **Affinage : mode discuss ~5× plus rapide** (retour de tests réels : ~45-55 s/tour) —
  le tour « Discuter » est en lecture seule : il n'a plus besoin de la boucle agentique
  opencode et passe par un **appel direct** `/v1/chat/completions` (une seule génération,
  API OpenAI-compatible des trois backends llama-server/Ollama/vLLM ; thinking désactivé via
  `chat_template_kwargs`, retry sans l'option si le backend la rejette ; blocs `<think>`
  filtrés). Mesuré en réel : **~1,6 s** sur le 35B déjà chargé. L'historique est rejoué en
  vrais tours user/assistant ; la transcription est inline (tronquée au-delà de
  `max_transcript_chars`, signalé). « Appliquer » garde opencode (édition sous garde-fous).
  Config : `workflow.refine_chat.{max_transcript_chars,max_answer_tokens}`.
- **Affinage : points qualité en contexte** — les points signalés par le contrôle qualité
  (`quality/review_points.json`, dont « Variantes lexique non résolues après correction »)
  sont fournis à la LLM en discuss (section dédiée du message système) ET en apply
  (`review_points.md`, lecture seule) : l'assistant peut les passer en revue et proposer de
  les traiter.
- **Affinage : bouton « Appliquer » sans saisie** — zone vide + une proposition présente
  dans le fil ⇒ le bouton applique la **dernière proposition** (montrée en toutes lettres
  dans la confirmation) au lieu de bloquer sur « Écrivez d'abord votre demande » ; message
  d'aide explicite s'il n'y a aucune proposition.
- **Accès à la page résultats** : bouton « Résultats & affinage » à l'étape Export du wizard
  (job terminé) + bouton « Résultats » sur les cartes de l'accueil — la page (et son panneau
  d'affinage) n'était atteignable qu'en tapant l'URL. Le sélecteur de profil (étape 1) est
  **verrouillé tant que le fichier n'est pas téléversé** (note explicative, pastilles
  désactivées). Oracle Playwright : 35/35 checks (verrou avant upload, déverrouillage après
  un vrai téléversement, lien accueil → résultats).
- **Chat d'affinage des livrables** (demande utilisateurs) : sur la page résultats d'un job
  **terminé** (tous profils), un panneau de conversation avec la LLM locale — **Discuter**
  (question/vérification/proposition, aucun fichier modifié) puis **Appliquer** (la LLM édite
  les artefacts TEXTE — synthèse, SRT, données structurées, options de rendu — dans un
  `AgentWorkspace` isolé, sous garde-fous déterministes : intégrité SRT réutilisée, JSON
  normalisé, options filtrées). Chaque application crée une **version restaurable**
  (`refine/versions/v<N>/`, bouton Restaurer) ; les documents (DOCX/ZIP) sont régénérés.
  La conversation a du **contexte** (les derniers tours sont rejoués à la LLM). Chaque tour
  transite par la **file** (mode d'étape `refine` → même admission VRAM/verrou LLM que les
  jobs ; occupé ⇒ tour assistant explicite, jamais d'attente bloquante). Le DOCX n'est JAMAIS
  édité en binaire : il reste un rendu déterministe des artefacts texte.
- **Options de rendu du DOCX pilotables** (`context/render_options.json`) : thème (clés de
  `_THEMES`, prime sur le type de réunion) + sections on/off (participants / transcription /
  points à vérifier) avec renumérotation séquentielle — modifiables par la LLM (mode apply)
  OU directement depuis l'UI **sans LLM** (`POST /api/jobs/<id>/refine/render-options`,
  effet immédiat, versionné). Tout invalide est ignoré : le rendu ne casse jamais.
- **API** : `POST /api/jobs/<id>/refine` (kind discuss/apply, RBAC propriétaire/admin, 409 si
  demande active, 202 accepté), `GET /api/jobs/<id>/refine/chat` (polling unique : tours,
  busy, versions, options), `POST /api/jobs/<id>/refine/revert` (restauration de version).
  Nouveaux prompts `configs/prompts/refine_{discuss,apply}_prompt.txt` (placeholders
  abstraits) ; config `workflow.refine_chat.*` ; actions d'audit dédiées ; préfixe `refine/`
  synchronisé (topologie split). Oracle UI Playwright : 2 checks GPU-free (31/31 en réel).
  **Validé E2E GPU réel** (8×3090, LLM 35B llama.cpp, job test2.mp3 complet) : discuss
  factuellement exact, apply (synthèse réduite de moitié + transcription masquée dans le
  DOCX réel, faits conservés), revert au fichier près.

### Fixed
- **File : un tour d'affinage sans audio matérialisable était retiré en `failed` SANS log**
  (l'ordonnanceur exigeait l'audio original avant tout dispatch). Le mode `refine` n'utilise
  pas l'audio → dispatché sans lui ; les autres modes loggent désormais un warning explicite
  (« audio original introuvable ») au lieu d'échouer en silence.
- **Aperçu SRT à l'écran = SRT corrigé** : les pages wizard/résultats (et l'envoi vers SRT
  Editor) prévisualisaient `metadata/transcription.srt` (brut) alors que `/download/srt` sert
  la version corrigée — après une correction LLM ou un affinage, l'écran semblait « sans les
  nouveaux fichiers ». Helper `_effective_srt` (corrigé → brut) partagé par les trois usages.
  Le tour de rapport d'application invite désormais à retélécharger les documents (le DOCX
  est régénéré à CHAQUE téléchargement, il n'y a pas de fichier « v1 » séparé).
- **Extraction de la « Proposition d'application » tolérante** : le modèle omet parfois la
  ligne `---` avant le label (observé en réel après un tableau Markdown) → la proposition
  était perdue (pas de bouton « Appliquer cette proposition »). Le label posé sur la
  dernière ligne est désormais accepté (`extract_proposal`, chemin contractuel inchangé).
- **Réservation VRAM mono-GPU dans `run_final_review` (latente) et `run_refine`** : le
  `try_reserve` mono-GPU exigeait UNE carte contenant tout `gpu.llm_vram_mb` (60 Go sur des
  cartes 24 Go = échec systématique). Jamais déclenché en relecture finale (la LLM y est déjà
  chargée par la correction) mais systématique pour l'affinage (la LLM est déchargée en fin de
  job par le reclaim). Corrigé : `try_reserve_llm` (réparti multi-GPU, tout-ou-rien) — comme la
  correction. Mis au jour par l'E2E GPU réel de la feature.
- **Revert d'un fichier créé par l'application** : le snapshot mémorise aussi les fichiers
  ABSENTS (manifeste `{path, absent}`) et la restauration les SUPPRIME — l'état restauré est
  exactement l'état d'avant (cas réel : `render_options.json` créé par le 1ᵉʳ apply).

## [0.1.0-beta.7] — 2026-07-02

> **Feature phare : gestion multi-backend de la LLM d'arbitrage (Ollama / llama.cpp / vLLM),
> pilotée par un catalogue de données unique et par le matériel.** Ollama devient le backend
> « facile » (installation `curl | sh`, sans compilation ni token) ; le choix « palier VRAM →
> modèle » sort du code vers `transcria/data/llm_profiles.yaml` (aucune taille en dur) ; la
> réservation VRAM est **dérivée de la taille réelle du modèle** puis recalée par la mesure au
> 1ᵉʳ load. Validé E2E réel sur 8× RTX 3090 (all-in-one Ollama mono/multi-GPU, llama.cpp, split
> vLLM) sur ubuntu2404/debian12/fedora41 — voir `docs/LLM_PROFILS_VALIDATION.md`.

### Added
- **Backend LLM Ollama (défaut « facile » en all-in-one)** : `curl … | sh` auto-suffisant
  (runtime CUDA embarqué → aucune compilation, aucun `nvcc`, aucun token HF), modèle du
  registre tiré par `ollama pull`. Phase d'installateur testée `installer/ollama_phase.py` +
  sous-commande `installer.cli ollama` ; `install.sh` propose le choix de backend en all-in-one
  (interactif ; llama.cpp reste le défaut non-interactif, non régressif ; flag `--llm-backend`).
  Garde : proposé seulement si `nvidia-smi` répond, jamais d'installation de driver déléguée.
- **Catalogue de profils LLM en DONNÉES** (`transcria/data/llm_profiles.yaml`) : source unique
  par moteur (llama.cpp / Ollama / vLLM) et par palier → identifiant du modèle + contexte
  variable + placement + dtype KV, **aucune taille en dur**. Sélection pilotée par le matériel
  `transcria/config/llm_profiles.select_profile` (mono → 1 carte ; multi ≥2 → multi-GPU activé :
  llama.cpp tensor-split, Ollama `OLLAMA_SCHED_SPREAD`, vLLM `TP` auto). Surchargeable.
- **Empreinte VRAM dérivée** (`transcria/gpu/llm_footprint.py`) : poids = taille RÉELLE du
  fichier + KV **calculé** (archi × contexte) ; **recalée par la mesure au 1ᵉʳ load** (Ollama
  `/api/ps`, `VRAMManager.recalibrate_llm_vram_from_measurement`) → `gpu.llm_vram_mb` correct.
- **Voie llama.cpp CUDA à 3 niveaux** : détecter → **binaire précompilé ai-dock** (opt-in,
  build épinglé, **sha256 vérifié**) → compiler si `nvcc` présent → échec propre. Le binaire
  ai-dock (b9851, CUDA 12.8) est **auto-téléchargé en non-interactif** si `llama-server` absent
  (validé E2E : install sur distro vierge sans compilation).
- **Résolveur vLLM data-driven** (`install_arbitrage --vllm-env`) : modèle/TP/max_len depuis le
  catalogue selon le matériel ; `launch_arbitrage_vllm.sh` résout ses défauts en best-effort.
- **Tests de paliers VRAM simulés (54 tests GPU-free)** : `tests/test_llm_paliers_simules.py`
  couvre `select_profile` × `recommend` sur tout l'univers de cartes NVIDIA (8→80 Go),
  mono/multi/hétérogène, cohérence catalogue↔placement, chemin transcription brute,
  empreinte dérivée, non-régression du catalogue. Reproductible en CI.
- **Option `--gpu-count N`** du harnais `verify_install_matrix.py` : limite les GPU via CDI
  (un `--device` par GPU) → simule un mono-GPU ou un petit multi-GPU sans toucher l'hôte.
- **Docs** : `docs/LLM_BACKENDS.md` (3 paradigmes de cycle de vie, VRAM dérivée, **recommandation
  backend par palier** : llama.cpp pour 12/16/24, Ollama/llama.cpp pour 48/64, vLLM pour le split),
  `docs/LLM_PROFILS_VALIDATION.md` (matrice + journal de validation E2E).

### Changed
- **Cycle de vie LLM unifié derrière `LLMBackend`** (`unload()` / `is_loaded()`) : `VRAMManager`
  **délègue** au backend au lieu de supposer « tuer un process ». Pour Ollama, la préemption
  VRAM STT↔LLM **décharge le modèle** (`/api/ps` + `keep_alive:0`) sans jamais tuer le démon
  persistant (exclu des kills agressifs). llama.cpp/vLLM : comportement inchangé.
- **`resolve_arbitrage_endpoint` backend-aware** : source unique (VRAMManager + provider
  opencode) suit `ollama_url`/11434 pour Ollama. `services.backend`/`ollama_url`/`ollama_model`
  documentés ; auto-détection rétro-compatible si absents.
- **`distro_bootstrap`** : ajout de `numactl`, `lsof`, `zstd` aux prérequis (lacunes réelles).

### Fixed
- **Calibration VRAM Ollama non dérivée** : `ollama_phase` n'écrivait pas `gpu.llm_vram_mb`
  → blocage `waiting_vram`. Correctif : `_measure_ollama_vram()` dérive l'empreinte de la
  taille réelle via `/api/tags`.
- **`detect_llama_server.py` SyntaxError** : f-string apostrophes imbriquées → guillemets doubles.
- **`install.sh` non-interactif** : GGUF + binaire ai-dock non téléchargés (`ask_yn` = false)
  → téléchargement automatique + binaire ai-dock b9851 (sha256 vérifié).
- **Profil `64gb` en conteneur** : `numactl` interdit par seccomp → conditionnel ;
  `CUDA_HOME` hardcodé → conditionnel ; `LD_LIBRARY_PATH` libs nvidia du venv torch ajoutées.
- **`distro_bootstrap.py`** : `DEBIAN_FRONTEND` non propagé → prefixé dans `install_template` ;
  ubuntu2204 Python 3.10 → PPA deadsnakes `python3.11` ; rocky9 conflit `curl-minimal` → `--allowerasing`.
- **`install.sh` détection `PYTHON_BIN` trop tardive** → déplacée avant les appels aux modules
  Python 3.11+ (Rocky 9 a `python3` = 3.9 système).
- **CDI multi-GPU** : `nvidia.com/gpu=0,1` non supporté par Docker 29 → un `--device` par GPU.

## [0.1.0-beta.6] — 2026-06-27

### Added
- **Image Docker all-in-one GPU — workflow complet en une commande, sans token** (+ publiable).
  Nouvelle image dédiée `Dockerfile.allinone-gpu` (base **CUDA 12.6** ; cu128 impossible car le
  projet épingle `torchcodec>=0.12`, publié sur cu126/cu130 seulement) qui **compile `llama-server`
  CUDA** (llama.cpp ne publie pas de binaire CUDA Linux) → **LLM d'arbitrage embarquée**. Les
  défauts zéro-friction du quickstart sans `HF_TOKEN` deviennent **non gated** : STT `whisper` +
  diarisation **`sortformer`** (NVIDIA, ≤4 locuteurs) + petit GGUF d'arbitrage (palier 12 Go,
  `unsloth/Qwen3.5-9B-GGUF`, non gated, téléchargé au runtime dans le volume `models`) → les 6
  profils tournent sans aucun token ; un token HF gratuit (+ conditions Cohere **et** pyannote)
  bascule sur la qualité de référence (locuteurs illimités). **Aucun poids n'est baké** (build
  hermétique) ⇒ image **publiable** : workflow `.github/workflows/publish-image.yml` (GHCR,
  CUDA 12.6 figée, driver ≥ 535), et `TRANSCRIA_ALLINONE_IMAGE=ghcr.io/<owner>/…` fait un `pull`
  au lieu d'un build. Entrypoint : `provision_arbitrage_model` (téléchargement idempotent + mode
  `--provision-only` pour pré-fetch) ; lancement LLM in-container via l'autonomie VRAM existante
  (`TRANSCRIA_ARBITRAGE_SCRIPT` déduit du palier). Compose : service `migrate-gpu` (même image GPU).
  Détails : `docs/DOCKER.md` § All-in-one GPU / Publication.
  **Validé E2E réel sur `test2.mp3`** (8× RTX 3090) : (a) qualité de référence cohere+pyannote
  → 98/100 ; (b) **chemin zéro-token** whisper + Sortformer (téléchargés sans token) + LLM
  embarquée (llama-server lancé, opencode exit 0, corrections réelles) → 74/100, livrables
  SRT/ZIP/DOCX. Piège documenté : un cache HF hôte pré-rempli par un autre utilisateur peut
  casser faster-whisper (`File exists`) — cache vierge OK.
  **Prérequis GPU/VRAM documentés** (`docs/DOCKER.md`, table de compatibilité par génération) :
  GPU compute ≥ 7.5 (Turing) **et ≥ 12 Go** ; SASS sm_75→90 + **PTX sm_90 → JIT** vers Blackwell
  (RTX 50xx/B100/B200, 1er run plus lent) ; Pascal/Volta (< 7.5) exclus ; driver ≥ 525.
  VRAM **non additive** (autonomie load/unload) →
  un seul GPU **~12 Go** suffit (pic = LLM 9B ~10,6 Go ; whisper < 5 Go, sortformer ~3,5 Go,
  séquencés). Le quickstart **aligne `gpu.llm_vram_mb` sur le palier** (12 → 12000) — sinon le
  défaut 60000 (palier 64 Go) faisait refuser l'admission du 9B sur une carte 12-24 Go.
- **Image Docker `:bundled` — modèles embarqués (zéro-download, hors-ligne).** Nouvelle image
  `Dockerfile.allinone-bundled` (variante de l'all-in-one GPU) qui **bake les modèles par défaut
  NON gated** : whisper large-v3 (MIT), Sortformer 4spk (NVIDIA Open Model License), Qwen3.5-9B
  Q5_K_M (Apache-2.0) **et** le modèle de qualité audio SQUIM (torchaudio, ~29 Mo, seul modèle
  encore téléchargé au runtime — désormais baké ⇒ **aucun download au 1ᵉ run**, validé E2E). Couche modèles **avant `COPY . /app`** (un patch de code ne réinvalide pas
  les 12,5 Go). Le mode `--bundled` du quickstart monte le cache HF en **volume nommé `hfcache`
  seedé depuis l'image** (`TRANSCRIA_HF_SOURCE=hfcache`) au lieu du bind du cache hôte → **supprime
  le piège `[Errno 17] File exists`**. Licences de redistribution **vérifiées** ; attributions
  bakées dans **`/licenses/`** (NOTICE + texte intégral de la NVIDIA Open Model License + MIT). Ce
  n'est **pas** « full » : pyannote/Cohere et les paliers LLM > 12 Go restent en opt-in
  (`HF_TOKEN` / `TRANSCRIA_LLM_TIER`). Publication = **build local + push manuel** (~31 Go > disque
  runner CI). Détails : `docs/DOCKER.md` § Image `:bundled`.
- **Preflight GPU du quickstart** (`transcria.deploy.gpu_preflight`) : vérifie **compute capability
  ≥ 7.5 ET VRAM ≥ ~12 Go** via `nvidia-smi` AVANT le build/pull → échec tôt avec message
  actionnable (carte non supportée / VRAM insuffisante) au lieu d'un crash CUDA au 1ᵉ job.

## [0.1.0-beta.5] — 2026-06-26

### Added
- **Profils de traitement** (remplacent le binaire `fast`/`quality`) — jalon vers la 1.0, sur
  retour utilisateurs (le choix binaire bloquait l'adoption). 6 profils nommés (`srt_express`,
  `srt_locuteurs`, `word_rapide`, `word_structure`, `word_corrige`, `dossier_qualite`) + `legacy_fast`
  transitoire. Après l'upload, l'utilisateur choisit un *livrable* sur un curseur ; le portail grise
  les profils non lançables (raison affichée) et présélectionne le plus complet que la config/le
  matériel valident. Implémenté de bout en bout : modèle central (`transcria/workflow/profiles.py`),
  disponibilité backend (`profile_availability.py` + `GET /api/profiles/availability`), circulation
  de `processing_profile_id` (API/exécution via `extra_data.execution`, sans migration), estimation
  VRAM par profil (`estimate_profile_resources` → un profil léger n'est pas bloqué par les ressources
  qu'il n'utilise pas), pipeline piloté par le profil (parité stricte : `dossier_qualite` == ancien
  `quality`, `legacy_fast` == ancien `fast`), exports/qualité gradués (`zip_level`/`docx_level`,
  contrôle qualité léger `quality/light_report.py`). Compatibilité ascendante : un job sans profil
  retombe sur le comportement complet. Cadrage : `docs/archive/PROFILS_TRAITEMENT_WORKFLOW.md`. Restent la
  validation de charge mixte par profil, la granularité du *contenu* DOCX par niveau, la politique
  `api_quality` et des notifications profile-aware.

### Fixed
- **Phases LLM (correction / relecture / résumé) suspendues en mode headless.** `opencode run`
  est non-interactif : la permission `external_directory` (défaut opencode `ask`) se déclenchait
  quand un agent explorait son scratch via `glob`/`grep` (ces outils remontent au dossier parent du
  scratch) ; sans répondeur, l'`ask` suspendait le run → sortie jamais écrite, échec « sans production »
  intermittent (observé sur la phase correction en topologie split). Correctif : `ensure_agent_permissions`
  pose dans `opencode.json` une politique `external_directory` déterministe (`allow` sur l'arbre de
  travail des agents `resolve_agent_work_root`, `deny` ailleurs, jamais `ask`), appliquée aux deux sites
  de provisioning (hôte `scripts/setup_opencode.py`, Docker `deploy/entrypoint.provision_opencode`).
  Règle : en headless, aucune permission opencode ne doit valoir `ask`. Cf. AGENTS.md (AgentWorkspace).
- **STT distant : la transcription rapide du résumé ne lançait pas le moteur à la demande.** Le
  pipeline principal demande au nœud d'assurer le moteur STT (`/engines/ensure`), mais la
  transcription rapide du **résumé** tourne hors de ce pipeline → sur un nœud de ressources frais,
  le moteur cohere n'était jamais lancé et le STT échouait en « connection refused » sans fallback
  (l'utilisateur restait bloqué). `runner._preflight_remote_stt` exécute désormais le même pré-vol
  (admission + `/engines/ensure`, qui attend que le moteur soit sain) avant la transcription rapide
  distante ; un moteur en préparation diffère le job (re-queue), un nœud durablement indisponible
  échoue proprement.
- **Démarrage migrate : « base injoignable » masquait une erreur d'AUTHENTIFICATION.** Quand un
  volume PostgreSQL préexistant a été initialisé avec un autre `POSTGRES_PASSWORD`, l'auth TCP
  échoue alors que le service répond — l'ancien message générique « injoignable » envoyait
  l'opérateur sur une fausse piste réseau. `entrypoint.classify_db_unreachable` rejoue une
  connexion à l'échec et distingue auth / DNS / connexion refusée, avec une remédiation explicite
  (réutiliser le mot de passe d'origine, `down -v`, ou `ALTER USER … PASSWORD`).

### Changed
- **Audit licences / mentions tierces (préalable à une éventuelle image publique).**
  `THIRD_PARTY_NOTICES.md` complété : composants embarqués dans les images Docker (opencode — MIT ;
  ffmpeg — GPL/LGPL via Debian, redistribué inchangé, sources Debian disponibles), copyleft faible
  runtime explicité (`lameenc` LGPLv3, `certifi` MPL-2.0, `text-unidecode` Artistic), lot Apache-2.0
  (transformers/vLLM/NeMo/HF — NOTICE conservé), et modèles téléchargés au runtime (Cohere/pyannote/
  whisper/Qwen — non redistribués, *gated*). **Aucune dépendance GPL/AGPL au runtime** (le code reste
  Apache-2.0 sans contamination ; `pytest-postgresql` LGPLv3 est dev-only, hors images). Pointeur
  ajouté dans la section *License* du README.

## [0.1.0-beta.4] — 2026-06-23

**Durcissement de la concurrence + validation all-in-one Docker.** Re-test des trois topologies
Docker sur installation neuve, puis **campagne de tests de charge (concurrence)** : robustesse validée
(all-in-one 3 jobs ; split jusqu'à 8 jobs, 0 échec serveur, débit qui scale jusqu'au sweet spot ≈ 4 sur
8×RTX 3090). **7 vrais bugs débusqués et corrigés** « comme un utilisateur » (4 de concurrence + 3 du
chemin all-in-one Docker, ci-dessous). Gate : ruff + mypy (arbre), **2 563 tests** verts (~80 %
couverture). Phase `0.x` : l'API, le schéma de configuration et le modèle de données peuvent encore
évoluer jusqu'à `1.0.0`.

**Tests de charge (concurrence) des topologies — `docs/archive/PLAN_TEST_CHARGE.md`.** Campagne de stress
(rafales `test2.mp3`) : all-in-one robuste à 3 jobs ; split robuste **jusqu'à 8 jobs** (0 échec serveur),
débit qui scale 1→4 puis le LLM 27B sature (sweet spot ≈ 4 sur 8×RTX 3090). **4 vrais bugs de
concurrence corrigés** :

### Added
- `scripts/load_test.py` (générateur de charge : N clients en rafale, récap débit/p50/p95) et
  `scripts/load_sampler.py` (échantillonneur GPU / `/capabilities` / métriques vLLM).
- **Capacité d'admission du nœud configurable** : `resource_node.max_concurrent_jobs` (défaut 1),
  annoncée dans `/capabilities`, exploitée par le scheduler — lève le plafond « 1 job » du split.

### Fixed
- **Diarisation : `Cannot copy out of meta tensor` sous concurrence.** `transformers
  from_pretrained(device_map=…)` déclenche `accelerate.init_empty_weights()` (monkeypatch meta GLOBAL
  non thread-safe) qui contamine l'instanciation concurrente de pyannote. → **verrou global
  d'instanciation** `transcria.gpu.model_load_lock` autour des chargements de modèles.
- **opencode se fige sous concurrence.** Base SQLite `opencode.db` partagée entre invocations
  concurrentes → contention du writer. → **`XDG_DATA_HOME` par invocation** (une db par run).
- **LLM d'arbitrage distante sérialisée à tort.** Le verrou LLM de l'allocator (modèle « LLM locale
  mono-GPU ») sérialisait l'accès même à un vLLM distant qui batche → `correction` échouait. → **verrou
  LLM no-op si distant** ; `vram_manager.stop_arbitrage_llm` **no-op si distant** ; admission découplée
  des moteurs in-process sérialisés (diar/voice-embed s'auto-sérialisent, ne bornent plus l'admission).
- **Health-check de la LLM distante faux-négatif sous saturation.** Le probe faisait un test-inférence
  (`/v1/completions`, 60 s) qui se met en file derrière les requêtes réelles et timeout → faux « LLM non
  disponible » + échec dur de `correction`. → pour une LLM **distante**, `/v1/models` = preuve de vie
  suffisante (plus de test-inférence) ; `correction` **gracieuse** (`vram_wait`/re-queue) si la LLM
  distante est transitoirement indisponible (dégradation, pas crash). Local inchangé.

**Re-test de la topologie all-in-one Docker de bout en bout (mêmes correctifs « comme un
utilisateur »).** Le pipeline complet a été rejoué dans le conteneur all-in-one (STT Cohere +
diarisation pyannote auto-placée dans le conteneur, LLM d'arbitrage servie hors image) →
**qualité 97/100, identique au banc de référence**, livrables SRT/ZIP/DOCX. Trois correctifs de
fond pour que les **trois** topologies (all-in-one, frontale, nœud de ressources GPU) fonctionnent
sans bricolage.

### Fixed
- **opencode absent de l'image Docker de base (`transcria:latest`).** Cette image est construite par
  `pip install` (et non par `install.sh`) ; le correctif R9 de beta.3 ne couvrait que les images
  `Dockerfile.worker`/`Dockerfile.resource-node`. Les rôles `scheduler` (compose de base) et `all`
  (all-in-one) exécutent pourtant les phases LLM via opencode → elles échouaient faute de binaire.
  L'image de base installe désormais opencode via l'installateur officiel (comme `install.sh`),
  avec `HOME`/`PATH` du compte de service.
- **`provision_opencode` ignorait `TRANSCRIA_ARBITRAGE_LLM_HOST`.** `vram_manager` (sonde/cycle de vie)
  honore cette variable, mais `opencode_setup.default_base_url` (URL du provider opencode) lisait
  seulement `services.arbitrage_llm_host` → les deux **divergeaient** quand l'hôte d'arbitrage était
  fixé par l'environnement (opencode pointait dans le vide). Résolution désormais **unique et partagée**
  (`opencode_setup.resolve_arbitrage_endpoint` : env > config > `127.0.0.1`), utilisée par les deux.
- **`scripts/verify_split_topology.py` : applicable aux trois topologies.** Les appels `/summary` et
  `/process` sont **synchrones** en rôle `all` (réponse en fin de phase LLM) et enfilés (202) en split :
  le timeout fixe de 60 s (calibré pour l'async) provoquait un faux échec en all-in-one → timeout aligné
  sur le plafond du job. Le plan de contrôle (`--node`/`--arbitrage`) est désormais sautable (vide) pour
  l'all-in-one, qui n'a pas de nœud `:8002`.

## [0.1.0-beta.3] — 2026-06-23

**Topologie répartie (frontale + nœud de ressources) entièrement containerisée et validée de bout
en bout sur fichier son réel.** Banc 8× RTX 3090 : frontale CPU (web + scheduler) → **STT Cohere via
vLLM** + **diarisation pyannote auto-placée sur une carte libre** + **LLM d'arbitrage Qwen3.6-27B-FP8
via vLLM** (tensor-parallel 4, FP8 Marlin sur Ampere) — pipeline complet (transcription, diarisation,
résumé, correction, relecture, exports) produisant SRT/ZIP/DOCX. L'exercice « comme un utilisateur »
a débusqué et corrigé **14 problèmes** (dont plusieurs vrais bugs de fond, ci-dessous). Phase `0.x` :
l'API, le schéma de configuration et le modèle de données peuvent encore évoluer jusqu'à `1.0.0`.

### Added
- **Banc de test « topologie split GPU » entièrement containerisée** (`docker-compose.split-gpu.yml`
  + `config.split.example.yaml`) : frontale CPU + nœud de ressources GPU (diarisation pyannote +
  **STT Cohere via vLLM**) + **LLM d'arbitrage Qwen3.6-27B-FP8 via vLLM** (TP=4, FP8 Marlin), PostgreSQL
  partagé. Images dédiées `Dockerfile.worker` et `Dockerfile.resource-node` construites **en exécutant
  `install.sh`** (l'install est ainsi testée comme un utilisateur), le nœud ajoutant un venv vLLM isolé
  du venv projet (torch cu130). Nouveaux : `scripts/launch_arbitrage_vllm.sh` (lanceur arbitrage vLLM
  portable, flags tool-calling/reasoning Qwen3.6), `scripts/verify_split_topology.py` (vérification E2E :
  plan de contrôle + job son réel), `docs/archive/PLAN_TEST_SPLIT_VLLM.md`.
- **Couverture E2E du profil d'install `resource-node`** (`test_install_resource_node_profile_e2e`) :
  exerce réellement `install.sh --profile resource-node --inference-service` (chemin jusqu'ici non couvert).

### Fixed
- **`install.sh` : nom d'utilisateur du mainteneur codé en dur comme défaut.** `SERVICE_USER="${USER:-admin_ia}"`
  ciblait silencieusement `admin_ia`/`/home/admin_ia` (utilisateur étranger) dès que `$USER` est vide
  (build Docker, cron, certains CI) → opencode et chemins installés au mauvais endroit. Défaut générique
  désormais : `${USER:-$(id -un … || root)}`.
- **LLM d'arbitrage distante ni lancée ni gérée localement.** `vram_manager` sondait/arrêtait/relançait
  la LLM en `127.0.0.1` en **ignorant `services.arbitrage_llm_host`** : en topologie répartie (LLM sur un
  nœud séparé), le worker la croyait absente, tentait un lancement local (échec) et l'admission du
  scheduler différait les jobs à l'infini. `vram_manager` honore désormais l'hôte configuré (sonde HTTP
  distante) et ne gère **pas** le cycle de vie d'une LLM distante (la consomme si saine). All-in-one local
  inchangé.
- **Diarisation : placement GPU figé sur `cuda:0`.** Le moteur de diarisation chargeait pyannote sur
  `cuda:0` (pas de placement « auto »), tombant sur le GPU du LLM en multi-GPU → OOM. Il résout maintenant
  `auto`/`cuda` générique vers la **carte la plus libre** (≥ VRAM requise) au moment du chargement (mêmes
  primitives que SQUIM) ; un index explicite reste respecté, repli CPU sinon.
- **`resource_node.engines[].gpu_mem` ignoré au lancement réel des moteurs STT.** Le superviseur ne
  transmettait pas `gpu_mem` au lanceur → le moteur réservait ~0.85×VRAM quelle que soit la config
  (l'admission, elle, utilisait `gpu_mem`). `gpu_mem` est désormais transmis (`STT_GPU_MEM`).
- **`opencode_runner` : échec dur si `opencode_bin` configuré non résolu.** Ajout d'un repli sur la
  découverte aux emplacements connus (`find_opencode_binary`) quand le binaire configuré ne résout pas
  (config générique, binaire déplacé) — opencode étant installé à un emplacement standard.
- **opencode absent de TOUTES les images Docker → phases LLM impossibles en conteneur** (all-in-one
  compris). Binaire installé **par `install.sh` au build** (image worker) + provider `local` **reconfiguré
  au démarrage** depuis la config montée (`transcria.deploy.entrypoint.provision_opencode`, rôles
  `all`/`scheduler`, best-effort/idempotent). **Corrige aussi l'all-in-one Docker**, sans toucher l'install hôte.

## [0.1.0-beta.2] — 2026-06-21

Cycle de durcissement de l'installation depuis `beta.1`, **validé de bout en bout sur 4
distributions Linux (Ubuntu 22.04/24.04, Debian 12, Fedora 42) × 3 versions Python
(3.11/3.12/3.13)** — apt + dnf, systemd et non-systemd, PostgreSQL 14/15/16 — avec le
pipeline complet STT (Cohere) + diarisation (pyannote) + LLM (résumé / correction / relecture)
au banc de référence (97/100). Phase `0.x` : l'API, le schéma de configuration et le modèle de
données peuvent encore évoluer sans garantie de rétrocompatibilité jusqu'à `1.0.0`.

### Fixed
- **Sélection LLM d'arbitrage qui se sautait silencieusement (régression de la fonte d'`install.sh`).** La phase opencode étant un sous-processus, elle persistait `opencode_bin` dans `config.yaml` mais ne pouvait pas réassigner la variable shell `OPENCODE_BIN` — restée vide → la SECTION 9-bis (palier VRAM, téléchargement GGUF, calibration) se croyait « opencode manquant » et se sautait sur toute machine GPU, même opencode installé (le `doctor` le voyait, masquant le bug). `install.sh` récupère désormais `OPENCODE_BIN` depuis `config.yaml` après la phase, avec validation que le binaire résout réellement. Garde structurel ajouté.
- **Faux « Cohere ASR ABSENT » à l'installation.** La détection ne regardait qu'un répertoire local, alors que `models.cohere_model_path` vaut par défaut un repo id (`CohereLabs/cohere-transcribe-03-2026`) dont les poids vivent dans le cache HF. La détection scrute maintenant aussi le cache HF par repo id (comme pyannote) — fin du faux négatif.
- **`opencode.json` introuvable par doctor quand le service tourne sous un autre utilisateur.** La phase opencode écrit `opencode.json` dans le HOME du `SERVICE_USER` (correct : le service systemd y lit sa config), mais `doctor` résout le chemin via le `~` de l'appelant → faux négatif « provider/modèle non résolu » quand on lance doctor (ou la barrière post-install) sous un utilisateur ≠ `SERVICE_USER`. Correctif : `OPENCODE_CONFIG` (chemin absolu du `opencode.json` réellement écrit) est désormais (a) exporté pour la barrière doctor d'`install.sh` et (b) figé dans `.env` quand opencode est configuré — `start.sh` source `.env` et `doctor`/opencode honorent `OPENCODE_CONFIG`, donc la résolution ne dépend plus du HOME du process.
- **`torchcodec` (décodeur audio de pyannote.audio 4.x) non géré → diarisation cassée en conteneur.** `pyannote.audio>=4.0` exige `torchcodec` (AudioDecoder), absent de `requirements.txt` : il arrivait en transitif depuis PyPI, avec un wheel bâti pour un autre torch/CUDA que celui installé depuis l'index PyTorch → `AudioDecoder` indisponible, diarisation HS (constaté en conteneur). `torchcodec` est désormais installé **depuis le même index que torch** (install native + Dockerfile, comme torchaudio) — wheel apparié à l'ABI/CUDA de torch — et déclaré dans `requirements.txt` (`>=0.12,<1.0`, couplage torchcodec 0.12 ↔ torch 2.12). Le runtime fournit déjà les libs FFmpeg (`apt install ffmpeg`) requises par torchcodec.
- **Mot de passe PostgreSQL commençant par `-` rejeté à l'installation.** `install.sh` passait `--password "$pass"` aux sous-commandes `postgres` / `postgres-bootstrap` ; un mot de passe (généré ou choisi) débutant par `-` était lu comme une option par argparse → `error: argument --password: expected one argument` et install avortée. Passage à la forme `--password="$pass"`, robuste quelle que soit la valeur. (Corrige aussi une intermittence du filet E2E quand le mot de passe aléatoire commençait par `-`.)
- **Installation opencode cassée (404) — délégation à l'installateur officiel.** L'install téléchargeait un binaire « nu » `…/releases/latest/download/opencode-linux-x64`, mais l'asset GitHub est désormais une **archive** versionnée par cible (`opencode-linux-x64.tar.gz`, variantes `-musl` / `-baseline`) → le lien direct renvoie 404. On délègue maintenant à l'installateur officiel (`curl -fsSL https://opencode.ai/install | bash`, `HOME` forcé sur le répertoire cible) : il choisit le bon asset, l'architecture (x64/arm64), la libc musl et la **variante AVX2 baseline** — sans laquelle le binaire standard plante en *illegal instruction* sur un CPU/VM sans AVX2. Repli manuel mis à jour (commande officielle + npm/bun/brew). Doc `INSTALL.md` corrigée (les deux blocs au lien mort).
- **Plantage cryptique quand `python3-venv`/`ensurepip` manque.** Sur Debian/Ubuntu, `python3` est présent mais le module venv (`ensurepip`) est un paquet séparé : `python -m venv` échouait alors avec « ensurepip is not available », au milieu de l'install. `install.sh` vérifie maintenant en amont (`check-venv`) et s'arrête proprement avec `apt install python3-venv` avant le plantage (sauté en `--skip-deps`). `curl` (téléchargement opencode) est ajouté aux binaires optionnels signalés. Prérequis documentés dans `INSTALL.md`.

### Changed
- **`install.sh --non-interactive` installe opencode automatiquement** quand le profil requiert le LLM (auparavant : non installé faute de confirmation possible → phases LLM indisponibles). En interactif, la confirmation reste demandée ; un échec de téléchargement dégrade proprement (instructions manuelles, l'install ne plante pas).
- **Bootstrap PostgreSQL local idempotent.** Relancer `install.sh --postgres` sur une base déjà provisionnée tentait quand même le bootstrap privilégié (réécriture `pg_hba.conf`) → `PermissionError`. La phase sonde désormais d'abord la connexion applicative : si la base est joignable, tout le bootstrap privilégié est sauté (« déjà provisionnés »), sans appel `sudo`. Sinon, comportement inchangé.
- **Téléchargement Cohere via le CLI `hf` (fin de la dépendance au déprécié `huggingface-cli`).** La détection du CLI de téléchargement Cohere ne cherchait que `huggingface-cli` (déprécié) et utilisait `--local-dir-use-symlinks False` (supprimé des versions récentes / absent de `hf`). Préfère désormais `hf` (repli `huggingface-cli`) et abandonne le flag déprécié ; commandes manuelles d'`INSTALL.md` alignées sur `hf download`.

## [0.1.0-beta.1] — 2026-06-20

Première version taguée — **bêta**. Le produit est fonctionnel et couvert par 2 500+ tests
(CI verte : ruff, mypy, pytest complet sur PostgreSQL, couverture ~80 %), avec trois
topologies de déploiement (tout-en-un, frontale web + scheduler, nœud de ressources GPU)
et un déploiement conteneurisé validé de bout en bout sur GPU (cf. `docs/DOCKER.md`).
Évaluez/pilotez ; ne pariez pas la production sans votre propre validation.

L'ensemble des entrées ci-dessous (jusqu'à la précédente section non taguée) constitue le
contenu de cette première release.

### Fixed
- **Sonde de disponibilité LLM unifiée : « prêt » = modèle CHARGÉ et générant, pas « port ouvert ».** llama.cpp ouvre le port et répond à `/v1/models` **avant** d'avoir fini de charger le modèle (les complétions renvoient alors 503 « loading ») : un modèle volumineux à froid (ex. Q8 64 Go, ~30 s de chargement) pouvait être déclaré « prêt » alors que le 1ᵉʳ appel réel échouait. De plus, **deux sondes divergentes** coexistaient : `_port_utils.is_port_open` (la primitive partagée par `vram_manager` post-lancement / réutilisation et `llm_backend`) testait une complétion avec `max_tokens: 5` **et `text` seul** — le **piège des modèles reasoning** (premiers tokens dans `<think>` → `text` vide → faux négatif jusqu'au timeout, incident du 11/06/2026), alors que `ensure_arbitrage_llm_ready` avait, lui, une sonde correcte mais distincte. Unifié en une **source unique testée** : fonction **pure** `generation_confirmed(body)` (preuve de génération = texte **ou** `reasoning_content` **ou** ≥1 token généré, couvrant complétion/chat et modèles reasoning) ; `is_port_open` l'utilise avec un `max_tokens` sûr et traite un 503 comme « pas encore prêt » ; `ensure_arbitrage_llm_ready` réutilise la même fonction (fin de la divergence). 13 tests (`tests/test_port_utils.py`) dont le cas reasoning-seul et le 503-loading.

### Changed
- **Message d'échec du résumé différencié par CLASSE de panne (au lieu d'un message générique trompeur).** Quand le résumé LLM échoue, deux causes aux corrections OPPOSÉES étaient confondues sous « transcript trop long, modèle ou prompt » : (1) **erreur opencode** — opencode n'a pas pu appeler la LLM (modèle non résolu, serveur en erreur, binaire absent, timeout ; `success=False`) → diagnostic config/infra ; (2) **production vide** — opencode a fini (exit 0) mais n'a émis aucun texte → piste transcript/prompt. `OpenCodeRunner.run()` **récupère désormais le message de l'événement d'erreur opencode sur stdout** (ex. « UnknownError: Unexpected server error ») — auparavant l'erreur restait vide car elle n'est pas sur stderr. `run_summary` propage un `_failure_kind` (`opencode_error`/`empty_output`), porté jusqu'à la route via `summary_llm_error_kind` ; la route choisit le bon message — la classe `opencode_error` renvoie vers **`transcria doctor`** (résolution du modèle) plutôt que vers « raccourcir le transcript ». 3 tests (reproduction de l'événement d'erreur sur stdout + classification des deux classes).

### Added
- **Docker GPU : E2E réel validé + activation hôte reproductible + chemin testeur sans token.** Suite directe de la validation GPU : (1) **E2E complet en conteneur** sur `tests/test2.mp3` (`--mode quality --skip-llm`, HF_TOKEN + cache HF monté) — STT Cohere + diarisation pyannote **sur GPU** → 29 segments, 2 locuteurs, SRT 2630 c., score qualité 97/100 ; (2) `scripts/setup_docker_gpu.sh` — activation hôte **idempotente** de l'accès GPU Docker (installe `nvidia-container-toolkit` apt/dnf, génère la spec CDI, vérifie qu'un conteneur voit le GPU ; mode `--check`) — **volontairement hors `requirements.txt`** (deps Python) **et hors `install.sh`** (installateur natif), car c'est une config de l'hôte Docker ; (3) compose `all-in-one` câblé pour transcrire réellement (`HF_TOKEN`, cache `HF_CACHE_DIR`→`/hf`, `HF_HUB_OFFLINE=0` — `cohere_transcriber` force l'offline par défaut, à lever en conteneur pour la 1re résolution d'un modèle gated) ; (4) `docs/DOCKER.md` — section **Prérequis** : script GPU + matrice « test rapide whisper (non gated, sans token) vs Cohere (gated, token requis) », acceptation des conditions du modèle, et statut de validation E2E. Réponses aux deux frictions utilisateur : *« comment un testeur active le GPU »* (script dédié) et *« comment gérer le modèle gated »* (token documenté + alternative whisper sans token).
- **Déploiement Docker GPU validé + tout-en-un une commande (P5).** Le volet Docker passe de « CPU validé / GPU documenté » à **GPU validé de bout en bout**. Nouveau rôle **`all`** (tout-en-un : UI web + scheduler + inférence GPU in-process) dans `transcria/deploy/entrypoint.py` (commande `python app.py --role all --host … --port …`, PostgreSQL requis) — le plus simple pour qu'un utilisateur **teste** le projet dans un seul conteneur. Profil compose **`gpu`** : service `all-in-one` avec réservation GPU par **CDI** (`devices: ["nvidia.com/gpu=all"]`), `docker compose --profile gpu up` → db → migrate → all-in-one. `docs/DOCKER.md` complété avec les instructions GPU **réellement validées** : activation hôte (`nvidia-container-toolkit` + `nvidia-ctk cdi generate`), syntaxe CDI `--device nvidia.com/gpu=…` (le `--gpus all` échoue sur cet hôte → « AMD CDI spec not found »), build `TORCH_INDEX_URL=cu130`, et le caveat serveur de dev pour `all`. **Vérifié sur 8× RTX 3090 / driver 580 / Docker 29** : image CUDA (torch 2.12+cu130) `torch.cuda` + matmul GPU en conteneur ; `resource-node` (`/health` 200, `/capabilities` énumère la RTX 3090) ; tout-en-un GPU (`/health` 200 sur 7870, GPU vu). 3 tests unitaires supplémentaires pour le rôle `all` (commande, garde PostgreSQL). Non couvert : un job réel STT+diarisation+LLM de bout en bout (boot + accès GPU prouvés ; modèles/LLM = dépendances montées/externes).
- **Déploiement Docker (P5) — entrypoint par rôle + image multi-étages + compose + docs.** Socle de la conteneurisation, réutilisant les invariants des profils sans jamais lancer `install.sh` comme entrypoint applicatif. `transcria/deploy/entrypoint.py` (`python -m transcria.deploy.entrypoint <role>`) : rôles `web`/`scheduler`/`resource-node`/`migrate` avec les commandes fidèles aux unités systemd (`gunicorn wsgi:app`, `python app.py --role scheduler`, `gunicorn inference_service:create_app()`, `alembic upgrade head`) ; **PostgreSQL obligatoire** (SQLite refusé) pour les rôles à base applicative, `resource-node` (nœud GPU) sans base ; **`migrate` en job one-shot** (les serveurs n'auto-migrent pas) ; attente de la base au démarrage via la **sonde de la phase PostgreSQL** (SQLAlchemy/psycopg, sans `psql`) ; `exec` qui remplace le process (PID 1 hérite des signaux) ; sonde DB + exec injectables. `Dockerfile` multi-étages (venv builder → runtime mince ; `TORCH_INDEX_URL` CPU par défaut, override CUDA pour le nœud GPU), `.dockerignore` (ni venv/secrets/artefacts), `docker-compose.yml` (db *healthy* → `migrate` one-shot → `web`+`scheduler` ; volumes config/.env/jobs/models ; secrets par env) validé au niveau schéma (`docker compose config`). `docs/DOCKER.md` : schéma cible, matrice des variables, procédures de démarrage et de rollback, nœud de ressources GPU, LLM externe. 16 tests unitaires (`tests/test_deploy_entrypoint.py`). Le `docker build`/`compose up` réel (images PyTorch lourdes) reste l'étape de validation opérateur.

### Changed
- **Installateur Python `transcria.installer` : résumé final fondu — `install.sh` clos (plus aucune logique ni rendu métier).** La SECTION 12 (en-tête du profil, bilan des modèles IA, base de données, valeurs `CHANGE-ME` restantes, commandes de démarrage) passe dans `summary_phase.apply_summary(plan)` : une seule invocation `python -m transcria.installer.cli summary` au lieu des ~6 sous-processus de rendu que le shell enchaînait, le décompte des `CHANGE-ME` étant fait en process (`count_text_occurrences`). Réutilise les renderers déjà testés (`install_profiles.render_profile_summary_text`/`render_profile_next_steps_text`, `install_models.render_model_summary`, `install_summary.render_database_summary`/`render_configuration_summary`). Nouvelle méthode `Console.write()` (texte verbatim, sans tag). Wrappers shell morts supprimés (`print_profile_text`, `print_model_summary`, `print_database_summary`, `print_configuration_summary`). 5 tests unitaires (profils web/resource-node, décompte CHANGE-ME, config absente, drapeaux LLM) ; filet E2E vert (résumé exercé de bout en bout) ; 4 tests structurels mis à jour. **Bilan du chantier** : `install.sh` est passé de ~1728 à ~1180 lignes et ne contient plus que le bootstrap (prérequis, interpréteur, venv), l'orchestration interactive et les délégations vers les 8 sous-commandes de `transcria.installer.cli` (python-env, config, config-proxy, opencode, postgres, postgres-bootstrap, systemd, summary) — toute la logique métier vit dans des modules Python testés à dépendances injectables.
- **Installateur Python `transcria.installer` : bootstrap PostgreSQL local privilégié fondu — dernière logique métier sortie du shell.** Le provisionnement d'une PostgreSQL *locale* (réécriture de `pg_hba.conf` pour l'auth TCP par mot de passe, création idempotente du rôle et de la base — UTF8 imposé via `template0`, repli locale C —, reload du service) passe dans `postgres_phase.apply_postgres_bootstrap(plan)`. Tout transite par l'identité système `postgres` (`sudo -u postgres` / `runuser`), passée en **préfixes injectables** (`admin_psql`, `admin_pg_hba_rewrite`, `reload_service`) ; le SQL réutilise les renderers audités de `transcria.install_postgres` (`render_role_sql`, `render_database_sql`, `rewrite_pg_hba_file`, `render_pg_hba_rewrite_result`). `install.sh` délègue via `python -m transcria.installer.cli postgres-bootstrap` ; helpers shell morts supprimés (`pg_admin_psql`, `pg_admin_python_module`, `pg_state_query`). **Couverture** : ce chemin n'est pas exercé par le filet E2E (qui utilise `--pg-existing`), mais 9 tests unitaires couvrent l'orchestration (pg_hba changé/inchangé/échec/invalide, rôle ok/ko, base existante/créée/repli-C/double-échec) **et un test d'intégration crée réellement le rôle + la base sur le cluster PostgreSQL éphémère** (admin_psql injecté en superuser) — retirant la dépendance à un harnais privilégié. ⇒ toute la logique métier de `install.sh` est désormais fondue dans `transcria.installer` ; ne restent en shell que le bootstrap (prérequis, choix interpréteur, activation venv), les invites interactives et le résumé final. 4 tests structurels mis à jour.
- **Installateur Python `transcria.installer` : bloc proxy d'entreprise fondu (fin de la SECTION 6).** La persistance du proxy dans `.env` (détecté côté shell, indispensable car le service systemd n'hérite pas de l'environnement du shell → sinon les téléchargements de modèles *pendent*) passe dans `config_phase.py` (`apply_proxy(plan)`). Le **gate** reste en shell (il lit l'environnement de l'installateur : `https_proxy`/`HTTPS_PROXY`/…) ; la **décision** (déjà-présent via `has_any_env_key`, confirmation interactive, écriture des 3 variables + `chown` best-effort vers l'utilisateur de service) est déléguée. Non-interactif → persiste (fidèle à `ask_yn`, non appelé dans ce mode) ; confirmation et chown injectables. `install.sh` délègue via `python -m transcria.installer.cli config-proxy` ; plus aucun `has-any`/`env_set`/`ask_yn` inline pour le proxy. 5 tests unitaires (présent/non-interactif/confirmé/refusé/chown-root) ; filet E2E vert ; 1 test structurel mis à jour. Dernière mécanique `.env` interactive sortie du shell — l'écriture de `.env` est désormais entièrement portée par Python.
- **Installateur Python `transcria.installer` : 5ᵉ phase fondue — services systemd.** L'orchestration de la SECTION 11 d'`install.sh` (construction du plan d'unités du profil, avertissement legacy en déploiement split, préparation/chown des répertoires de logs, rendu depuis les templates versionnés, installation privilégiée — copie + `daemon-reload` + `enable`, ou écriture d'un fichier `.adapted` quand `sudo` manque) passe dans `transcria/installer/systemd_phase.py` (`apply_systemd(plan)`). La logique métier (plan, rendu, `install_rendered_unit`) vit déjà dans `transcria.install_systemd` (fonctions pures, runner injectable) : la phase l'appelle **en process** au lieu de la piloter via des lignes `|` reparsées par le shell (fin de la boucle `--unit-plan`/`--kind`/`--install-unit`). Opérations système toutes **injectables** (systemctl `is-enabled`, chown récursif, existence d'utilisateur, création de répertoires via `transcria.install_paths`). La section « Services systemd » n'est affichée que si le plan n'est pas vide (fidèle au shell). `install.sh` délègue via `python -m transcria.installer.cli systemd` (python du venv) en transmettant `--have-sudo`/`--have-systemctl`/profil. Helper shell mort `log_systemd_event` supprimé. 8 tests unitaires (systemctl/chown/user/runner injectés, branches sudo et `.adapted`, sans systemd ni `/etc`) ; filet E2E vert (exerce le câblage avec `--no-service` → plan vide) ; 3 tests structurels `install.sh` mis à jour.
- **Installateur Python `transcria.installer` : 4ᵉ phase fondue — base PostgreSQL (chemin post-connexion).** La queue de `_setup_postgres` (SECTION 6.5 d'`install.sh` : test de connexion, garde d'encodage UTF8, écriture du DSN dans `.env`, détection d'état schéma/données/version Alembic, décision + exécution Alembic — `keep`/`upgrade-existing`/`create` avec reconstruction locale privilégiée en repli —, et migration SQLite→PostgreSQL) passe dans `transcria/installer/postgres_phase.py` (`apply_postgres(plan)`). **Choix tourné Docker** : la détection d'état et le test de connexion passent par **SQLAlchemy/psycopg** (dépendance dure de l'app) au lieu du client `psql` — le chemin « base existante / distante » n'exige donc plus le binaire `psql` (seul le bootstrap local, resté en shell, en dépend). Dépendances injectables : lectures DB (`query`), `alembic_upgrade`, `admin_psql` (DROP/CREATE SCHEMA privilégié du rebuild local), `migrate` (réutilise `run_sqlite_migration`), `confirm` interactif, `chown`. Messages repris au mot près de `transcria.install_postgres` (texte audité). Le **bootstrap local privilégié** (réécriture `pg_hba.conf`, création rôle/base via `sudo -u postgres`, reload du service) reste volontairement en shell — identité système, non couvert par le filet E2E ; `install.sh` délègue le reste via `python -m transcria.installer.cli postgres` (python du venv, import différé) en passant l'identité psql privilégiée pour le rebuild (`--admin-psql`). Helpers shell morts supprimés (`pg_app_psql`, `build_pg_dsn`, `_do_pg_migrate`, les nested `log_postgres_alembic_event`/`log_sqlite_migration_event`/`log_postgres_schema_action_event`). **Chemin entièrement exercé E2E** via `--pg-existing` (profils web/scheduler) + 10 tests unitaires (DB/alembic/psql-privilégié/migration/prompt injectés, sans base réelle) ; tests structurels `install.sh` mis à jour (délégation + « plus aucune mécanique inline »).
- **Installateur Python `transcria.installer` : 3ᵉ phase fondue — opencode (détection / installation / configuration du provider).** La SECTION 9 d'`install.sh` passe dans `transcria/installer/opencode_phase.py` (`apply_opencode(plan)`) : détection du binaire, installation interactive si absent, configuration du provider local via `setup_opencode.py`. Réutilise en process les primitives de `transcria.install_opencode` (détection, install réseau, PATH, `chown` best-effort) + son texte audité ; dépendances injectables (runner sous-processus, `confirm` interactif, `chown`, **`detect`** — ce dernier rendant la phase indépendante du PATH réel de la machine). `install.sh` délègue via `python -m transcria.installer.cli opencode` (sous le python du venv, import différé). Helpers shell morts `opencode_helper` et `log_opencode_setup_event` supprimés. Le filet E2E force désormais `HOME=<sandbox>` pour que la config provider s'écrive dans le bac à sable, jamais dans le `~/.config/opencode` réel (étanchéité). 5 tests unitaires (réseau/sous-processus/prompt/chown injectés) ; 4 tests structurels de `install.sh` consolidés.
- **Installateur Python `transcria.installer` : 2ᵉ phase fondue — configuration (config.yaml + .env + secrets + rôle runtime).** Le cœur déterministe de la SECTION 6 d'`install.sh` (génération `config.yaml` via `bootstrap_config.py` avec sauvegarde si `--force`, init `.env`, `TRANSCRIA_SECRET`, `runtime.role`/`TRANSCRIA_ROLE`, `TRANSCRIA_INFERENCE_API_KEY`) passe dans `transcria/installer/config_phase.py` (`apply_config(plan)`, runner injectable). `install.sh` délègue via `python -m transcria.installer.cli config` lancé **sous le python du venv** (PyYAML + dépendances projet) ; le `cli` importe la phase en **lazy import** pour que la phase `python-env` (pré-venv, interpréteur système) ne charge jamais PyYAML. Le bloc proxy d'entreprise (interactif + `chmod`/`chown` privilégié) reste volontairement en shell. Messages repris au mot près de `transcria.install_summary` (texte audité). Helper shell mort `env_ensure_secret` supprimé. Comportement préservé (dont l'écriture du rôle même sur un `config.yaml` conservé). 5 tests unitaires (`tests/test_installer_config_phase.py`, bootstrap simulé par runner injecté) + filet E2E vert + 3 tests structurels de `install.sh` mis à jour.
- **Installateur Python `transcria.installer` : début de la fonte de `install.sh` (P2/§3.2) — 1ʳᵉ tranche = environnement Python (venv + PyTorch + dépendances).** `install.sh` portait encore l'orchestration des SECTIONS 2-4 (création venv, `pip --upgrade`, plan PyTorch + `pip install` CPU/CUDA, `requirements.txt`) en shell. Nouveau package `transcria/installer/` (`console.py` : rendu `[OK]/[INFO]/[WARN]/[ERROR]` fidèle au shell, ANSI auto-désactivé hors TTY ; `python_env.py` : `apply_python_env(plan)` à **runner de sous-processus injectable** ; `cli.py` : `python -m transcria.installer.cli python-env …`). `install.sh` ne garde que le bootstrap minimal (choix de l'interpréteur système + activation du venv produit) et délègue la phase. **Comportement préservé à l'identique** : le venv est créé avec l'interpréteur **système** (`PYTHON_BIN` n'est jamais re-pointé vers le venv dans `install.sh`), la détection PyTorch s'appuie donc sur ce même interpréteur (via `install_torch.build_install_plan`), et les `pip` ciblent explicitement le `python` du venv (équivalent du `pip` activé). Vérifié de bout en bout par le filet E2E (`install.sh --profile web|scheduler` toujours vert) + 15 tests unitaires sans réseau ni venv réel (`tests/test_installer_python_env.py`, `tests/test_installer_console.py`) couvrant skip-deps (venv requis), venv neuf/réutilisé, PyTorch CPU/CUDA/déjà-installé/skip, requirements. 4 tests structurels de `install.sh` mis à jour (ils épinglaient l'implémentation shell désormais déléguée).

### Added
- **Filet d'intégration E2E de l'install par profil + deux primitives alignées Docker (`--skip-deps`, `--pg-existing`).** La refonte `install:` (15 modules Python, ~5000 lignes de tests) testait exhaustivement les *briques* et le rendu `--plan`, mais **aucun test n'exécutait une install assemblée** : personne n'avait prouvé que `install.sh --profile web` produit une frontale qui démarre. Nouveau `tests/test_install_e2e.py` : exécute *réellement* `install.sh --profile web|scheduler` dans un bac à sable (venv + package symlinkés ; `scripts/`, `configs/`, `alembic/`, templates **copiés** pour interdire toute écriture vers le dépôt) contre une PostgreSQL éphémère, puis vérifie `config.yaml`/`.env` générés, DSN écrit, Alembic appliqué, `doctor --profile` vert, et **aucune fuite** vers le dépôt versionné (diff porcelaine avant/après). Borné par conception (étapes lourdes/privilégiées désactivées), il a immédiatement révélé deux manques d'intégration — comblés en même temps, et tous deux **alignés Docker** : (1) `--skip-deps` — environnement Python déjà provisionné (couche build Docker, venv existant) : ne crée pas de venv, ne lance aucun `pip` (implique `--no-torch`) ; (2) `--pg-existing` — rôle et base déjà provisionnés (PostgreSQL conteneur/service séparé, base distante, profil `migrate`) : écrit le DSN + applique Alembic **sans bootstrap privilégié** via `sudo postgres` (et lève la garde `sudo-missing` qui sinon avorte l'install en environnement non privilégié). Le harnais est paramétré par profil pour servir de socle aux futurs smokes de build Docker (P5). 2 contrats `--plan` supplémentaires (`tests/test_install_script.py`) verrouillent l'acceptation des deux flags sans PostgreSQL.
- **`transcria doctor` : contrôle statique de résolution du modèle opencode (GPU-free) — attrape la panne « aucun texte produit » à l'install, plus au 1ᵉʳ résumé.** Le pipeline lance `opencode run --model <workflow.arbitration_llm.model_id>` (ex. `local/arbitrage`) ; si le provider opencode n'expose **aucune clé de modèle** portant ce nom, l'appel échoue silencieusement par « aucun texte produit après 3 tentatives » — diagnostiqué seulement en prod (incident du 16/06/2026 : la config opencode du service keyait le modèle `qwen3-35b-arbitrage` alors que le pipeline demandait `arbitrage`, après une config écrite à la main au lieu de `setup_opencode.py`). Le smoke `--llm-smoke` l'aurait vu mais il est opt-in, démarre la LLM et consomme de la VRAM. Nouveau `check_opencode_model_resolution` : **lit statiquement** `~/.config/opencode/opencode.json` (résolution `OPENCODE_CONFIG`/XDG) et vérifie que `provider.<provider>.models` contient la clé issue du `model_id` de `config.yaml` — FAIL listant les modèles réellement exposés + hint `scripts/setup_opencode.py` (qui régénère `provider.local` selon le contrat d'alias générique). Branché dans le préflight par défaut (ni GPU, ni LLM, ni effet de bord). 7 tests (dont la reproduction du décalage de clé) ; validé en live (config réparée → OK, sauvegarde de l'état cassé → FAIL).
- **Qualification du binaire `llama-server` (version réelle / bibliothèques / CUDA) — fin des échecs silencieux au runtime.** L'install ne faisait que *trouver* un binaire (3 chemins en dur, premier exécutable gagné) sans vérifier qu'il **chargerait** nos modèles — trois trous : (1) **version** : les archis `gated-delta`/`gemma4` (profils 12→64 Go) exigent llama.cpp ≥ b9630, mais un binaire trop vieux échoue *silencieusement* (« unknown model architecture ») ; PIÈGE découvert : le numéro de `--version` est **non fiable** — un binaire **réellement b9632** compilé depuis un clone git se déclare `version: 579` (compteur de build faux). (2) **bibliothèques** : un build maison résout ses `.so` par RPATH (env conda) — env déplacé/supprimé ⇒ `ldd` « not found » ⇒ le serveur ne démarre pas, alors que le fichier est bien exécutable (mode d'échec le plus courant). (3) **recherche étroite** : `/opt`, `~/ik_llama.cpp`, envs conda non trouvés. Nouveau module **pur** `transcria/gpu/llama_runtime.py` (parseurs `--version`/`git describe`/`ldd`, `evaluate_runtime`) : résout la **vraie version via l'arbre git** (source autoritaire) et ne traite le self-report que comme signal *mou*. **`critical` est réservé à ce qui empêche le binaire de DÉMARRER** : seules les **libs manquantes** y donnent (indépendant du modèle — RPATH/conda cassé). **Toute version trop basse n'est qu'un avertissement** — confirmée par git *ou* self-report — car le besoin ≥ b9630 est **relatif au modèle chargé** (les archis gated-delta/gemma4 l'exigent ; un autre modèle tourne sur une version plus vieille) et de toute façon **rien n'est bloquant** (l'install signale mais propose toujours le binaire ; le check ne fait qu'afficher). Build CPU-only ⇒ avertissement. Un fork au schéma de versions distinct (ik_llama : tags `tNNNN`, pas de `bNNNN`) n'est jamais pénalisé pour l'absence de `bNNNN`. CLI `scripts/detect_llama_server.py` (recherche élargie, sorties human/shell/json, codes 0/2/1) : branché dans `install.sh` (repli défensif sur l'ancienne boucle) et ajouté en fin de `scripts/check_arbitrage_llm.sh`. Escape-hatch `LLAMA_LD_LIBRARY_PATH` honoré par les 6 profils (`scripts/arbitrage_profiles/`) pour un env de libs non standard. Logique **entièrement testée sans binaire ni GPU** (`tests/test_llama_runtime.py`, dont le piège b9632→579 et la primauté de `git describe`).
- **Planification du placement LLM par carte (fin du choix « à la somme ») + contrôle de calibration mesuré.** L'install choisissait le palier sur la VRAM **totale** (`recommend_llm_tier(GPU_VRAM_TOTAL_MB)`) puis appliquait un profil au placement **figé** (mono-GPU pour 12/16/24, split fixe `[0,1]`/`[0,1,2]` pour 32/48/64) — ce qui OOM sur les topologies courantes : *2× 8 Go* (palier 16 mono sur une carte de 8), *cartes hétérogènes* (8+24 → split égal 15,8 Go sur la carte de 8), *1× 5090* (palier 32 splité sur une seule carte), ou *2× 5090* (palier 64 écrit `[0,1,2]` pour 2 cartes). Nouveau module **pur** `transcria/gpu/llm_placement.py` : table d'**empreintes mesurées** par palier (poids + KV au contexte + compute, cf. `docs/archive/BENCH_LLM_PALIERS.md`) et logique qui choisit **le plus grand palier réellement plaçable** sur la topologie réelle (vérifie chaque carte, mono ou split égal, marge plancher 1,5 Go calée sur le bench), **jamais un placement qui OOM** ; sinon « transcription brute » avec un **indice actionnable** (« vos 2 cartes hébergeraient le modèle 16 en split, profil --tensor-split personnalisé requis »). `install.sh` s'appuie dessus (repli défensif sur la table par somme si le planner échoue) et écrit la **vraie calibration par carte** (`llm_vram_mb` / `llm_gpu_indices` / `llm_vram_mb_per_gpu`) via `transcria/config/gpu_calibration.py` (round-trip **ruamel**, atomique, préserve commentaires/secrets — là où le `sed` de `switch_arbitrage_llm.sh` échouait silencieusement sur les listes YAML par blocs). CLI `scripts/plan_llm_placement.py` (`plan` / `verify`) : `verify` **mesure** la VRAM réellement consommée par carte (nvidia-smi, ancrage UUID) et la compare au déclaré → signale dérive (calibration périmée), marge critique (OOM imminent, ex. quant Q4_K_M @0,2 Go), carte déclarée inutilisée, débordement hors placement ; greffé en fin de `scripts/check_arbitrage_llm.sh` (au passage : bug `max_tokens: 5` corrigé — un modèle *reasoning* dépense ses premiers tokens dans `<think>`, `text` restait vide et concluait à tort à une panne). Logique **entièrement testée sans GPU** : `tests/test_llm_placement.py` rejoue tout l'univers des cartes NVIDIA (mono / homogène / hétérogène / archis anciennes) + l'évaluateur de calibration ; `tests/test_gpu_calibration_writer.py` garantit le round-trip non destructif (98 % de couverture sur les deux modules).
- **Bench Phase B (vocabulaire technique / temps / VRAM) + palier 24 Go re-tranché.** Nouvel axe de bench sur un **audio technique local (~17 min)** mesurant la **fidélité des noms propres déformés par la STT**, le **temps de traitement** et la **VRAM réelle** — en plus de la qualité. Résultats clés (cf. `docs/archive/BENCH_LLM_PALIERS.md` § Phase B) : (1) **le temps n'est pas monotone avec la taille** — un dense 12B (Gemma) est **5× plus lent** qu'un MoE 35B-A3B ou un hybride SSM 9B ; (2) le **score qualité (100/100) est structurel et aveugle à la fidélité sémantique** → lecture humaine indispensable ; (3) le KV du 35B (Gated Delta Net) est négligeable → budget VRAM dicté par les poids. **Palier 24 Go : Gemma 4 12B écarté** (5× plus lent, régressions de correction, rapport en anglais) → remplacé par **Qwen3.6-35B-A3B UD-IQ4_NL_XL** (profil `24gb_qwen3.6-35b-a3b-iq4nl-xl.sh`) : même modèle de référence en 4-bit i-quant, qualité de référence sur **1 carte 24 Go** (~19 Go @256K). 4 quants testés (Q3_K_XL écarté = spirale agentique ; Q4_K_M écarté prod = OOM @256K) ; aucun quant ne compense la latence du 35B mono-GPU (~2,5× le Q6 réparti sur 2 GPU). `install.sh` (table palier 24) mis à jour.
- **Sélection automatique de la LLM d'arbitrage selon la VRAM (install.sh) + profils par palier portables + bench Phase A.** `install.sh` détecte la VRAM GPU totale, **recommande le palier** (12/16/24/32/48/64 Go), propose de **télécharger le GGUF adapté** (client `hf`, repli `huggingface-cli` ; table repo/fichier vérifiée chez `unsloth`) puis **bascule** dessus via `switch_arbitrage_llm.sh` ; < 12 Go → transcription brute annoncée. Les 6 profils `scripts/arbitrage_profiles/<palier>_*.sh` sont rendus **portables** (`${MODELS_DIR:-…}`, `${LLAMA_SERVER:-…}` — l'install pose les défauts machine). **Modèles retenus (validés par lecture humaine, cf. `docs/archive/BENCH_LLM_PALIERS.md`)** : 12 Go Qwen3.5-9B Q5_K_M (192K), 16 Go Qwen3.5-9B Q6_K, 24 Go Gemma 4 12B Q6_K, 32 Go Qwen3.6-27B Q5_K_M (192K), 48/64 Go Qwen3.6-35B-A3B (Q6/Q8, référence). Bench Phase A (test2.mp3) : le LFM2.5-8B (12 Go) échoue le workflow agentique → **remplacé** par Qwen3.5-9B Q5 ; le Gemma 26B-A4B **Q4_K_M** émet des artefacts (glyphes/JSON cassés) → **remplacé** par Qwen3.6-27B Q5 (niveau référence) ; Q6 ≈ Q8 sur le 35B. Contextes 12/32 Go calés à **192K** (mesuré : ≥1 Go VRAM libre). Au passage : `CUDA_HOME` des profils aligné sur la CUDA réelle (13.1 ; le binaire embarque un RPATH vers ses libs).

### Changed
- **Prompts LLM v3.0 (les trois) : refonte rédactionnelle sans perte de règles — le cœur du pipeline préparé au multi-LLM** (sauvegardes v2 : `configs/prompts/backup_v2/`). Constat de l'audit : la hiérarchie des valeurs était implicite dans le « volume sonore » (majuscules, répétitions), qui récompensait la procédure plutôt que la fidélité — un modèle fort (Qwen) reconstruit la hiérarchie, un modèle moyen suit le volume (vérifié : Ministral a respecté les règles bruyantes et violé le verbatim, règle discrète). v3 : (1) **contrat de priorités en tête de chaque prompt** (« en cas de conflit, la règle la plus haute gagne ») — fidélité verbatim / zéro invention deviennent les règles les plus saillantes, les majuscules leur sont réservées ; (2) **consigne subagent citable** (bloc à recopier dans le prompt du subagent @general — qui est un appel de prompt opencode) : fin de l'ambiguïté du « tu » qui basculait entre agent principal et subagents ; (3) **renumérotation propre** (fin des §4bis/§8b/étape 4b — cicatrices d'accrétion) ; (4) gabarits de sortie **inchangés au caractère près** (alignés sur les parseurs réels : `**Titre suggéré :**` deux-points dans le gras, `SPEAKER_XX [label] : rôle`, séparateurs `|`/`;`/`||`, bloc JSON 8 champs — inventaire complet du code effectué avant réécriture) ; (5) exigence « haute qualité » conservée partout et opérationnalisée quand possible (6-12 paragraphes pour 1-2 h). AUCUNE règle v2 supprimée (balayage anti-perte de ~100 règles-clés exécuté) ; mécanismes éprouvés intacts (délégation @general, blocs 80/100, grep de re-ancrage, cumulatif, stagnation, ratio). Relecture finale : contenu v1.0 conservé quasi tel quel + contrat. 3 tests d'intégrité réécrits sur l'intention (ils épinglaient les numéros de section fragiles). À valider en réel sur test2.mp3 avec Qwen avant tout test de palier.

### Fixed
- **Admission distante (mode serveur de ressources GPU) : plus de famine quand le nœud n'énumère pas ses GPU + check d'installation** — `remote_vram_admits` retournait `False` (et le scheduler `_resources_available` diffère le dispatch sur `False`) quand `/capabilities` ne listait **aucun** GPU exploitable (`gpus` vide, ou `free_mb` illisibles partout — ex. `nvidia-smi` KO sur le nœud) → **jobs différés en permanence**, alors que le contrat dit « données insuffisantes → `None` (laisser le pré-vol décider, l'autorité) ». Corrigé : `None` quand aucune donnée GPU exploitable, `False` seulement quand on a vu des GPU et qu'aucun ne tient (cas normal inchangé). Trois renforts : (1) le fix ci-dessus ; (2) **log throttlé** côté scheduler (`remote_gpu_data_missing`, prédicat pur) — un `WARNING` émis **une fois au changement d'état** « nœud joignable mais sans donnée GPU » (pas à chaque tick) ; (3) **check d'installation** `doctor.check_inference_node_gpus` : un nœud distant joignable qui n'énumère aucun GPU via `/capabilities` → `WARN` clair (détecté à l'install, pas via des jobs qui stagnent en prod). Pas d'alerte admin runtime dédiée (l'impact réel — job bloqué — est déjà couvert par `alert_admin_vram_wait` / le mode différé §7.2). N'affecte pas les modes all-in-one / frontale (où `remote_requirements` est vide → `None` déjà). 9 tests (`test_resource_status` : `None` sur gpus vide / free_mb illisibles, `False` si présents mais aucun ne tient, prédicat `remote_gpu_data_missing` ; `test_doctor` : WARN/OK/skip du check d'install).
- **Estimateur de concurrence STT (outil offline) : div-zéro sur mesure dégénérée** — `stt_concurrency_estimator.estimate_local_concurrency` recomputait `estimated_speedup` par `baseline / estimated_transcribe_s` → `0/0` si `transcribe_s == 0` (audio dégénéré). Remplacé par la valeur déjà calculée (`_speedup()`, ≥ 1.0), identique pour `baseline > 0`. Outil **offline** (non importé par le runtime) → aucun impact sur les modes. 1 test. (Revue du périmètre « perf » : `workflow/concurrency_profile.py` jugé sain — observabilité best-effort, divisions gardées, `transcribe` dérivé sériel-local/délégué-distant correctement par mode.)
- **Rapport DOCX : deux vecteurs de crash supprimés (le livrable final ne se perd plus sur une donnée mal typée) — revue du sous-système** — sous-système jugé bien gardé par ailleurs (coercition `_as_str_items`, `int()` quorum sous try/except, `prochaine_date` gardé, `_section_type_specific` coercé, appelants attrapant l'échec). Deux durcissements : **(1)** `_section_context` faisait `ctx.get("topic", "").strip()` — or une clé présente à `null` (LLM sans suggestion / champ vidé) renvoie `None` (le défaut de `.get` ne couvre que les clés **absentes**) → `None.strip()` plantait **tout** le rapport. Corrigé en `str(ctx.get("topic") or "").strip()` (idem `objective`/`notes`) — gère null/absent/vide/non-chaîne. **(2)** `DocxReport.__init__` n'gardait pas `structured_data` par `isinstance` (contrairement à `participants`) → un non-dict (legacy/malformé) plantait `_section_enriched` (`sd.get` sur un non-dict). Corrigé. Rappel : la génération reste **tout-ou-rien** (un crash perd le document entier ; les appelants l'attrapent → DOCX absent du ZIP + WARNING, ou 500 à la demande) — la résilience par section reste un chantier séparé. 2 tests (contexte à `null`, structured_data non-dict → DOCX généré sans crash).
- **Web/auth : durcissement sécurité (cookie SameSite/Secure, open redirect, logout POST) — revue du sous-système** — points sains confirmés (hachage werkzeug, autorisation `@requires(Permission)`, IDOR job via `_can_access_job`, pas de `shell=True`, pas de path-traversal `job_id`). Quatre durcissements (audit) : **(1) anti-CSRF sans jeton** : `SESSION_COOKIE_SAMESITE="Lax"` (+ `HTTPONLY=True` explicite) — le cookie de session n'est plus envoyé sur un POST cross-site, ce qui neutralise le CSRF sur les routes mutantes (création d'admin, suppression de job, sauvegarde de config) que les décorateurs `@requires` ne protégeaient pas (le CSRF emprunte la session autorisée de la victime). Le `fetch` same-origin du wizard et les échanges inter-tiers (frontale↔scheduler↔GPU, via DB/API machine-à-machine sans cookie) ne sont pas affectés. **(2) open redirect** : le login validait `next.startswith("/")`, qui laissait passer `//evil.com` (protocol-relative) et le contournement par `\t\r\n` — remplacé par `_is_safe_next_url` (rejette protocol-relative, schéma, netloc, et neutralise les caractères de contrôle comme les navigateurs). **(3) `SESSION_COOKIE_SECURE`** piloté par `security.session_cookie_secure` (défaut False pour ne pas casser le HTTP dev/all-in-one/GPU interne ; **à activer derrière HTTPS**). **(4) logout en POST** (était GET → un `<img src="/logout">` déconnectait en CSRF) ; lien nav converti en formulaire POST. Restent flagués comme chantiers séparés (plus invasifs) : jetons CSRF complets (défense en profondeur) et throttling de login. Tests : `_is_safe_next_url` (local OK / protocol-relative / schéma / bypass \t\r\n / vide rejetés), flags cookie appliqués, logout POST OK + GET → 405.
- **Stockage/SQL : race *lost-update* sur `extra_data` corrigée (verrou de ligne) + WAV intermédiaires exclus de la synchro pg (revue du sous-système)** — push/pull jugés sains (transaction par fichier, sha256 vérifié, matérialisation atomique, conflits non écrasés, mtime non préservé → cohérent avec le content-sha de la reprise). Deux correctifs : **(1)** `JobStore.update_extra_data` faisait un read-modify-write **sans `FOR UPDATE`** ; or `extra_data_json` est partagé entre tiers/threads (frontale : annulation/contexte ; scheduler : progression toutes les quelques secondes, marqueurs de reprise). Deux écritures concurrentes du même job se perdaient — scénario réel : une **demande d'annulation écrasée** par une mise à jour de progression (l'updater `{**extra}` réécrit tout sur une lecture périmée) → le job continue malgré l'annulation. Vaut en all-in-one (deux threads, sessions distinctes) et en pg multi-tiers (deux process). Correctif : `with_for_update()` + `populate_existing` sérialise et relit la valeur committée sous le verrou (motif éprouvé de `QueueStore.claim()`). FOR UPDATE est émis en **PostgreSQL** (backend de prod/concurrence) ; ignoré sans erreur en SQLite (mono-process, verrou d'écriture global). **(2)** Les WAV dérivés du préprocess (`input/vocals.wav`, `scene_filtered.wav`, `denoised.wav`, `normalized.wav`) étaient sous `input/` (synchronisé) malgré l'intention « intermédiaires locaux au worker » → en backend pg avec prétraitement activé, ces gros fichiers **recalculables** gonflaient la base. Désormais exclus de la synchro (`_EXCLUDED_AUDIO_INTERMEDIATES`) ; seul `input/original.{ext}` voyage (un upload `.wav` reste donc synchronisé). La reprise n'en dépend pas (préprocess rejoué sur un autre worker, déjà géré). 7 tests (`test_job_store` : None, copie de l'updater, accumulation séquentielle annulation+progression ; `test_artifact_store` : intermédiaires non poussés, `original.wav` toujours poussé).
- **Queue/allocator : filet de sécurité VRAM en fin de job + exceptions de thread surfacées (durcissement, revue du sous-système)** — la revue logique de `queue/allocator` n'a révélé **aucun bug actif** (claim atomique `FOR UPDATE SKIP LOCKED`, scheduler unique par verrou consultatif PG gating le dispatch, allocateur en mémoire cohérent car un seul process dispatche, libérations par phase via `GPUSession.__exit__`/`finally`). Deux durcissements défensifs, utiles pour un process unique à longue vie gérant une ressource rare : (1) `QueueScheduler._on_done` réclame désormais toute **réservation VRAM résiduelle** du job via le nouvel `GPUAllocator.release_reservations(job_id)` — accounting uniquement, par job, idempotent, **sans toucher au verrou LLM** (`threading.Lock` partagé, dont la libération hors propriétaire est délicate — déjà gérée par les `finally` du pipeline) ; si ce filet récupère réellement des Mo, il loggue un `WARNING` (une phase n'a pas libéré = à investiguer). `release()` = `release_reservations()` + `release_llm()` (comportement inchangé). (2) `_on_done` inspecte `future.exception()` et loggue toute exception non gérée du thread de job (jusqu'ici avalée par le `Future` — `_run_process` gère ses erreurs mais une défaillance dans son `except`/`finally` disparaissait sans trace). 6 tests (`test_gpu_allocator` : release_reservations cible/idempotence/n'touche-pas-le-verrou-LLM, régression `release()` ; `test_queue_scheduler` : exception surfacée + filet déclenché).
- **Reprise : un skip transitoire de la relecture finale n'est plus gravé « fait » (fin d'une perte silencieuse)** — revue logique du workflow/reprise. `run_final_review` est best-effort : si la LLM est momentanément indisponible (occupée par un autre job, VRAM insuffisante, non prête), elle retournait `{success: True, skipped: True}`. Or la boucle pipeline checkpointe tout résultat non-échoué → la relecture était **marquée faite** sur un skip dû à une **contention passagère**, donc **jamais rejouée** : sous charge multi-utilisateur, un job se terminait `COMPLETED` avec synthèse non harmonisée, variantes de glossaire non unifiées et audit des données structurées non fait — silencieusement (seul signal : un WARNING). Correctif : les skips transitoires sont marqués `retryable=True` (`llm_busy`/`vram_insufficient`/`llm_unavailable`) et le pipeline les enregistre via `resume.mark_phase_skipped` (→ `extra_data.pipeline.skipped_phases`, auditable) **sans** les marquer faits → rejoués à un re-traitement ; les skips **permanents** (`enabled=false`/`no_corrected_srt`/`nothing_to_review`) restent légitimement marqués faits. `mark_phase_done` nettoie le flag skipped quand la phase finit par réussir. Provenance cohérente : une relecture rejouée réécrit le SRT corrigé → `quality`/`export` se ré-exécutent. 6 tests (`TestProvenance` : skip transitoire non gravé / skip permanent gravé ; `TestSkippedPhases` : enregistrement, retrait d'un marqueur périmé, nettoyage au succès). Cf. `docs/PIPELINE_REPRISE.md` §4.
- **Chasse aux bugs (passe outillage + motifs) : garde-fou `agent_work_dir` + 3 cosmétiques** — `resolve_agent_work_root` résout l'override en **absolu** (un chemin relatif tombait sous le dépôt → réintroduisait la pollution `AGENTS.md`) et loggue un WARNING si un `AGENTS.md`/`CLAUDE.md` est ancêtre du scratch. + B033 (doublon `"Ça"`), B904 (`raise … from None`). Revue (fuites de fd, `except` nus, asserts sous `-O`, divisions par zéro, chaînes `.get`) : aucun autre bug. (Note : le `getattr(transformers, …)` de `_cohere_tf5_worker.py` est **volontairement conservé** — l'accès attribut direct casse mypy `attr-defined`, la classe n'étant pas dans les stubs.)
- **Agents LLM : scratch déplacé HORS de l'arbre du dépôt — fin de la pollution `AGENTS.md` et du déraillement de la relecture finale** (incident job 6f4f4cad, 13/06/2026). Forensique de la session opencode : la relecture finale ne produisait que **2 fichiers sur 4** (synthèse harmonisée + SRT relu, mais ni l'audit des données structurées ni le rapport) — d'où les variantes de glossaire non unifiées et l'incohérence PEI/PUI dans le DOCX final, le tout rapporté en **« succès » silencieux**. Triple cause, une seule racine : le scratch vivait sous `jobs/<id>/work/`, **dans l'arbre git**, or opencode fixe sa racine de projet en **remontant** depuis le cwd. (A) Il chargeait donc le `AGENTS.md` du dépôt (~95 Ko de doc dev) dans le contexte de **chaque** agent étroit (résumé, correction, relecture). (B) Il ancrait `bash`/`read`/`write` sur la racine git, pas sur le scratch → les chemins relatifs de l'agent échouaient (`FileNotFoundError` répétés). (C) Acculé, l'agent a tenté d'écrire un script dans `/tmp` → permission `external_directory` **rejetée en mode headless** (pas de TTY pour répondre) → run avorté avant l'audit structuré et le rapport. **Correctif** : le scratch est désormais `<storage.agent_work_dir>/<job_id>/<phase>/` **hors du dépôt** (défaut `<tempdir>/transcria-agent-work/`, override config) → opencode prend le scratch comme racine de projet (contexte propre, chemins relatifs fiables, tout in-project) ; `TMPDIR` pointé sur le scratch (temporaires réflexes in-project) ; `AgentWorkspace.purge_job()` nettoie à la suppression du job (le scratch n'est plus sous `job_dir`). `AGENTS.md` **ne bouge pas** (les agents de codage le gardent) — seul le lieu d'exécution des phases change. **Observabilité** ajoutée (« inadmissible de ne pas l'avoir vu ») : la relecture loggue un `WARNING` si <4 fichiers produits (avec les manquants nommés) ou si opencode sort non-zéro — la livraison partielle n'est plus invisible. Vérifié sans impact : UI, export/DOCX/ZIP, file de jobs, synchro `pg`, inférence distante, validation/UI de config (`_deep_merge` préserve la clé), audit, SQL, recréation de fichiers. 11 tests (`test_agent_workspace.py` : scratch hors dépôt + aucun `AGENTS.md` ancêtre, `resolve_agent_work_root`, `purge_job` ; `test_opencode_runner.py` : `TMPDIR`, WARNING 2/4 ; `test_job_service.py` : purge à la suppression). Cf. `docs/PIPELINE_REPRISE.md` §10.3. Hors périmètre (suite) : non-délégation `@general` + `str.replace` brut de l'agent, à réévaluer après validation E2E de ce correctif.
- **Prompts LLM (correction v2.3, résumé v2.9) : retouches chirurgicales post-audit + contrats verrouillés par la CI** — analyse des 3 prompts (résultat de très nombreux tests : aucun mécanisme nouveau, uniquement le factuellement faux et l'implicite devenu dangereux). (1) **Urgent** : la vérification de taille de la correction utilisait `../metadata/transcription.srt` — chemin mort depuis l'isolation `AgentWorkspace` (l'agent tourne dans un scratch) → comparaison avec la copie locale `transcription.srt`. (2) **Incohérences flagrantes des greps de re-ancrage** : le pattern du résumé se terminait par une **alternative vide** (`\|"`) qui matchait TOUTES les lignes, et les deux prompts affirmaient viser « la zone du bloc courant » alors que `head -40` renvoie toujours le début du fichier → pattern réparé, sortie bornée, consigne honnête (filtrer par numéros de ligne à SA plage) — la fonction de rituel de ré-ancrage est préservée. (3) **Portabilité descendante** (multi-LLM, Qwen prioritaire — qui satisfait déjà tout) : préfixe `SPEAKER_XX(Nom):` déclaré explicitement intouchable dans la correction (la formulation abstraite a suffi à Qwen mais pas à un 14B, qui réécrivait en `Nom:`) ; avertissement « summary.md est PARSÉ par le code » avant le gabarit (sections nommées, séparateurs, JSON). (4) **Garde code** `_corrected_srt_integrity_error` : parité du nombre de segments (toujours) + ratio 0.90–1.10 (au-delà d'une taille minimale) à la collecte de la correction — un SRT tronqué/réécrit ne passe plus avec « non vide » ; échec explicite relançable. (5) **Tests de contrat prompt↔code** (`tests/test_prompts_contract.py`) : 18 types de réunion, sections parsées, champs structured_data, fichiers de sortie, plus jamais de `../` ni d'alternative vide. 16 tests. Relecture finale (v1.0) volontairement intouchée.
- **Rapport DOCX (produit final, 18 types de réunion) : passe qualité complète** — audit demandé sur le livrable final. (1) **Colonne Locuteur perdue** : le parseur SRT n'acceptait que `SPEAKER_XX(Nom):` ; or le SRT corrigé peut arriver au format lisible `Nom: texte` (observé en réel : un agent LLM réécrit le préfixe malgré la consigne) → la colonne restait vide et le nom collé au texte ; repli prudent `Nom: texte` ajouté (majuscule initiale accents inclus, ≤ 40 car.). (2) **Crash possible de la génération** : `_apply_final_review` stockait le JSON relu **brut** — un item non-chaîne (dict/scalaire) faisait planter `add_run()` → normalisation canonique « listes de chaînes » à l'application (réutilise `_normalize_structured_data`) + coercition défensive côté DOCX. (3) **« Points à vérifier » ne montrait que 3 checks sur ~15** : il cachait notamment `speaker_name_violations` (nom de locuteur ALTÉRÉ par la LLM — severity error), `missing_lexicon_terms`, `unmapped_speakers`, `foreign_segments`, `non_latin_segments` → rendus dédiés + **repli générique** (aucun avertissement qualité n'est caché au lecteur du document final). (4) **Le résumé (`summary.md`) et `final_review_report.md` manquaient au ZIP final**. (5) Page de garde : **durée de la réunion** affichée (dernier timestamp du SRT) et **pied de page supprimé de la couverture** (plus de « Page 1/N » sur la garde) ; gras markdown de la LLM rendu en vrai gras dans les sections décisions/actions (plus de `**` littéraux) ; double `@staticmethod`, annotation `-> int`, `p.get("id")` défensif. 18 tests (parseur nom simple, durée, structured_data robuste, couverture des checks, ZIP, normalisation relecture).
- **Session perdue = « Réponse serveur invalide » + martèlement silencieux** (incident du 12/06/2026, bouton Résumé) : quand la session du navigateur devenait invalide (observé : cookie écrasé/disparu entre deux polls), toutes les routes `/api/` répondaient **302 → page HTML de login** ; `fetch` suivait la redirection (status 200 + HTML), le front échouait à parser le JSON (« Réponse serveur invalide. ») et **continuait de poller non authentifié pendant des heures** sans signal exploitable. Trois corrections : (1) `unauthorized_handler` Flask-Login — une route `/api/` non authentifiée répond désormais **401 JSON** (`auth_required: true`), les pages HTML gardent la redirection historique ; (2) `wizard-api.js` détecte 401 (ou une redirection résiduelle vers `/login`) et **renvoie l'utilisateur se connecter** (`/login?next=…`) au lieu d'afficher une erreur cryptique et de boucler ; (3) cause racine la plus probable de la perte de session neutralisée — **cookie de session nommé `transcria_session`** : les cookies ignorent le port, donc sur un hôte qui sert plusieurs apps web en `127.0.0.1` (machine dev/all-in-one typique), une autre app Flask posant le cookie par défaut `session` écrasait le nôtre et déconnectait TranscrIA en silence (les sessions en cours au déploiement devront se reconnecter une fois). 4 tests (`TestUnauthenticatedResponses`).
- **Pipeline reprenable v2 : provenance des artefacts (plus jamais de skip aval périmé)** — trou d'architecture révélé par le job réel 4bda98cb : la v1 décidait du skip **localement à la phase** (« marqueur ou artefact présent ») alors que le pipeline est une **chaîne de dépendances** ; la correction rejouée produisait un nouveau SRT corrigé mais `quality` voyait son `quality_report.json` présent → **skip** → rapport 97/100 affiché alors qu'il avait été calculé sur le SRT **brut** d'un run précédent, sans aucun signal. Désormais chaque phase **déclare ses entrées** (`resume._PHASE_INPUTS`) ; le checkpoint enregistre leurs **empreintes sha256** (`extra_data.pipeline.phase_inputs`) ; le skip exige marqueur + artefact déclaré + **empreintes inchangées** — l'invalidation aval est une *conséquence* (amont rejoué → empreinte ≠ → ré-exécution), pas un bookkeeping d'ordre, et un amont rejoué à sortie byte-identique laisse l'aval légitimement sauté. Au mismatch, le marqueur est **retiré en base avant d'exécuter** (`unmark_phase`) : l'admission VRAM et l'UI restent vraies même si un `vram_wait` coupe la chaîne. Choix assumés (tous topologie-sûrs) : fraîcheur par **contenu, jamais par mtime** (le pull `pg` ne préserve pas les mtimes — toute solution mtime serait cassée cross-machine) ; **audio exclu des empreintes** (débruitage non bit-exact entre machines : l'empreinter ressusciterait la boucle de re-STT) ; **doute → re-run** (marqueur sans empreintes = legacy = rejouer) ; rétro-remplissage « artefact ⇒ fait » restreint à `transcription`. 6 tests de provenance (`TestProvenance` : scénario du bug, idempotence byte-identique, legacy, mtime-insensible, artefact orphelin, unmark persisté). Cf. `docs/PIPELINE_REPRISE.md` §10.
- **Isolation des agents LLM : un agent ne peut plus corrompre un artefact canonique** — incident sur le même job : l'agent opencode de correction (cwd=`metadata/`, outil Edit actif) a **réécrit `transcription.srt`**, l'artefact SOURCE du job (le brut n'a survécu que dans `transcription_segments.json`) — or tout le modèle « l'artefact fait foi » suppose les artefacts immuables une fois checkpointés. Nouveau module `transcria/workflow/agent_workspace.py` : chaque phase agent (correction, relecture finale, résumé) tourne dans un **scratch** `jobs/<id>/work/<phase>/` (hors `SYNCED_PREFIXES` : jamais synchronisé) avec des **copies** de ses entrées ; le runner collecte les sorties du scratch et écrit lui-même le canonique (atomique, validations retry ≤3 / ratio 0.9–1.1 inchangées) ; après l'agent, `verify_and_restore_sources()` re-hash les canoniques — fichier stagé muté → **restauré depuis la copie pristine** (+ ERROR), canonique surveillé (`metadata/`, `context/`, `summary/`) altéré hors stage → signalé. Le matériel de prompt transitoire de la relecture finale (`summary_to_harmonize.md`, glossaire, `structured_data.json`) vit désormais dans le scratch, plus dans `metadata/`. Scratch supprimé après succès, conservé pour diagnostic après échec. 12 tests (`tests/test_agent_workspace.py`).
- **Correction LLM muette = étape validée en silence** (famille e62295c1, observé avec Ministral 14B le 12/06/2026) : quand opencode « réussissait » (exit 0) **sans rien produire** (0 texte, aucun fichier), `run_correction` validait l'étape — SRT **brut** servi comme corrigé, relecture finale sautée (« SRT corrigé absent »), **qualité 97/100 calculée sur du non-corrigé**, pipeline « OK ». Même doctrine que le résumé : **retry ≤ 3** (LLM déjà chargée, seule la passe LLM est rejouée) puis **échec explicite relançable** — le pipeline reprenable ne rejouera que la correction. Au passage, deux classes de test homonymes (`TestWorkflowRunnerRunCorrection`) se masquaient : ~7 tests de correction n'étaient **jamais collectés** par pytest — classe renommée, tests ressuscités et mis au niveau (neutralisation de la réservation VRAM réelle).
- **La sonde de santé de la LLM redémarrait un serveur sain (modèles « reasoning »)** : `ensure_arbitrage_llm_ready` demandait 5 tokens en complétion brute et exigeait du **texte** — or un modèle reasoning (Ministral-3, Qwen3 selon template) dépense ses premiers tokens dans `<think>`, que llama.cpp sépare en `reasoning_content` → `text` vide → serveur **vivant jugé malade** → arrêt + relance à chaque vérification. Désormais : 64 tokens, et la preuve de vie accepte `text` **ou** `reasoning_content`. Corollaire corrigé : le **log de lancement** (`/tmp/arbitrage_llm_<port>.log`) pouvait être inouvrable (`fs.protected_regular` : fichier créé par un autre utilisateur dans /tmp sticky) → sortie jetée → un lancement en échec (exit≠0) était **indiagnosticable** ; repli automatique sur un chemin par utilisateur (`.<uid>`), tracé dans les logs. 4 tests (sonde reasoning/texte/vide, repli du log).
- **Gestion VRAM : passe hétérogénéité (cartes de 2 à 64 Go, pas seulement des 24 Go)** — suite de l'audit VRAM. Trois angles morts corrigés/documentés : (1) la réservation multi-GPU de la LLM divisait **à parts égales** — faux pour des cartes mixtes ou un `--tensor-split` inégal → nouveau réglage `gpu.llm_vram_mb_per_gpu` (part réelle **par carte**, liste alignée sur `llm_gpu_indices`, ex. `[18000, 6000]` pour 24+8 Go ; absent = parts égales, validé par le schéma) ; (2) la sélection de GPU des petites phases (STT/diarisation) ignorait le placement LLM — une phase de 6 Go pouvait se poser sur une carte de la LLM et **bloquer sa relance** alors que d'autres cartes convenaient → les cartes **hors placement LLM sont préférées** à disponibilité suffisante (aucun effet avec le défaut « tous les GPU » ; pas de famine : les cartes LLM restent utilisables si elles seules conviennent) ; (3) `gpu.min_free_vram_mb` (4000) documenté comme **à réduire sur les petites cartes** (4-8 Go). Confirmé sain par l'audit : aucune taille codée en dur, la mesure réelle par carte est l'autorité, le nœud de ressources déclare `gpu_mem` par moteur. 4 tests hétérogènes (split inégal, placement, anti-famine).
- **Gestion VRAM de la LLM d'arbitrage : le modèle mono-GPU était insatisfaisable par construction** (audit déclenché par le test Ministral — merci à l'œil de l'utilisateur : « jamais 60000 ne tient dans une RTX 3090 »). La LLM s'étale sur plusieurs cartes via son script (`--tensor-split`), mais l'allocateur la réservait sur **un seul** GPU : (1) `try_reserve(60000)` ne pouvait **jamais** réussir sur des cartes de 24 Go → code mort tant que la LLM tournait, et **deadlock `vram_wait` garanti** dès qu'il fallait la relancer (après le reclaim d'inactivité, un crash, ou en lancement à la demande) ; (2) le drapeau `llm_shared` du profil était **inconditionnellement vrai** → l'admission ne vérifiait jamais la LLM, même éteinte ; (3) la comptabilité ne correspondait pas au placement réel (choisi par le script, pas par l'allocateur). Nouveau modèle : `gpu.llm_vram_mb` = empreinte **totale** + `gpu.llm_gpu_indices` = cartes du script (défaut tous les GPU) ; `GPUAllocator.can_host_llm`/`try_reserve_llm` vérifient/réservent **par carte** (total ÷ nb, tout-ou-rien, libération en bloc) ; les phases `summary_llm` et `llm_arbitration` du runner utilisent la réservation multi-GPU ; l'admission (`_llm_admissible`) s'appuie sur la **vérité vivante** (LLM en marche → partagée ; éteinte → `can_host_llm` exigé) et le max mono-GPU n'inclut plus jamais la LLM. 14 tests (allocateur multi-GPU, tout-ou-rien, admission par état réel, preuve de l'ancien bug).
- **Résumé « réussi » avec placeholder quand la LLM est indisponible** (découvert en testant le palier Ministral 14B) : la sous-étape LLM du résumé avait conservé **trois skips silencieux** d'avant la doctrine vram_wait — pénurie VRAM, verrou LLM occupé, échec de lancement — qui concluaient `SUMMARY_DONE` avec le **placeholder** (« LLM non configurée ») sans signal. Invisible en prod (la LLM tournait en permanence), systématique dès que la LLM doit être lancée à la demande. Désormais : pénurie VRAM et verrou occupé → **`vram_wait`** (état pré-résumé restauré, mise en attente + reprise auto, STT/diarisation réutilisés du cache) ; échec de lancement → **`summary_llm_failed`** (signalé + relançable, famille e62295c1). Plus aucun chemin ne valide un résumé que la LLM n'a pas écrit. 3 tests de régression.
- **500 à la suppression d'un job déjà traité** (incident du 11/06/2026, `POST /jobs/<id>/delete`) : la relation ORM `Job↔JobQueueEntry` n'avait **pas de cascade** — à la suppression du job, SQLAlchemy « désassociait » l'entrée de file (`UPDATE job_queue SET job_id=NULL`) → violation NOT NULL → Internal Server Error. Tout job **passé en file** (c.-à-d. tout job réellement traité) était insupprimable depuis l'UI. Même classe de bug corrigée sur `voice_matches.job_id` (suggestions de matching vocal → violation FK). Correctif : `cascade="all, delete-orphan"` sur les deux relations — supprimer un job supprime son entrée de file et ses suggestions vocales (le référentiel de voix, lui, survit). Tests de régression : suppression d'un job avec entrée `done`, avec entrée `waiting`, et avec suggestion vocale.

### Changed
- **Vitrine GitHub** : `README.md` réécrit **en anglais** (positionnement self-hosted/souveraineté, différenciateurs, captures d'écran de la nouvelle interface dans `docs/screenshots/`, quickstart, statut honnête « French-first ») ; l'ancien README français est conservé et mis à jour dans `README.fr.md` (liens croisés). **Licence : AGPL-3.0 → Apache-2.0** (permissive avec concession explicite de brevets — l'AGPL freinait l'évaluation/adoption ; le détenteur du copyright a validé le changement). Discipline « prêt-à-traduire » gravée dans AGENTS.md (libellés via `ui_labels.py`, prompts en fichiers, pas de messages d'affichage figés en base) — l'i18n reste une évolution possible sans refonte, pas un chantier actuel.

### Added
- **Refonte de l'interface web (lots A→D, `docs/REFONTE_UI.md`)** : (A) feuille de style dédiée (`static/css/transcria.css`, tokens + composants — fin des styles inline), navbar à **menus déroulants** (« Administration », menu utilisateur) avec page active surlignée, **libellés français centralisés** des états de job (`transcria/web/ui_labels.py`, filtres Jinja `state_label`/`state_badge` — plus jamais d'état brut `ready_to_process` à l'écran) ; (B) **stepper du wizard sans troncature** (libellés complets — fini le `label[:10]` —, largeurs égales, coche/erreur par étape) et **bandeau d'échec** affichant `error_message` avec bouton « Relancer le traitement » (le cas FAILED était muet au rechargement) ; (C) configuration enrichie : onglet **« Prompts LLM »** (édition des 3 prompts `configs/prompts/` — liste fermée côté serveur, garde non-vide + taille max, copie de secours `.bak`, écriture atomique, audit log) et onglet **« Scripts (lecture seule) »** (contenu des scripts configurés, badges prêt/introuvable/non exécutable — édition web refusée par décision de sécurité) ; (D) page **Système consciente du rôle** (badge tout-en-un/frontale, panneaux GPU locaux masqués sur une frontale CPU-only avec encart explicatif, avertissement dashboard adouci) + carte **« Stockage des fichiers de jobs »** (backend `fs`/`pg`, volumétrie `job_files`). Décisions : pas d'explorateur SQL de la base (sécurité, redondant avec File/Audit/metrics).
- **Magasin de fichiers de jobs partagé via PostgreSQL (`storage.shared_backend: pg`)** — ferme le **trou d'architecture** de la topologie split : la frontale (`role=web`) et le worker GPU (`role=scheduler`) partageaient la base mais **pas les fichiers** (`jobs_dir` local à chaque machine). Sur deux machines sans montage commun : audio introuvable côté worker (job `failed` au dispatch), invitation/lexique **silencieusement ignorés** par le worker, téléchargements 404 et DOCX en 500 côté frontale. Plutôt que d'exiger un NFS (infra hors code, intégrité non gérée), les fichiers **suivent le même chemin que l'état du job : la base** — `transcria/jobs/artifact_store.py`, tables `job_files`/`job_file_chunks` (migration `b7c4e1a9f3d2`), chunks de 8 Mo (mémoire bornée jusqu'au plafond d'upload 1 Go), **sha256 vérifié à la matérialisation**, écriture atomique tmp+rename, manifeste local `.sync_state.json` (un fichier local modifié non poussé n'est **jamais** écrasé). Frontale : push à l'upload, à l'enfilage et après toute écriture HTTP réussie (hook global `after_app_request` — les endpoints futurs sont couverts d'office) ; **pull paresseux throttlé** avant les requêtes portant un `job_id` ; package zip **reconstruit localement** à la demande (exclu de la synchro : il contient l'audio). Worker : pull au début de `_run_process` (reprise **portable entre workers** : les artefacts re-matérialisent `is_phase_done`), **push au checkpoint de phase AVANT le marqueur** (une phase n'est « faite » que si ses artefacts sont durables en base ; un push raté → phase rejouée), **purge des blobs `input/`** aux états terminaux du pipeline complet (re-poussés à l'enfilage en cas de reprocess). Le nœud de ressources ne stocke jamais de fichier utilisateur (upload HTTP → fichier temporaire supprimé). Défaut **`fs` inchangé** (tout-en-un / NFS : zéro octet en base). Garde-fous : check `doctor` « Stockage des fichiers de jobs (split) », validation schéma (`pg` ⇒ base PostgreSQL), réglage dans `/admin/config` (« File & exécution »). Durcissement connexe : un `audio_path` de reprise absent du disque local fait **rejouer le préprocess** au lieu d'échouer sur un chemin mort. Conception, garanties et suivi : `docs/STOCKAGE_PARTAGE_JOBS.md`.

### Changed
- **Pipeline de traitement reprenable (checkpoint/resume)** — traite la **cause racine** des blocages de file qu'on corrigeait jusqu'ici phase par phase. Avant, `PipelineService` relançait tout depuis le début à chaque re-dispatch ; un re-queue (`vram_wait`/`deferred`) **refaisait tout le STT**, d'où boucles de re-STT et risque de worker figé. Désormais le pipeline **saute les phases déjà faites** (marqueur persistant `extra_data.pipeline.completed_phases` ∪ artefact atomique sur disque) et **reprend à la première incomplète** (`transcria/workflow/resume.py`). Effets : (1) un re-queue **ne refait plus** le travail accompli ; (2) l'**admission** du scheduler n'exige que la VRAM des **phases restantes** (`_local_required_mb` exclut les phases faites) — un job où il ne reste que la correction exige la VRAM LLM, pas le STT ; (3) `run_correction` revient au contrat `vram_wait` (plus de `FAILED`) : le re-queue **reprend à la correction**, sans boucle ni worker figé — le cas-bord « process tiers occupe la VRAM à la correction » est résolu **par construction**. L'état de reprise est **réinitialisé** à une re-soumission utilisateur (`api_process`) et **préservé** sur les re-queues automatiques. Conception et suivi : `docs/PIPELINE_REPRISE.md`.

### Fixed
- **Détection de locuteurs routée vers le worker GPU sur un frontal CPU-only (split)** : `/api/jobs/<id>/speakers/detect` exécutait pyannote (GPU) en synchrone dans le process web — comme le résumé, impossible sur un frontal `role=web` sans GPU. Désormais, en `role=web`, la détection est **enfilée sur le worker GPU** (mode de file `speakers`, `JobExecutorService.SPEAKER_MODE`) et le client poll `GET /status` ; en `all-in-one`, exécution synchrone inchangée. Généralise le routage des **étapes GPU synchrones** du frontal vers le worker (résumé + détection partagent désormais la même mécanique `STEP_MODES`). Avec ça, **aucune** phase GPU ne s'exécute plus sur le frontal — le nœud de ressources exécute tout ce que le frontal ne peut pas faire.
- **Flake de test `/admin/config`** : la config de test fixait `workflow.queue.poll_interval_s=3600` (pour endormir le scheduler), valeur **invalide** vis-à-vis du schéma (1-300) → le test de sauvegarde échouait selon l'ordre d'exécution. Ramené à `300` (toujours dormant pendant un test, mais schéma-valide) → test déterministe.
- **Résumé routé vers le worker GPU sur un frontal CPU-only (split)** : le résumé synchrone (`/api/jobs/<id>/summary`) s'exécutait dans le process web — impossible sur un frontal **`role=web` sans GPU** (STT cohere + pyannote + LLM 35B sont GPU-bound ; une LLM 35B en CPU est ~100-300× plus lente, inexploitable). Désormais, en `role=web`, `api_summary` **n'exécute pas** le résumé localement : il l'**enfile sur le worker GPU** (mode de file `summary`, comme la reprise serveur) et le client poll `GET /status`. La décision se fait sur le **rôle** (pas une détection matérielle : un éventuel petit GPU frontal est ignoré). En `all-in-one` (web + GPU), exécution synchrone inchangée. Conforme au modèle « le nœud de ressources exécute tout ce que le frontal ne peut pas faire ».
- **Réservation VRAM locale fantôme de la diarisation en topologie split** : `run_diarization` réservait toujours la VRAM locale (`diarization`, défaut 2000 Mo via `_gpu_session`) **même quand `models.diarization_backend=remote`** (la diarisation tourne alors sur le nœud de ressources). Sur un tier sans GPU c'était une fausse contention ; pire, le reclaim pouvait **stopper la LLM d'arbitrage à tort** pour une phase qui s'exécute à distance. `run_diarization` saute désormais le `_gpu_session` local quand `_phase_runs_remotely("diarization")` est vrai — aligné sur le STT du résumé et le STT principal. Audit complet des phases GPU effectué (STT rapide, STT, diarisation, détection locuteurs, LLM arbitrage) : toutes les phases servies à distance sont désormais sans réservation VRAM locale.
- **`transcria doctor --llm-smoke` : échec rapide si la LLM est down** : le smoke lançait opencode même quand le serveur LLM ne répondait pas, attendant le timeout opencode (~120 s) avant d'échouer. Il **pré-sonde** désormais `/v1/models` et, si la LLM est injoignable, renvoie un `FAIL` **immédiat** avec la consigne (« LLM injoignable sur le port N — lancez-la d'abord, `./scripts/launch_arbitrage.sh` ») sans lancer opencode. Sonde injectable (`probe=`) pour les tests.
- **`error_message` obsolète après une reprise réussie** : la colonne `jobs.error_message` n'était jamais effacée — un vieux message (ex. « VRAM insuffisante pour cohere-summary ») restait collé après qu'un job avait repris et progressé (state `ready_to_process`/`completed`), trompant l'UI. Nouvel invariant dans `JobStore.update_state` : **`error_message` non vide ⟺ `state == FAILED`** — toute transition hors FAILED l'efface. Le détail par exécution reste tracé dans `extra_data.execution.last_error` (inchangé).
- **Job bloqué indéfiniment derrière notre propre LLM d'arbitrage chaude (admission)** : la récupération VRAM (`_reclaim_vram_from_idle_arbitrage_llm`) ne se déclenchait qu'**en cours de phase** (post-dispatch). Or l'**admission** du scheduler (`_resources_available` → `can_allocate`) refusait de dispatcher un job tant que la VRAM libre était insuffisante — sans savoir que l'occupant était **notre propre LLM d'arbitrage inactive** (gardée chaude, étalée sur les GPU). Le job restait en `waiting` pour toujours, le reclaim ne tournant jamais. Désormais, à l'admission, quand une phase **non-LLM** (STT/diarisation — la phase `llm_arbitration` est déjà ignorée via `llm_shared`) manque de VRAM, le scheduler **arrête proprement notre LLM d'arbitrage inactive** (catégorie 1, verrou LLM libre, toujours autorisée — relancée à la phase de correction) puis re-teste l'allocation. Logique mutualisée avec le runner via `transcria/gpu/vram_reclaim.stop_idle_arbitrage_llm`.

### Added
- **Politique de préemption VRAM `gpu.preemption`** (`own-only` par défaut | `aggressive`) — réglable dans l'**éditeur de configuration** (`/admin/config`, section « Ressources GPU »). `own-only` (recommandé, infra partagée) : n'arrête que **nos** process gérés inactifs (LLM d'arbitrage trackée), **jamais** un process tiers. `aggressive` : préempte aussi les serveurs d'inférence tiers (`kill_patterns`, process non trackés) — **uniquement dans la fenêtre calendaire `force_gpu`** —, à réserver à un GPU dédié à TranscrIA. Remplace l'appel `force_free_gpu` inconditionnel-en-fenêtre de l'admission par cette politique explicite (défaut plus conservateur qu'avant : plus de kill de process tiers hors `aggressive`). `_run_quick_transcription` réservait toujours la VRAM locale (`summary_stt`, 6000 Mo via `_gpu_session`) **même quand le STT du résumé est routé vers un nœud de ressources distant** (`inference.mode` ∈ remote/hybrid). Sur un tier sans GPU, cela provoquait une fausse contention / une mise en attente VRAM à tort. Désormais le résumé saute la réservation locale quand `summary_stt` est une phase distante (`WorkflowRunner._phase_runs_remotely`), alignant le résumé sur le pipeline principal (`_reserve_gpu_phase`). Cf. `docs/SERVICE_RESSOURCES_GPU.md` §9.
- **Échec silencieux de la LLM d'arbitrage (résumé corrompu sans alerte)** : si opencode se terminait « avec succès » mais **sans produire de texte** (« 0 textes » — cause fréquente : transcript trop long), il ne réécrivait pas `summary.md` et le **placeholder** de `SummaryGenerator` était relu, parsé, puis stocké comme s'il était le résumé (`meeting_context["summary_llm"]` corrompu), le job passant `SUMMARY_DONE` en silence (incident `e62295c1`). Désormais : `OpenCodeRunner.run_summary` détecte la non-production de façon robuste (mtime de `summary.md` **avant/après** le run, plus de matching de chaîne fragile) et expose `_summary_produced`. `WorkflowRunner._run_llm_summary` **retente la seule phase LLM jusqu'à 3 fois** (LLM déjà chargée : pas de re-STT). Après 3 échecs : `meeting_context` **non corrompu**, job **non** `SUMMARY_DONE` (drapeau `extra_data.summary_llm_failed`), bandeau d'erreur dans le wizard et **résumé relançable** — la relance **réutilise le transcript en cache** (`quick_transcript.txt`/`summary.json`) au lieu de refaire le STT GPU.
- **VRAM bloquée par notre propre LLM d'arbitrage inactive** : après un résumé synchrone, la LLM d'arbitrage restait chargée (aucun idle-stop) et, étalée sur les GPU via `--tensor-split`, empêchait un STT de réserver sa VRAM — bloquant indéfiniment la reprise `waiting_vram`. Désormais, sur pénurie VRAM d'un STT (résumé/transcription/diarisation), `WorkflowRunner._reclaim_vram_from_idle_arbitrage_llm` **arrête notre LLM d'arbitrage uniquement si elle est inactive** (verrou LLM libre — garde-fou multi-job : jamais une LLM en service) puis **retente une fois** la réservation. C'est notre process géré (jamais un process tiers). La LLM reste sinon chaude pour le job suivant.

### Added
- **`transcria doctor --llm-smoke`** : test **opt-in** qui lance réellement opencode → LLM avec une consigne triviale et vérifie qu'il **produit du texte** — attrape a priori la panne « 0 texte » ci-dessus (`check_opencode_smoke`, réutilise la capture de log d'arbitrage). Nécessite la LLM up et consomme de la VRAM : volontairement hors du préflight par défaut (qui reste GPU-free et sans effet de bord).

### Changed
- **VRAM insuffisante → mise en attente au lieu d'échec terminal** : quand la VRAM locale manque pour une phase GPU (STT rapide cohere-summary, transcription, diarisation, détection de locuteurs), le job ne passe plus en **FAILED** (état terminal + e-mail d'échec au propriétaire + alerte rouge). Une indisponibilité VRAM est *transitoire* : le job est désormais marqué **« en attente de VRAM »** (statut d'exécution `waiting_vram`, non terminal) et **reprend automatiquement** dès que la mémoire se libère — sur le même principe que le mode `deferred` des ressources distantes (§7.2). Côté **file principale** : `WorkflowRunner` (transcription/diarisation/locuteurs) et `PipelineService` remontent un signal `vram_wait` ; `JobExecutorService._run_process` re-queue le job (`QueueStore.requeue_later`) sans état terminal et le scheduler le redispatche dès admission VRAM possible. Côté **résumé synchrone** (« Générer le résumé ») : la 1ʳᵉ tentative reste synchrone ; sur `vram_wait`, `api_summary` restaure l'état pré-résumé et **enfile une reprise serveur** (mode de file `summary`, profil VRAM dédié) que le **scheduler reprend automatiquement dès libération de la VRAM, même sans page ouverte**. `JobExecutorService._run_process` exécute alors `run_summary` (qui gère l'état `SUMMARY_DONE`/`FAILED`) sans marquer `COMPLETED` ni notifier le propriétaire. Le wizard affiche un bandeau d'attente et **poll `GET /status`** jusqu'à `summary_done` (plus de re-POST client → aucune double-exécution). Dans tous les cas, **l'administrateur est alerté une seule fois** par épisode (e-mail `send_admin_vram_alert_async` aux comptes ADMIN actifs + log `WARNING` structuré + bandeau in-app comptant les jobs `waiting_vram`). TranscrIA continue de **ne jamais tuer** un process GPU tiers (le bridage de `force_free_gpu` est inchangé). Voir `docs/SERVICE_RESSOURCES_GPU.md` §7.2.

### Fixed
- **Invitation de réunion : affichage fiabilisé (pas une perte de données)** : le brief d'invitation collé était bien sauvegardé (`extra_data.meeting_invite.brief`), mais le `<textarea>` était toujours rendu vide et le badge de confirmation ne s'affichait que si des **noms** étaient extraits d'e-mails `prenom.nom@` — sans e-mail parsable, un brief enregistré semblait perdu. Désormais : le textarea est **pré-rempli** avec le brief stocké, le badge « Invitation enregistrée » s'affiche dès qu'un **brief OU des noms** existent, et le collé est **auto-sauvegardé au `blur`** (plus seulement au clic « Générer le résumé ») pour survivre à une étape échouée/abandonnée.
- **Diagnostic d'une LLM d'arbitrage qui ne démarre pas** : le lancement du serveur LLM (`VRAMManager.launch_arbitrage_llm`, `ScriptLLMBackend.ensure_available`) redirigeait stdout/stderr vers `/dev/null`, puis se contentait d'attendre l'ouverture du port jusqu'à **600 s** avant de logguer un timeout sec. Conséquence (constatée sur une autre machine après un `git pull`) : quand le serveur échouait au démarrage (chemin de binaire faux, OOM GPU, `--tensor-split` incompatible avec le nombre de GPUs…), la LLM restait « down » **sans aucun log expliquant pourquoi** — seul restait le placeholder « Résumé indisponible (LLM non configurée) ». Désormais : la sortie du script est **capturée** dans `services.arbitrage_log_path` (défaut `/tmp/arbitrage_llm_<port>.log`) ; l'attente du port **détecte la mort précoce du process** (`proc.poll()`) et abandonne immédiatement au lieu d'attendre tout le timeout ; en cas d'échec (mort précoce **ou** timeout), le code de sortie et les **dernières lignes du log** sont loggués en `ERROR`. Aligne le backend LLM sur la convention déjà utilisée par le superviseur STT. Voir `docs/CONFIG_REFERENCE.md` (note d'exploitation « Diagnostic d'un démarrage LLM raté »).
- **Enqueue idempotent face à une course double-submit** : deux requêtes simultanées sur le **même** `job_id` (double-clic / session partagée) pouvaient toutes deux passer les gardes (`is_execution_active`/`already_active`, lecture avant écriture) puis tenter l'`INSERT` ; la contrainte unique `job_queue.job_id` préservait déjà la correction (pas de doublon ni de double-run) mais le perdant levait une `IntegrityError` non capturée → 500. `QueueStore.enqueue` capture désormais l'`IntegrityError`, fait un `rollback`, relit l'entrée gagnante et la réutilise (helper partagé `_refresh_entry`) — course gracieuse, plus de 500. Une `IntegrityError` sans rapport avec l'unicité `job_id` est re-levée (pas de masquage).
- **Fourchette de locuteurs honorée en diarisation distante** : la contrainte de locuteurs par job (`speaker_hint` → `num_speakers`/`min_speakers`/`max_speakers`) était **silencieusement ignorée** quand `models.diarization_backend=remote` (régression vs mode local). Elle est désormais transmise de bout en bout : `RemoteDiarizer` lit `_effective_speaker_params()` → `InferenceClient.diarize(..., speaker_params)` (JSON en file_ref, champs de formulaire en upload) → route `/infer/diarize` (extraction + validation) → `DiarizeEngine.diarize(speaker_params=…)` → `DiarizerService.diarize_audio(speaker_params=…)`, où la contrainte par appel **prime sur la config statique du nœud** (re-validée au bord réseau via le validateur partagé `_normalize_speaker_params`). Parité local↔distant rétablie.

### Added
- **Préflight de diagnostic `transcria doctor`** : commande **GPU-free et sans effet de bord** (`venv/bin/python scripts/doctor.py`, ou `python -m transcria.diagnostics.doctor`) qui détecte *avant* exécution les pannes classiques qui sinon se traduisent par des jobs en échec sans cause lisible — config illisible, **schéma de base dérivé** (table/colonne attendue par les modèles absente de la base, ex. `job_queue.error_message` après un `git pull` sans `alembic upgrade head`, via `alembic.autogenerate.compare_metadata` sur la base réelle), script de lancement LLM introuvable/non exécutable, LLM d'arbitrage injoignable (rappelle le log à lire) ou modèle actif ≠ `arbitrage_api_model_id`, binaire `opencode` absent alors qu'une phase LLM est activée, nœud de ressources distant injoignable en mode `remote`/`hybrid`, dossiers de travail non inscriptibles. Chaque vérification est isolée (une exception devient un `fail` explicite, jamais un crash) et chaque ligne `WARN`/`FAIL` affiche une piste de correction. Options `--config`, `--json` (outillage/CI), `--strict` (avertissements = échec) ; code de sortie 0/1 utilisable en script de déploiement. Logique pure et injectable dans `transcria/diagnostics/doctor.py` (31 tests). Voir `docs/INSTALL.md` §12.
- **Éditeur de configuration à formulaires (`/admin/config`)** : l'édition de la config ne se limite plus à un `<textarea>` de YAML brut. Un onglet **Réglages** offre des formulaires lisibles (libellé + aide + validation par type) pour les paramètres les plus courants (modèles/backends, LLM d'arbitrage, file & exécution, sécurité/upload, notifications email, voix, serveur & compte admin), tandis qu'un onglet **YAML (avancé)** conserve l'édition complète. Spécification déclarative dans `transcria/web/config_form.py` (`CONFIG_FORM_SECTIONS` + helpers purs) ; un formulaire ne soumet qu'un dict partiel fusionné dans la config complète (aucune clé perdue), validé par `ConfigService.save_if_valid` et audité (`CONFIG_EDIT`). Secrets masqués/préservés. Test anti-dérive : chaque chemin de formulaire doit exister dans la config par défaut.
- **Corpus de calibration difficulté↔qualité STT par segment (brique 2)** : module pur `transcria/stt/corpus.py` (`difficulty_for_range`, `build_segment_corpus`, `summarize_corpus`). Après le scoring de fiabilité, `Transcriber` joint chaque segment transcrit à la `difficulty_map` par fenêtre et écrit `metadata/stt_corpus.json` (difficulté × moteur × confiance native × fiabilité par segment). Un agrégat compact (contingence difficulté×fiabilité, moyennes de confiance) est promu dans `extra_data.stt_corpus_summary` pour le requêtage cross-jobs. Activé par défaut (`workflow.stt_corpus.enabled`), best-effort (n'interrompt jamais la transcription). Complète la brique 1 (`audio_summary`). Voir `docs/archive/STT_ADAPTATIF_ET_HYBRIDE.md`.
- **Proxy qualité du corpus STT (`quality_measure`)** : le 3ᵉ axe du corpus (qualité mesurée) est rempli automatiquement par un proxy WER — le taux d'édition mot-à-mot entre SRT brut et SRT corrigé (`segment_edit_rate` via `difflib`). `WorkflowRunner._enrich_stt_corpus_quality()` s'exécute en début de phase qualité (SRT corrigé définitif), apparie segments↔blocs SRT par timecode (`parse_srt_blocks`, recherche dichotomique quasi-linéaire), réécrit `stt_corpus.json` et enrichit `stt_corpus_summary` d'un `edit_rate_mean` par niveau de difficulté (table de calibration `difficulté → taux d'édition`). Best-effort, invisible (pas de step pipeline), ~49 ms sur un job 1h52. Proxy conservateur — exploiter en relatif ; une vérité terrain annotée pourra le remplacer (même schéma).
- **Frise temporelle du diagnostic audio** : l'encart diagnostic du wizard affiche désormais une barre temporelle colorée (ok/suspect/degrade) par fenêtre de la `difficulty_map`, bornée à 160 segments, avec tooltips (plage horaire + raisons lisibles), axe de temps et légende. Helper pur `_build_difficulty_frise()` dans `web/routes.py`.
- **Base de données PostgreSQL (Phase A)** : bascule de SQLite vers **PostgreSQL** (driver `psycopg`) pour tenir la concurrence. Schéma géré par **Alembic** (`alembic upgrade head` lancé par `start.sh` ; `db.create_all()` réduit au bootstrap dev/tests) ; test anti-dérive `tests/test_alembic_migrations.py`. DSN via `TRANSCRIA_DATABASE_URL` (prioritaire, garde le mot de passe hors config versionnée), pool dialecte-aware. Colonnes temporelles en `TIMESTAMPTZ`, `audit_logs.actor_id` en `ON DELETE SET NULL`. Migration des données : `scripts/migrate_sqlite_to_postgres.py`. Tests sur cluster PostgreSQL éphémère (`pytest-postgresql`). SQLite reste un repli mono-process pour le dev. Voir `docs/INSTALL.md` §7.
- **Montée en charge & concurrence (Phase B)** : exploite PostgreSQL pour scaler sans double-exécution ni sur-réservation VRAM. Conception complète dans `docs/CONCURRENCE_ET_CHARGE_PHASE_B.md`.
  - **Rôles de process** `runtime.role` / `TRANSCRIA_ROLE` ∈ `all` (tout-en-un, défaut) | `web` (tier HTTP sans état, **gunicorn -w N**, `wsgi.py`) | `scheduler` (orchestrateur unique). Garde-fou « ordonnanceur unique » par **verrou consultatif PostgreSQL** (`transcria/queue/scheduler_lock.py`). Unités systemd `deploy/transcria-{migrate,web,scheduler}.service` + `deploy/nginx-transcria.conf.example`.
  - **Claim de job atomique** `FOR UPDATE SKIP LOCKED` (`QueueStore.claim`) : pas de double-dispatch même multi-worker ; capacité lue en base (`count_running`).
  - **Failover actif/passif des nœuds de ressources** : `inference.nodes` (liste ordonnée), `FailoverInferenceClient` qui bascule par priorité sur `InferenceUnavailable` (pas sur 4xx), recalculé par appel (pas de split-brain).
  - **Admission VRAM-aware + backpressure à l'échelle** : aging ensembliste (un seul `UPDATE`), capacité du nœud au dispatch (`available_remote_slots`), admission selon le coût VRAM local/distant (`_resources_available` + `remote_vram_admits`), index partiel `ix_job_queue_waiting_order`, cache court de `GET /api/resources/status` (`inference.resilience.capabilities_cache_ttl_s`).
  - **Profil de concurrence & observabilité du goulot** (`transcria/workflow/concurrency_profile.py`) : classe les étapes *serial*/*delegated*, mesure le % sériel et l'étape goulot, expose une attente estimée dans `GET /api/resources/status` (clé `concurrency`). Surcharges via `workflow.concurrency_profile`.
  - **Réveil instantané optionnel** `LISTEN/NOTIFY` (`workflow.queue.use_listen_notify`, `transcria/queue/notify_listener.py`) : le polling reste le filet de sûreté.
  - Durcissement du nœud de ressources : `ensure_ready` sérialisé par moteur, état de charge dans `/capabilities` (`capacity/inflight/queued/last_wait_s`, `ensure_in_progress`), invariant single-process documenté.
- **Qualification du son avant transcription (axe 1)** : caractérisation acoustique enrichie pour mieux décider de la difficulté d'un audio. `squim_scorer.py` (STOI/PESQ/SI-SDR via torchaudio), `dnsmos_scorer.py` (SIG/BAK/OVRL P.835 via onnxruntime, modèle ONNX embarqué), `acoustic_metrics.py` (RT60 sur décroissances libres, C50, SNR fenêtré, codec VoIP), fusion pondérée `difficulty_map.py` (avec veto overlap). Branchés dans le préflight (globaux + par fenêtre, lazy). Encart diagnostic dans le wizard (scores SQUIM/DNSMOS, conseil bruit-vs-parole, résumé temporel). Actifs par défaut via `workflow.audio_preflight.{squim,dnsmos,acoustic}`. Attribution : `THIRD_PARTY_NOTICES.md` (poids CC-BY-4.0).
- **Rapport Word (.docx) adapté au type de réunion** : document professionnel généré en fin de workflow (téléchargeable / inclus au ZIP). Extraction structurée par la LLM (décisions, actions, points bloquants/reportés, votes, résolutions, ordre du jour) avec dégradation gracieuse ; **18 types de réunion** (CSE, CODIR/COMEX, point projet, réunion client, crise…) à champs et thèmes visuels dédiés (calcul du quorum CSE, badge confidentiel/crise). Voir `docs/FEATURE_DOCX_REPORT.md`.
- **Inférence distante & autonomie VRAM du STT (v1)** : TranscrIA peut opérer en frontale dont les ressources GPU (STT, diarisation, empreinte vocale) tournent sur un nœud distant — ou en tout-en-un. Conception complète dans `docs/SERVICE_RESSOURCES_GPU.md`.
  - STT distant via protocole **OpenAI** `/v1/audio/transcriptions`, moteur de serving **non hardcodé** (vLLM/SGLang/custom) : `RemoteTranscriber` + `AsrClient` ; sélection par `inference.mode` + `inference.stt.backends[*].url` ; `response_format` par backend ; conversion WAV 16k mono (contourne le bug MP3) ; concurrence par tour (`inference.stt.concurrency`).
  - Autonomie VRAM du STT (cycle A/B/C, non intrusif) : `SttVramPlanner` (pré-check fraction×total vLLM + relocalisation GPU), `SttEngineSupervisor`, route `POST /engines/ensure` (lance à la demande / 503 si saturé). Détection via `GET /capabilities`.
  - Admission en mode dégradé (§7.2) : `resource_gate.prepare_remote_resources()` en pré-vol de `PipelineService.run_process` (poursuit / file / échec explicite borné par `inference.resilience.max_unavailable_s`) — jamais d'échec silencieux ni de spin. Panneau d'état : `GET /api/resources/status` + carte dans `dashboard_status.html`.
  - Correctif : une phase servie à distance ne réserve plus de VRAM locale (`WorkflowRunner._phase_runs_remotely`).
  - **Re-queue différé (§7.2)** : un job dont les ressources distantes sont transitoirement injoignables est replanifié (`QueueStore.requeue_later` + `scheduled_at`) au lieu d'échouer ; il re-tente après backoff jusqu'au succès ou échec explicite au-delà de `inference.resilience.max_unavailable_s`. `job_executor` gère le verdict `deferred` (état `queued`, pas de FAILED).
  - **Idle-stop minimal (v1.2)** : un moteur STT externe déclaré avec `idle_timeout_s > 0` et inactif au-delà du seuil est arrêté (`SttEngineSupervisor.reap_idle` via `scripts/stop_stt.sh`), de façon opportuniste (poll `/capabilities` + `ensure_ready`, sans tâche de fond). Non intrusif : ne touche que les moteurs servis par le service. Défaut `idle_timeout_s=0` = résident.
  - Scripts : `_stt_serve_lib.sh`, `launch_stt_{cohere,whisper,granite}.sh`, `stop_stt.sh`, `test_stt.sh`, `scripts/smoke_remote_stt.py`. Banc E2E : options `--remote-stt` / `--remote-inference`.
- Architecture diarisation modulaire : `BaseDiarizer` (ABC, `transcria/stt/base_diarizer.py`) factorise la logique partagée entre tous les backends — cache, extraits audio, empreintes acoustiques, fingerprint, chargement GPU. `DiarizerService` (pyannote) et `SortformerDiarizer` (NeMo) héritent de cette classe de base. `create_diarizer(config, device)` et `get_diarizer_vram_mb(backend, config)` centralisent la construction et la réservation VRAM dans `transcria/stt/diarizer_factory.py`. `list_available_backends()` retourne la liste des backends enregistrés (`pyannote`, `sortformer`). `runner.py` et `speaker_detection.py` utilisent désormais la factory au lieu d'instancier `DiarizerService` directement.
- Backend de diarisation Sortformer (`SortformerDiarizer`, `transcria/stt/sortformer_diarizer.py`) : NVIDIA diar_streaming_sortformer_4spk-v2.1 via NeMo, jusqu'à 4 locuteurs, sortie exclusive (pas de chevauchements), ~3.5 Go VRAM. Activé via `models.diarization_backend=sortformer`. `_parse_sortformer_output()` convertit les lignes `"start end speaker_N"` produites par `model.diarize()` en dict `{start, end, speaker, duration}`. `_normalize_speaker_id()` normalise `speaker_0` → `SPEAKER_00`. Fallback gracieux si NeMo est absent.
- Nouvelles clés de configuration pour le backend Sortformer : `models.diarization_backend` (par défaut `"pyannote"`) sélectionne le backend de diarisation ; section `sortformer.*` (`model_id`, `vram_mb`) ; `gpu.sortformer_vram_mb` (défaut `3500`).
- 37 nouveaux tests diarisation : `TestSortformerDiarizerParseOutput` (9 tests purs de parsing/normalisation), `TestSortformerDiarizerConfig` (6 tests instanciation, disponibilité, fallback NeMo), `TestDiarizerFactory` (9 tests factory : pyannote/sortformer/fallback/device/VRAM/liste). Tests `TestDiarizerServiceConfigInit` : `test_is_base_diarizer_subclass` ajouté (vérification héritage).
- Voix enregistrées avec consentement : nouveau module `transcria/voice/` (sujets, consentements, profils, matches, audit), menu admin/admin groupe `/admin/voices`, formulaire PDF vierge `/admin/voices/consent-form.pdf`, stockage sensible `voices/`, empreintes vocales locales avec suppression de l'audio source par défaut, matching manuel des locuteurs via `/api/jobs/<id>/speakers/voice-match`, suggestions affichées dans l'étape Participants & Locuteurs sans attribution automatique.
- Voix enregistrées : genre validé sur la fiche voix, propagation du genre dans les suggestions de matching, consultation sécurisée de la preuve signée, et protection contre l'écrasement d'un nom validé par les suggestions LLM.
- E2E applicatif `tests/test_voice_e2e.py` couvrant téléchargement du PDF vierge, création d'une voix, upload du consentement, génération d'empreinte mockée, matching d'un locuteur et affichage de la suggestion dans le wizard.
- Attribution automatique du genre par locuteur : `WorkflowRunner._assign_speaker_genders(gender_segments, turns, min_overlap_s)` (méthode statique pure) croise les segments genre horodatés d'`audio_scene.json` avec les tours pyannote de `speaker_turns.json` pour voter le genre dominant de chaque SPEAKER_XX. `_inject_speaker_genders(fs, audio_scene)` orchestre la lecture depuis le disque, met à jour `speakers/speaker_stats.json` (champ `gender`, jamais écrasé si déjà rempli par l'utilisateur) et logue le détail timing + résultat par locuteur. Appelée depuis `_run_pyannote_after_transcription` (flow résumé) ET depuis `run_diarization` (pipeline qualité, après que `audio_scene.json` soit sur disque). `_write_diarization_context` accepte un nouveau paramètre `speaker_genders` et insère une section Markdown "Genre vocal par locuteur (estimation acoustique)" pour le LLM.
- `_scene_analysis_worker.py` : champ `gender_segments` ajouté au JSON de sortie — liste `[{start, end, label}]` filtrée `male|female` uniquement. Rétrocompat totale (consommateurs existants ignorent le nouveau champ).
- 19 nouveaux tests : `TestSceneWorkerGenderSegments` (`test_audio.py`, 4 tests), `TestAssignSpeakerGenders` (8 tests purs), `TestInjectSpeakerGenders` (4 tests intégration fs), `TestWriteDiarizationContextWithSpeakerGenders` (3 tests).
- Intégration pipeline analyse de scène + séparation de sources : `PipelineService._run_audio_scene_analysis()` et `_run_source_separation()` s'exécutent avant la transcription finale. L'analyse de scène tourne dans un subprocess CPU isolé (librosa) qui se termine avant le chargement GPU. La séparation de sources utilise les signaux de scène (`has_music`) comme déclencheur prioritaire.
- Contexte de diarisation enrichi du genre vocal : `WorkflowRunner._build_gender_section(audio_scene)` génère les lignes Markdown de distribution H/F (ratio, dominant, durées) et les injecte dans `summary/diarization_context.md` si des données de genre sont disponibles.
- UI genre locuteur : bannière "Analyse acoustique globale" affichant les ratios H/F dans l'étape Participants (visible si `audio_scene.gender.has_gender_data`) ; select genre (Non déterminé / Féminin ♀ / Masculin ♂) par ligne de locuteur, valeur persistée dans `speakers/speaker_stats.json` via `SpeakerDetector.save_mapping()` (champ `gender`).
- `tests/test_pipeline_service.py` : 8 nouveaux tests couvrant l'analyse de scène (disabled/unavailable/exception/success), la séparation (decider_no/service_success/service_fails) et l'ordre des étapes (scene+sep avant transcription).
- `tests/test_workflow_runner.py` : 7 nouveaux tests `TestDiarizationContextGenderSection` couvrant `_build_gender_section` et `_write_diarization_context` avec/sans données de genre.
- `tests/test_audio.py` : tests worker scène pure (`TestAudioSceneWorkerStats`, 6 tests) + tests `AudioSceneAnalyzer` subprocess (5 tests) + 3 tests `SourceSeparationDecider` avec signaux de scène (musique prioritaire, absence de musique, fallback score).
- Mode Whisper qualité : `workflow.quality_transcription` force Whisper large-v3 en mode qualité et peut le forcer automatiquement sur diagnostic de son dégradé.
- Paramètres Whisper enrichis : timestamps mot-à-mot, seuils hallucination/logprob/compression, hotwords, prompt initial, suppression numérique optionnelle et réduction des boucles répétitives.
- Anti-hallucination ASR natif : `transcria/stt/anti_hallucination.py` détecte et réduit les boucles de répétition configurables.
- Décision qualité audio : `transcria/quality/audio_quality.py` agrège `metadata/audio_analysis.json` et `summary/summary.json`, écrit `metadata/audio_quality_decision.json` et pilote la bascule Whisper.
- VAD adaptatif : `transcria/audio/vad_adaptive.py` ajuste les seuils Silero selon la décision qualité audio.
- Alignement forcé CTC natif : `transcria/stt/forced_alignment.py` utilise `torchaudio_ctc` sans dépendance WhisperX, désactivé par défaut.
- Wildcard CTC : `_text_to_chars()` et `_build_wildcard_emission()` permettent d'aligner des segments contenant des chiffres, de la ponctuation ou tout caractère absent du vocabulaire du modèle, en étendant la matrice d'émission d'une colonne wildcard (max des scores non-blank par trame) au lieu de les supprimer silencieusement.
- Séparation de sources audio : `transcria/audio/source_separation.py` — `SourceSeparationDecider` analyse les signaux de `audio_quality_decision.json` (score VAD/hallucinations) et les signaux de scène audio (`audio_scene`) pour décider si Demucs doit être appliqué ; musique détectée → séparation prioritaire quel que soit le score. `SourceSeparationService` extrait la piste vocale avec dégradation gracieuse (demucs absent, exception → audio original conservé). Non déclenché automatiquement. Configurable via `workflow.source_separation`.
- Analyse de scène audio : `transcria/audio/scene_analyzer.py` + `transcria/audio/_scene_analysis_worker.py` — pipeline acoustique en cascade (énergie RMS → classification spectrale speech/music/noise via flatness/ZCR → estimation de genre par pitch YIN) exécuté dans un subprocess isolé. Libère la mémoire avant le chargement GPU pyannote/Whisper. Produit `has_music`, `has_noise`, `speech_ratio` et distribution H/F. Aucune dépendance modèle ML externe : utilise librosa déjà présent dans les requirements. Configurable via `workflow.audio_scene` (seuils, timeout, detect_gender).
- Réalignement locuteur/ponctuation : `transcria/stt/speaker_realignment.py` scinde les segments par timestamps mots et tours pyannote.
- Checkpoints pyannote : `speakers/diarization_checkpoint.json` permet la réutilisation des tours, `speakers/speaker_embeddings.json` stocke un checkpoint acoustique par locuteur.
- Gestion des mots de passe : route `/account/password` pour changement par l'utilisateur avec mot de passe actuel, confirmation et longueur minimale ; reset admin clarifié avec confirmation.
- Gestion des groupes utilisateurs : tables `groups` / `group_memberships`, `GroupStore`, routes `/admin/groups`, admins de groupe, visibilité automatique des jobs entre membres d'un même groupe.
- Scripts LLM génériques : `scripts/stop_llm_backend.sh` (arrêt par port/PID file/pattern) et `scripts/stop_arbitrage_llm.sh` (wrapper standard). `stop_qwen.sh` et `stop_qwen_vllm.sh` restent des wrappers legacy.
- Configuration LLM générique : `services.arbitrage_llm_port`, `services.llm_cleanup_ports`, compatibilité lecture avec `qwen_port` et `vllm_port`.
- Configuration VAD fine : `workflow.vad.enabled_summary`, `enabled_final`, `threshold`, `min_speech_duration_ms`, `min_silence_duration_ms`, `speech_pad_ms`.
- Diagnostics summary ASR/VAD dans `summary/summary.json` (`level`, `flags`, ratio parole, segments courts, segments non latins).
- Garde-fous qualité SRT dans `QualityReporter` : noms de locuteurs modifiés, segments marqués étrangers, segments non latins, segments courts suspects et `review_load`.
- `quality.asr_noise_markers` : marqueurs configurables de bruit ASR court, sans modification de code.
- Support `audio_array` dans `WhisperTranscriber`, aligné avec l'interface Cohere ; Whisper est maintenant activé par le mode qualité ou par diagnostic audio dégradé.
- `docs/VAD_PYANNOTE_PISTES.md` : documentation complète sur le VAD Silero (avantages, inconvénients, métriques de détection de dégradation) et le tuning pyannote (hyperparamètres, méthode sans/avec annotations), plus pistes d'amélioration globales (checkpoint embeddings, fine-tuning ASR, session opencode persistante, validation format LLM).
- `WorkflowRunner._extract_name_hints()` (runner.py) : nouvelle méthode statique qui analyse les segments labellisés pour extraire deux types d'indices d'identification des locuteurs — apostrophes directes (locuteur A termine son tour en appelant B par son prénom juste avant que B prenne la parole) et noms propres en milieu de phrase par locuteur (mots capitalisés hors début de phrase, hors sigles, hors mots fonction). Les indices sont injectés dans une section dédiée de `diarization_context.md`.
- `diarization_context.md` enrichi : extraits de segments portés de 120 à 200 caractères (`_build_labeled_segments`), nouvelle section `## Indices pour identifier les prénoms des locuteurs` avec sous-sections `### Apostrophes directes détectées` et `### Noms propres en milieu de phrase par locuteur`, consigne enrichie (priorité aux apostrophes directes, auto-désignation comme indice fort).

### Removed
- Permission morte `MANAGE_QUEUE` supprimée : elle était définie et accordée à `admin` mais jamais vérifiée (la file utilise `_can_manage_queue()`/`_can_manage_queue_job()`, qui couvrent admins globaux **et** admins de groupe selon le périmètre). `docs/DATA_MODEL.md` mis à jour.

### Fixed
- **Page Système qui pendait** : `DashboardClient.get_system_status()` court-circuite désormais dès le 1er appel en échec (au lieu d'enchaîner 4 requêtes qui timeout) et le timeout par défaut passe de 10 s à 3 s. En tout-en-un (dashboard de ressources absent), `/system` répond immédiatement en mode dégradé au lieu d'attendre ~40 s ; un warning est logué.
- **Verrouillage du dernier administrateur empêché** : `user_edit` refuse désormais de rétrograder ou désactiver le dernier administrateur global actif (`UserStore.count_active_admins()` + helper pur `_removes_last_active_admin`), avec message et log. Aligne le comportement sur la garde déjà présente pour les admins de groupe.
- **Audit des membres de groupe** : l'ajout et le retrait d'un membre de groupe (qui modifient la visibilité croisée des jobs) sont maintenant journalisés (`group_member_add`, `group_member_remove`), comme les autres opérations de groupe.
- `WorkflowRunner._apply_speaker_roles()` : propagation des noms LLM vers `speaker_stats.json` et `speaker_mapping.json` déplacée hors du bloc `if updated or created:` — elle était ignorée quand `participants.json` était déjà à jour, empêchant l'affichage des noms dans l'étape Locuteurs.
- `web/routes.py` enrichissement étape 5 : le champ `mapped_name` n'était pas mis à jour depuis `participants.json` — les noms saisis dans Participants n'apparaissaient pas dans la liste Locuteurs. Fix : mise à jour `mapped_name` avec protection anti-SPEAKER_XX.
- Pré-remplissage Participants & Locuteurs : séparation robuste entre `label` et `role` pour les formats `SPEAKER_XX [Fonction A] : rôle` et `SPEAKER_XX : Fonction A — rôle`; l'UI et `_apply_speaker_roles()` normalisent aussi les anciens résumés déjà produits.
- `SpeakerDetector.save_mapping()` réécrit `speaker_stats.json` après mapping afin d'éviter un état stale `validation: pending`.
- Généralisation des arrêts de backends LLM concurrents : plus de dépendance structurelle à vLLM dans le chemin principal.
- Parser `_parse_structured_summary()` : les vrais placeholders `non identifiable` sont ignorés, mais un rôle contenant ces mots n'est plus rejeté quand la ligne contient un vrai `SPEAKER_XX [label]`.

### Added
- `summary_prompt.txt` v2.0 : restructuration complète — 10 sections numérotées, double passe formalisée (§5), règles explicites quoi lister / quoi exclure (§6.1/6.2), hiérarchie `### Passe 1` / `### Passe 2` correcte, `(non identifiable)` aligné sur le parser Python, séparateur `||` pour contextes multiples, exemples de format (§6.9), `Tu dois utiliser les outils Read et Write` en §10, vérification finale 12 points. Compatibilité totale avec `_parse_structured_summary()`.
- `correction_prompt.txt` v1.7 : vérification par sous-agent (section 15) — après écriture des deux fichiers, un sous-agent relit le SRT corrigé et le lexique depuis le disque, croise avec les corrections déclarées dans le rapport, corrige les variantes restantes ou les hallucinations de rapport, et ajoute une section `## Vérification sous-agent` dans `correction_report.md`. Étape 13 ajoutée à la procédure d'exécution.
- `correction_prompt.txt` v1.6 : anti-split SRT — règles absolues dans SORTIES (totalité des segments dans un seul `transcription_corrigee.srt`, séparation stricte SRT/Markdown entre les deux fichiers), checks 11 et 12 en VÉRIFICATION FINALE (complétude SRT, séparation fichiers), INSTRUCTIONS mises à jour. Instruction inline `run_correction()` (opencode_runner.py) renforcée avec les mêmes contraintes.
- `correction_prompt.txt` v1.5 : règle `mapped_name` immuable — le modèle recopie le `mapped_name` verbatim (casse, accents, orthographe) sans aucune normalisation ni interprétation. Trois niveaux de défense : définition en Section 1, extraction préalable de la table `speaker_id → mapped_name` avant tout segment (Étape B de la PREMIÈRE ACTION), vérification finale (check 10). Clarification de la sémantique de `replace_by` vide.
- Logs WARNING dans `_parse_structured_summary()` (opencode_runner.py) pour les cas d’échec de parsing : sections `## Participants probables` et `## Termes suspects/douteux` introuvables, champs critiques non extraits (`title_suggere`, `type_suggere`, `sujet_suggere`), termes à zéro malgré section présente.
- Logs WARNING dans `_apply_llm_suggestions()` (runner.py) quand le résumé est indisponible (sentinel) et quand des champs LLM restent vides après parse.
- Logs WARNING dans `run_summary()` (opencode_runner.py) pour les chemins de fallback (`summary.md` absent, repli sur glob `*.md` ou stdout) et le résumé vide après exécution opencode.
- Pré-remplissage automatique des rôles participants : la LLM de résumé détecte les rôles SPEAKER_XX et les écrit dans `context/participants.json` après la création du mapping locuteurs (section 5 du wizard pré-remplie).
- Stockage des rôles LLM dans `meeting_context.json[“speaker_roles_llm”]` pour persistance inter-phases et réapplication après mapping.
- Récupération des processus opencode orphelins au démarrage du service (`job_executor._kill_orphaned_opencode`) — les jobs interrompus pendant une inférence LLM ne bloquent plus les GPUs.
- Suivi des PID opencode par fichier `.opencode.pid` dans le répertoire du job (jamais de kill aveugle par nom de processus).
- `OpenCodeRunner` utilise `subprocess.Popen` + `_terminate_proc()` (SIGTERM puis SIGKILL) à la place de `subprocess.run()` qui ne tuait pas le processus en cas de timeout.
- Endpoint `POST /api/jobs/<id>/speakers/map` réapplique maintenant les rôles LLM en production après la création du mapping.
- Parser `_parse_structured_summary()` supporte deux formats SPEAKER_XX : `SPEAKER_XX [label] : rôle` (Format A) et `SPEAKER_XX : rôle` (Format B sans label).
- `summary_prompt.txt` v1.3 : chasse systématique aux variantes STT en deux passes, format SPEAKER_XX obligatoire si diarization fournie.
- Test E2E : pyannote lancé en pré-résumé si `diarization_context.md` absent, puis rôles appliqués après l’étape mapping.

### Changed
- `PipelineService._define_pipeline_steps()` utilise `functools.partial` au lieu de lambdas pour rendre les captures d'arguments explicites.
- Documentation README/TODO/install/technique clarifiée : Qwen est un exemple historique ou un alias legacy, pas une dépendance applicative de la LLM d'arbitrage.
- Worker interne sérialisé pour exécuter les traitements longs hors de la requête HTTP.
- Endpoint `/ready` pour distinguer l’état “process vivant” et “service prêt”.
- Endpoint `/metrics` enrichi avec la capacité et l’activité du worker.
- Script `scripts/bootstrap_config.py` pour générer un `config.yaml` prérempli à partir de l’environnement détecté.
- Workflow GitHub Actions pour exécuter la suite pytest.
- `SECURITY.md` pour documenter le signalement et le périmètre sécurité.
- L’API `POST /api/jobs/<id>/process` planifie désormais le traitement en arrière-plan et répond immédiatement.
- Les transitions de workflow liées au pré-traitement et au lancement de traitement sont centralisées.
- Le logging structuré conserve le contexte `job_id` et `step` hors requête Flask.
- La documentation active a été réalignée sur le mode service longue durée.

### Fixed
- Warning explicite lors de la création du premier admin si le mot de passe initial reste `admin-change-me`, `CHANGE-ME` ou vide.
- `_apply_llm_suggestions()` : faux positif silencieux — le test `”indisponible” in summary_text.lower()` déclenchait un early return quand le résumé LLM mentionnait légitimement le mot “indisponible” dans son contenu (ex : “fallback quand X est indisponible”), laissant `meeting_context.json` non mis à jour malgré un résumé valide. Remplacé par une comparaison exacte à la sentinelle `”Résumé indisponible.”`.
- `_apply_llm_suggestions()` : suppression du double header `# Résumé de contrôle` dans `summary.md` — opencode écrit ce header lui-même, `_apply_llm_suggestions` n’ajoute plus que l’extrait de transcription en fin de fichier (et seulement s’il est non vide).
- Régression de supervision causée par l’absence de `/health` et `/metrics`.
- Gestion plus sûre des relances de jobs bloqués et des annulations.
