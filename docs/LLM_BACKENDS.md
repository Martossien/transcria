# Backends LLM d'arbitrage

La LLM d'arbitrage (résumé / correction / relecture via opencode) est consommée par une
API **compatible OpenAI**. TranscrIA est agnostique du moteur : le client parle HTTP à un
`base_url`, et le **cycle de vie** (démarrage, sonde, libération VRAM) est porté par un
backend dédié (`transcria/gpu/llm_backend.py`), auquel `VRAMManager` **délègue**.

## Paradigmes de cycle de vie

Le verbe « arrêter » ne veut pas dire la même chose selon le moteur — c'est la raison
d'être de l'abstraction `LLMBackend` (`unload()` / `is_loaded()`) :

| Backend | Démarrer | « Occupe la VRAM ? » (`is_loaded`) | Libérer la VRAM (`unload`) |
|---|---|---|---|
| **llama.cpp** (`script`) | `arbitrage_script` (process + PID) | port ouvert + `/v1/models` | tuer le process (`stop_script` + kill port) |
| **vLLM** (`script`) | `arbitrage_script` (`vllm serve`) | port ouvert + `/v1/models` | `stop_script` **par pattern** (`EngineCore`/`Worker_TP` — enfants réappés) |
| **Ollama** | démon persistant (`ollama serve`) | **`/api/ps` + `size_vram`** | **`ollama stop` / `keep_alive:0`** (démon conservé) |
| **http** (distant) | géré ailleurs | port ouvert + `/v1/models` | no-op (pas notre process) |
| **cloud** (fournisseur externe) | sans objet | sans objet (aucune VRAM locale) | no-op |

Point clé Ollama : le démon écoute **toujours** le port 11434 même modèle déchargé —
donc `is_loaded` interroge `/api/ps` (empreinte VRAM réelle), pas le port. La préemption
VRAM STT↔LLM (`vram_reclaim.stop_idle_arbitrage_llm`) **décharge le modèle** sans jamais
tuer le démon (il est persistant, partagé, relancé par systemd). Le démon Ollama est
d'ailleurs **exclu** des chemins de kill agressifs (`VRAMManager._NEVER_KILL`).

### Cloud (4ᵉ paradigme) — fournisseur externe, passe-plat

`services.backend: cloud` : la LLM est chez un fournisseur (`mistral`, `ollama-cloud`,
`openrouter`, `opencode`, ou `api_base` https hors table). Plan et gouvernance :
[LLM_CLOUD.md](LLM_CLOUD.md). `CloudLLMBackend` n'a **aucun cycle de vie local** : rien à
démarrer, à sonder par port ni à libérer.

| Aspect | En cloud |
|---|---|
| Démarrer / arrêter | sans objet (jamais de script, de process ni de `stop_script`) |
| VRAM | aucune réservation, aucune préemption, aucune part LLM à l'admission |
| Verrou LLM de l'allocateur | no-op (comme une LLM distante) |
| Santé | `GET /models` avec `Authorization: Bearer` (clé = variable d'environnement du fournisseur). Ce qu'il prouve est MESURÉ par le doctor (second GET sans clé) : liste exigeant la clé (Mistral) = clé acceptée ; liste publique (Ollama cloud, OpenRouter) = joignable + modèle servi, clé jugée à l'inférence ; pas de liste (opencode, 404) = « le serveur répond » suffit. Fournisseur : table qualifiée > catalogue models.dev d'opencode (URL + variable dérivées, non qualifié) > dérogation `api_base` |
| Chien de garde d'opencode | inactivité **désactivée** (pas de sonde `/slots`) ; seul le plafond absolu s'applique |
| Panne / clé révoquée | **une** reprise automatique de la phase, puis échec explicite et relançable (jamais `vram_wait`) |
| Appels directs | clé + URL de la table, pas de `chat_template_kwargs`, pas de retry sur 401/403/429/5xx, `workflow.llm_cloud.extra_request_fields` fusionné |

Les deux `model_id` (`summary_llm`, `arbitration_llm`) valent `<fournisseur>/<modèle>` et
doivent être identiques ; l'alias `arbitrage` reste réservé à la LLM locale. Redémarrage requis
à la bascule. Contrairement aux trois autres paradigmes, **les transcriptions quittent le
serveur** : validation administrateur en base, bandeau permanent, interdiction par groupe,
provenance par job (cf. [SECURITY_MODEL.md](SECURITY_MODEL.md) § 9).

### Trois modes déclarés dans l'interface (`/admin/llm-cloud`, écran « LLM d'arbitrage »)

L'administrateur **déclare** où tourne la LLM — jamais déduit de l'adresse (une plage publique
peut être un réseau interne, une adresse privée un relais vers un tiers) :

| Mode déclaré | Config écrite | Nature | Gouvernance |
|---|---|---|---|
| **Sur cette machine** | `services.backend: script`/`ollama`, hôte `127.0.0.1` (ou la photographie `services.local_llm_snapshot` prise au départ) | locale | aucune |
| **Serveur de mon organisation** | `services.backend: http`, hôte/port de l'URL, `workflow.*.api_base` (http **ou https**), `model_id: local/<alias>`, clé facultative → `workflow.arbitration_llm.api_key_env` = `TRANSCRIA_ARBITRAGE_API_KEY` (valeur dans `.env` 0600) | **locale** pour les données (LAN, VPN, plage d'adresses de l'organisation) ; **consommée, jamais gérée** : TranscrIA ne la lance, ne l'arrête ni ne la préempte — même sur `127.0.0.1` (`is_remote_arbitrage` ⇒ vrai dès que le backend est `http`) ; sonde `/v1/models` seule, aucune part VRAM à l'admission, verrou LLM neutre, ligne d'information sur la page Modèles, doctor « sans objet » pour script/placement et sonde à l'URL déclarée ; indisponible = attente/échec explicite, **jamais un lancement** (vécu 2026-11-07 : un vLLM déclaré a été tué par le script d'arrêt avant ce correctif) | journal d'audit `config_llm_mode_change` seulement — pas d'avertissement, pas de validation, pas de bandeau, pas de provenance |
| **Fournisseur externe (cloud)** | `services.backend: cloud`, `model_id: <fournisseur>/<modèle>`, clé → variable du fournisseur dans `.env` | externe | avertissement, validation administrateur, bandeau, interdiction par groupe, provenance ([LLM_CLOUD.md](LLM_CLOUD.md)) |

La clé saisie dans le formulaire est écrite côté serveur dans `.env` (quotée, 0600) et n'est
**jamais** réaffichée ni journalisée ; `opencode.json` reçoit `apiKey: "{env:VAR}"` (jamais la
valeur). La bascule prend effet au **redémarrage du service** : bouton « Redémarrer le service »
(one-shot systemd privilégié `transcria-restart.service`, patron de la restauration) ou
`sudo systemctl restart transcria` ; un bandeau sur l'écran signale qu'un changement attend
son redémarrage. Module : `transcria/llm_cloud/activation.py` (plan pur + application).

## Choisir un backend

- **Ollama** — *défaut « facile »* en all-in-one. `curl … | sh` auto-suffisant (runtime CUDA
  embarqué : aucune compilation, aucun `nvcc`, aucun token HF), modèles via `ollama pull`.
  Contrôle GPU plus grossier (`CUDA_VISIBLE_DEVICES` global au démon).
  **⚠ Pour les petits paliers (12/16/24 Go), llama.cpp est préférable** (voir ci-dessous).
- **llama.cpp** — voie *contrôle / multi-GPU avancée* : `--tensor-split`, `--fit-target`,
  quantifications exactes, budget de raisonnement. **Recommandé pour les petits paliers**
  (12/16/24) car :
  1. **Quantizations plus fines** (Q5_K_M / Q6_K / IQ4_NL) vs Q4_K_M Ollama par défaut →
     meilleure qualité de correction SRT (Qwen3.5-9B Q5 validé au bench, Q4 Ollama échec).
  2. **KV cache q8_0** (1 octet) vs fp16 Ollama (2 octets) → **2× moins de VRAM KV** →
     tient sur de plus petites cartes (9B Q5 sur 12 Go vs 9B Q4 Ollama qui dépasse).
  3. **Déterministe** — Ollama `gemma4:12b` mode thinking = 0 production 2/3 runs (Tests 6/7).
  4. **Ancré sur le bench** (`docs/archive/BENCH_LLM_PALIERS.md`, lecture humaine).
  Échelle d'obtention du binaire CUDA :
  1. détecter un `llama-server` existant ;
  2. binaire **précompilé** ai-dock (opt-in, build épinglé, **sha256 vérifié** — source
     tierce assumée) — évite `nvcc` sur distro vierge ;
  3. compiler depuis les sources **si le toolkit CUDA (`nvcc`) est présent** ;
  4. sinon échec propre → basculer sur Ollama.
- **vLLM** — moteur portable (`launch_arbitrage_vllm.sh`), notamment pour la topologie split.
  FP8 natif, tensor-parallel, batching concurrent — qualité 100/100 mesurée (Test 4).
- **http** — serveur OpenAI externe déjà en place (`workflow.arbitration_llm.api_base`).
- **cloud** — fournisseur d'inférence externe (opt-in, `services.backend: cloud`) : aucun GPU
  requis, mais **les transcriptions quittent le serveur** (validation administrateur). Voir
  la section « Cloud » ci-dessus et [LLM_CLOUD.md](LLM_CLOUD.md).

### Recommandation par palier

| Palier | Backend recommandé | Raison |
|--------|-------------------|--------|
| 12-24 Go (mono-GPU) | **llama.cpp** | Q5/Q6 + KV q8_0 = meilleure qualité + tient sur petite carte |
| 32-64 Go (multi-GPU) | Ollama ou llama.cpp | 35b Q4_K_M Ollama validé (Tests 1/5/8, 98/100) ; llama.cpp Q8 = 97/100 |
| Split (frontale + nœud) | **vLLM** | TP auto, FP8, batching, 100/100 (Test 4) |

### Cycle de vie : la LLM reste chargée (`workflow.arbitration_llm.stop_after_pipeline`)

Depuis 0.4.8, la fin d'un pipeline **n'arrête plus** la LLM : le job suivant la
réutilise (CAS A). La VRAM est rendue **à la demande** : quand un STT ou une
diarisation en manque, une LLM **inactive lancée par TranscrIA** est arrêtée
(récupération à l'admission et en cours de phase), puis relancée à la phase LLM
suivante. Une LLM démarrée **ailleurs** — service systemd, terminal, autre outil —
est consommée et **jamais arrêtée** : TranscrIA reconnaît la sienne par le registre
de PID persistant (session du lanceur), qui survit aux redémarrages du service.
Avant, l'arrêt de fin de pipeline éteignait aussi un serveur systemd ; sortie
propre ⇒ pas de relance (`Restart=on-failure`) ⇒ rechargement manuel.

`stop_after_pipeline: true` rétablit l'arrêt systématique (VRAM rendue aussitôt) ;
`keep_warm: true` le saute alors tant que des jobs attendent en file. Le coût d'un
redémarrage dépend du moteur : **~17 s** en llama.cpp (mesuré), **des minutes** en
vLLM local piloté par script. Ollama recharge seulement le modèle (démon
persistant) ; la LLM `http` distante n'est jamais arrêtée par TranscrIA.
S'ajoute `prelaunch_at_analyze: true` (pré-lancement dès l'étape analyse du
wizard) pour absorber le démarrage pendant la saisie.

## Configuration (`services`)

```yaml
services:
  # backend: "ollama"                 # auto-détecté si omis (ollama_url ⇒ ollama, …)
  # ollama_url: "http://127.0.0.1:11434"
  # ollama_model: "qwen3.5:9b"        # nom NATIF registre ; opencode voit "local/qwen3.5:9b"
  arbitrage_script: "./scripts/launch_arbitrage.sh"   # voie llama.cpp/vLLM
  stop_script: "./scripts/stop_arbitrage_llm.sh"
```

LLM chez un fournisseur externe (clé dans `.env`, jamais ici) :

```yaml
services:
  backend: cloud
workflow:
  summary_llm:     { model_id: "mistral/mistral-large-4" }
  arbitration_llm: { model_id: "mistral/mistral-large-4" }   # identique au précédent
```

`resolve_arbitrage_endpoint()` (source **unique** partagée par `VRAMManager` et le provider
opencode) renvoie l'endpoint adéquat par backend (Ollama ⇒ 11434). Le `model_id` opencode
est `local/<modèle>` ; `opencode_runner` splitte sur le premier `/` et envoie le nom nu au
backend (`qwen3.5:9b`), ce que `OllamaLLMBackend.model_id` reconstitue pour l'API native.

## VRAM : catalogue de données unique + empreinte DÉRIVÉE (jamais hardcodée)

**Source de vérité unique** : `transcria/data/llm_profiles.yaml` décrit, par moteur et par
palier, l'**identifiant** du modèle + le **contexte** (variable par palier) + la stratégie de
placement + le dtype KV — **aucune taille en dur**. La sélection (`transcria.config.llm_profiles.
select_profile`) « fait au mieux avec le matériel » : mono-GPU → meilleur modèle sur 1 carte ;
multi-GPU → on ACTIVE le multi-GPU. Surchargeable via `workflow.arbitration_llm.profiles_file`.

**L'empreinte VRAM = poids + KV-cache + marge** est **DÉRIVÉE** (`transcria/gpu/llm_footprint`),
jamais un littéral : poids = **taille RÉELLE** du fichier téléchargé (GGUF `getsize` / dossier
safetensors / `ollama /api/ps`) ; KV = **CALCULÉ** (formule archi × contexte, archi lue en
métadonnées GGUF / `config.json`) ; puis **RECALÉE par la mesure au 1ᵉʳ load**. Elle alimente
`gpu.llm_vram_mb` (réservation) → placement correct.

Pourquoi un même palier n'accueille pas le même modèle selon le moteur (compromis assumé) :

| Levier | llama.cpp | Ollama | vLLM |
|---|---|---|---|
| Granularité de quant | fine (IQ4_NL/Q5/Q6/Q8) | 1 quant/tag (~Q4_K_M) | FP8 |
| Quant du KV-cache | oui (`q8_0`) | non (fp16) | via `max-model-len` |
| Multi-carte | tensor-split | spread (`OLLAMA_SCHED_SPREAD`) | tensor-parallel (`TP`) |
| Base du palier | VRAM **totale** | par-carte → totale (spread) | VRAM **totale** ÷ TP |

Modèles par palier (ancrés bench llama.cpp ; voir le YAML pour la table exacte) : famille
**Qwen3.5-4B/9B** (palier 8 Go — llama.cpp uniquement — et petits paliers) /
**Qwen3.8-27B** (palier 32 Go llama.cpp, `qwen3.8:27b` Ollama, `Qwen3.8-27B-FP8` vLLM — chacun
validé par un E2E réel le 2026-10-01) + **Qwen3.6-35B-A3B** (paliers llama.cpp 24/48/64 — la
famille 3.8 n'a pas de 35B-A3B).
Un point mesuré de référence : `qwen3.5:9b` Ollama ≈ **14,7 Go** (poids 6,6 + KV 256K ~8).

### Réduire l'empreinte (lever la contrainte du KV grand contexte)
Le KV-cache est proportionnel au contexte — d'où le **contexte variable par palier** dans le
catalogue. Pour tenir un modèle plus gros sur une carte plus petite : baisser le contexte du
palier (`context:` dans `llm_profiles.yaml` → `--ctx-size` llama.cpp / `ARBITRAGE_MAX_LEN` vLLM
/ `OLLAMA_CONTEXT_LENGTH` Ollama).

## Un seul modèle pour résumé ET correction

Le résumé (`workflow.summary_llm`) et la correction (`workflow.arbitration_llm`) pointent
sur **le même modèle Ollama** (l'installateur écrit les deux blocs à l'identique). Le démon
Ollama garde **une seule instance résidente** (keep-alive) réutilisée par les deux phases :
pas de double chargement VRAM. Vérifiable via `curl http://127.0.0.1:11434/api/ps` (un seul
modèle listé).

## Portée v1
Ollama est câblé pour l'**all-in-one** (LLM et STT co-résidents — là où l'arbitrage VRAM
compte le plus). Le resource-node ne sert **jamais** de LLM (STT / diarize / voice-embed
uniquement). La frontale-locale et le vLLM distant restent sur leurs voies existantes.
