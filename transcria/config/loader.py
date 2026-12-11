import contextlib
import copy
import os
import tempfile

import yaml

_DEFAULT_CONFIG = {
    "server": {"host": "0.0.0.0", "port": 7870, "debug": True},
    # Rôle du process (Phase B / C1) : all (tout-en-un, défaut) | web | scheduler.
    # Surchargé par la variable d'environnement TRANSCRIA_ROLE.
    "runtime": {"role": "all"},
    # shared_backend : fs (défaut, disque local/NFS) | pg (fichiers de jobs répliqués via
    # PostgreSQL — requis en split web/scheduler multi-machines sans filesystem partagé).
    "storage": {"jobs_dir": "./jobs", "database_url": "sqlite:///transcrIA.db", "shared_backend": "fs"},
    "voice_enrollment": {
        "enabled": False,
        "storage_dir": "./voices",
        "require_active_consent": True,
        "delete_source_audio_after_embedding": True,
        "allow_global_profiles": False,
        "require_explicit_job_group_for_multi_group_users": True,
        "embedding": {
            "backend": "pyannote",
            "model_id": "pyannote/speaker-diarization-community-1",
            "model_revision": "",
            "expected_dim": None,
            "normalization": "l2",
            "min_speech_duration_s": 8.0,
            "min_segment_duration_s": 1.5,
            "max_segments_per_speaker": 5,
            "exclude_overlap": True,
        },
        "matching": {
            "enabled_after_summary": True,
            "suggestion_threshold": 0.75,
            "high_confidence_threshold": 0.85,
            "min_top2_margin": 0.08,
            "max_candidates_per_speaker": 2,
            "stale_profiles_are_matchable": False,
        },
        "consent": {
            "current_form_version": "voice-consent-v1",
            "allow_expiration": False,
            "validity_days": None,
            "proof_allowed_extensions": ["pdf", "png", "jpg", "jpeg"],
            "max_proof_size_mb": 25,
        },
    },
    "auth": {"enabled": True, "first_admin_username": "admin", "first_admin_password": "",
             "session_lifetime_hours": 12,
             # Backend d'identité (docs/GESTION_IDENTITE.md) : local = historique.
             # Valeurs futures par lot : proxy, ldap — REFUSÉES tant que non livrées.
             "backend": "local",
             # Connecteur OIDC (lot 1) — inerte tant que backend != oidc.
             "oidc": {"issuer": "", "client_id": "", "client_secret": "",
                      "client_secret_env": "", "scopes": "openid profile email",
                      "leeway_s": 30, "button_label": ""},
             # Proxy de confiance (Authelia, oauth2-proxy…) : en-têtes crus
             # UNIQUEMENT depuis trusted_ips (adresse socket, jamais XFF).
             "proxy": {"trusted_ips": [], "user_header": "Remote-User",
                       "groups_header": "Remote-Groups", "name_header": "Remote-Name",
                       "email_header": "Remote-Email", "auto_login": True},
             # LDAP / Active Directory direct : canal chiffré obligatoire (LDAPS ou
             # StartTLS) sauf allow_plaintext explicite ; le compte de service lit,
             # l'utilisateur prouve son mot de passe (docs/GESTION_IDENTITE.md §3.4).
             "ldap": {"servers": [], "use_ssl": True, "start_tls": False,
                      "allow_plaintext": False, "tls_ca_file": "",
                      "bind_mode": "service", "service_dn": "", "service_password": "",
                      "service_password_env": "", "base_dn": "",
                      "user_filter": "(&(objectClass=user)(sAMAccountName={username}))",
                      "user_dn_template": "", "id_attr": "objectGUID",
                      "username_attr": "sAMAccountName", "display_name_attr": "displayName",
                      "email_attr": "mail", "resolve_nested_groups": False,
                      "connect_timeout_s": 5, "receive_timeout_s": 10},
             # Mapping groupes fédérés → rôle (commun oidc/proxy/ldap) — défaut deny.
             "role_mapping": {"claim": "groups", "rules": [], "default": "deny"}},
    "gpu": {
        "cohere_vram_mb": 6000,
        "pyannote_vram_mb": 2000,
        # Empreinte TOTALE de la LLM d'arbitrage (tous GPU confondus) et cartes utilisées
        # par son script de lancement (CUDA_VISIBLE_DEVICES/tensor-split). None = tous les
        # GPU visibles. La vérification/réservation se fait PAR GPU (total ÷ nb cartes).
        # ⚠ llm_gpu_indices DOIT refléter le script réel (le doctor compare au
        # --tensor-split) : déclarer moins de cartes que le split laisse l'allocateur
        # poser d'autres modèles sur les cartes manquantes → segfault OOM au lancement
        # (vécu 2026-07-30 : split 3 cartes, config [0], façade STT sur la carte 2).
        # Référentiel : index nvidia-smi de la MACHINE (ne pas poser CUDA_VISIBLE_DEVICES
        # sur le process du service — le doctor le signale ; le confinement GPU se fait
        # dans les scripts moteurs).
        "llm_vram_mb": 60000,
        "llm_gpu_indices": None,
        # Cartes hétérogènes / tensor-split inégal : part RÉELLE par GPU (liste alignée
        # sur llm_gpu_indices, ex. [18000, 6000] pour 24+8 Go). None = répartition égale.
        "llm_vram_mb_per_gpu": None,
        "granite_vram_mb": 6000,
        "voxtral_vram_mb": 11000,
        "moss_vram_mb": 4000,
        "parakeet_vram_mb": 8000,
        "sortformer_vram_mb": 3500,
        # Nemotron 3 (audio.cpp, BF16) : ~1 Go annoncé par l'amont ; 2 000 laisse la marge
        # des longues réunions. Ignoré quand nemotron_diar.backend = cpu (aucune VRAM).
        "nemotron_diar_vram_mb": 2000,
        "min_free_vram_mb": 4000,
        # Politique de récupération VRAM à l'admission d'un job bloqué :
        #   own-only  (défaut) : n'arrête QUE nos propres process gérés inactifs (LLM
        #                        d'arbitrage trackée) ; ne touche jamais un process tiers.
        #   aggressive          : préempte aussi les serveurs d'inférence tiers
        #                        (kill_patterns), UNIQUEMENT dans la fenêtre calendaire
        #                        `force_gpu`. À réserver à un GPU dédié à TranscrIA.
        "preemption": "own-only",
    },
    "services": {
        "arbitrage_script": "./scripts/launch_arbitrage.sh",
        "stop_script": "./scripts/stop_arbitrage_llm.sh",
        "arbitrage_log_path": "",
        "arbitrage_llm_port": 8080,
        "arbitrage_llm_start_timeout_s": 900,
        "arbitrage_api_model_id": "",
        "llm_cleanup_ports": [8000],
    },
    "models": {
        "stt_backend": "cohere",
        # Backend dédié à la PHASE RÉSUMÉ (transcription rapide du wizard) :
        # null = même backend que le pipeline (comportement historique). Un moteur
        # rapide (ex. "kroko", CPU pur) accélère la phase la plus visible sans
        # toucher à la qualité du SRT final. Bascule du défaut : après bench.
        "summary_stt_backend": None,
        # Backend de la CHAÎNE LIVE (temps réel, faible latence) : null = pas de
        # chaîne live (comportement historique). Distinct du STT de référence du
        # pipeline (docs/TEMPS_REEL_REUNIONS.md, couture 3). Moteurs *conçus*
        # streaming : nemotron-streaming, kyutai, voxtralrt — jamais un batch.
        "live_stt_backend": None,
        # « auto » (0.4.7) : Nemotron 3 de 1 à 8 voix (sans token, secondes), pyannote au-delà
        # ou pour un comptage exact — cf. diarizer_factory.resolve_auto_backend. Les
        # configurations existantes gardent leur valeur explicite.
        "diarization_backend": "auto",
        # Mise à niveau : proposer « auto » aux configs antérieures (pyannote/sortformer
        # explicites) sur la page Modèles, l'accueil et le doctor — false = ne plus proposer.
        "diarization_suggest_auto": True,
        "default_stt_model": "cohere-transcribe-03-2026",
        "fallback_stt_model": "large-v3",
        # Repo HF (auto-résolu/téléchargé) ou chemin local d'un modèle pré-téléchargé.
        "cohere_model_path": "CohereLabs/cohere-transcribe-03-2026",
        "cohere_model_revision": "",
        "pyannote_model": "pyannote/speaker-diarization-community-1",
    },
    # Temps réel & connecteurs de réunion (docs/TEMPS_REEL_REUNIONS.md). Tout est
    # OPT-IN, défaut OFF : sans activation, aucune route façade n'existe et la
    # surface d'API par défaut est strictement inchangée.
    # Réunions côté utilisateur (vague 3, docs/archive/UI_REUNIONS_WORKFLOW.md) : l'INTENTION
    # (« le bot rejoint telle réunion à telle heure ») et son exécution. OPT-IN : false =
    # ni API /api/meetings ni carte « Réunion » à la création de job.
    "connectors": {
        "meetings": {
            "enabled": False,
            # Comptes de SERVICE autorisés à opérer le meeting-runner (claim des intentions,
            # relais d'états, rattachement d'audio). Attribution NOMINATIVE — jamais par rôle
            # (la référence de réunion déchiffrée passe par ce canal). Cf. revue sécurité.
            "runner_usernames": [],
            # Pistes SÉPARÉES (vague 5) : gardes d'ingestion des parts `track_<id>` —
            # au-delà, les pistes sont rejetées EN BLOC et l'ingestion continue en mode
            # mix (le manifeste l'annonce). Le bot a son propre plafond local (16).
            "max_tracks": 16,
            "max_track_mb": 512,
            # Identités de PLATEFORME saisies par l'interface admin (« l'admin ne touche
            # que l'interface ») : {NOM_ENV: valeur} — clés admises = celles des fiches du
            # catalogue (requires). Secrets masqués à l'affichage, remis au runner PAR LE
            # CLAIM (seul canal où les secrets sortent), jamais dans argv. L'environnement
            # du runner reste un repli machine. ⚠ Périmètre revue sécurité Opus 5.
            "platform_env": {},
            # Réunions Meet à SURVEILLER — liens ou codes saisis dans l'interface admin.
            # C'est de la DONNÉE d'intention : le portail n'a pas le droit d'appeler Google
            # (il n'importe jamais `connector_service`), c'est le service Meet qui lit cette
            # liste et crée/supprime les abonnements pour l'y conformer. Même doctrine que
            # `meeting_connectors.yaml` : ce qui doit remonter à l'UI passe par la donnée.
            "meet_spaces": [],
            # Suivi en direct (vague 5, D5.5) : plafond du fichier `live/captions.jsonl`
            # par job — au-delà, troncature de TÊTE annoncée dans le flux. Le direct est
            # PROVISOIRE : le pipeline batch reste la référence (ADR-001 D5).
            "max_caption_lines": 2000,
        },
    },
    "live": {
        # Façade STT keystone : POST /v1/audio/transcriptions (OpenAI-audio) +
        # ingestion fichier POST /v1/audio/ingest (→ job). false = endpoints absents
        # (404). Rend TranscrIA feedable par les connecteurs de réunion et le micro.
        "facade": {
            "enabled": False,
            # Nœud de calcul qui exécute le STT de la façade (ex. http://127.0.0.1:9000).
            # VIDE = inférence DANS LE PROCESS WEB (historique) : le modèle y reste résident
            # et occupe la VRAM de la frontale, et un rôle `web` sans GPU ne peut pas
            # répondre. À renseigner dès qu'un service d'inférence est déployé.
            "inference_url": "",
            "inference_timeout_s": 300,
            # Plafonds de l'endpoint STT SYNCHRONE (/v1/audio/transcriptions) : il
            # occupe un worker gunicorn sync le temps de l'inférence, donc réservé
            # aux extraits COURTS (dictée, fenêtre live). Au-delà → 413 + renvoi vers
            # /v1/audio/ingest (asynchrone, mise en file).
            # - taille : garde grossier (25 Mo = défaut OpenAI) — MAIS un conteneur
            #   compressé (opus) de 25 Mo peut décoder des heures : proxy insuffisant ;
            # - durée : le VRAI garde (sonde ffprobe avant inférence). 600 s = 10 min.
            # Déchargement du transcripteur de façade après N s sans requête (0 = jamais).
            # Sans lui, le modèle chargé PAR le live reste résident dans le process web et
            # peut bloquer le placement de la LLM d'arbitrage (vécu au gate Jitsi réel).
            "idle_unload_s": 600,
            "max_sync_audio_mb": 25,
            "max_sync_duration_s": 600,
        },
    },
    "cohere": {
        "chunk_length_s": 30,
        "max_new_tokens": 448,
        "punctuation": True,
        "repetition_penalty": 1.2,
        "no_repeat_ngram_size": 4,
        "collapse_repetition_loops": True,
        "repetition_loop_min_repeats": 4,
        "repetition_loop_max_phrase_words": 10,
        "repetition_loop_keep_repeats": 2,
        "lexicon_biasing": {
            "enabled": False,
            "priorities": ["critique", "importante", "normale"],
            "max_terms": 300,
            "boost": 0.2,
            "start_boost": 0.05,
            "max_prefix_tokens": 20,
        },
    },
    "cohere_tf5": {
        "enabled": False,
        "tf5_site": "/tmp/transcria_tf54_site",
        "model_path": "CohereLabs/cohere-transcribe-03-2026",
        "model_revision": "",
        "timeout_s": 7200,
        "chunk_length_s": 30,
        "max_new_tokens": 448,
        "punctuation": True,
        "batch_size": 96,
        "repetition_penalty": 1.2,
        "no_repeat_ngram_size": 4,
        "collapse_repetition_loops": True,
        "repetition_loop_min_repeats": 4,
        "repetition_loop_max_phrase_words": 10,
        "repetition_loop_keep_repeats": 2,
    },
    "whisper": {
        "model_size": "large-v3",
        "compute_type": "float16",
        "cpu_threads": 4,
        "chunk_length_s": 30,
        "beam_size": 5,
        "best_of": 5,
        "vad_filter": False,
        "word_timestamps": True,
        "condition_on_previous_text": False,
        "no_speech_threshold": 0.2,
        "compression_ratio_threshold": 2.0,
        "log_prob_threshold": -1.0,
        "hallucination_silence_threshold": 3.0,
        "repetition_penalty": 1.0,
        "no_repeat_ngram_size": 0,
        "suppress_numerals": False,
        "hotwords": None,
        "initial_prompt": None,
        "lexicon_hotwords": {
            "enabled": False,
            "priorities": ["critique", "importante"],
            "max_terms": 50,
            "max_chars": 900,
            "max_tokens": 200,
            "tokenizer_model": "openai/whisper-large-v3",
            "prefix": "Termes importants :",
        },
        "collapse_repetition_loops": True,
        "repetition_loop_min_repeats": 4,
        "repetition_loop_max_phrase_words": 10,
        "repetition_loop_keep_repeats": 2,
        "forced_alignment": {
            "enabled": False,
            "backend": "torchaudio_ctc",
            "bundle_name": "VOXPOPULI_ASR_BASE_10K_FR",
            "max_segment_s": 30.0,
        },
    },
    "granite": {
        "enabled": False,
        "model_id": "./models/granite-speech-4.1-2b",
        "torch_dtype": "bfloat16",
        # 30 s : à 300 s le modèle hallucine sur réunions longues
        # (docs/archive/GRANITE_STT_EXPERIMENT.md).
        "chunk_length_s": 30,
        "max_new_tokens": 2000,
        "max_new_tokens_per_second": 8.0,
        "min_new_tokens": 64,
        "prompt_mode": "asr_punctuated",
        "prompt_asr_raw": "<|audio|>can you transcribe the speech into a written format?",
        "prompt_asr_punctuated": "<|audio|>transcribe the speech with proper punctuation and capitalization.",
        "prompt_keywords": "<|audio|>transcribe the speech to text. Keywords: {keywords}",
        "keywords": [],
        "lexicon_keywords": {
            "enabled": False,
            "priorities": ["critique", "importante"],
            "max_terms": 50,
        },
        "fix_mistral_regex": True,
        "collapse_repetition_loops": True,
        "repetition_loop_min_repeats": 4,
        "repetition_loop_max_phrase_words": 10,
        "repetition_loop_keep_repeats": 2,
    },
    "voxtral": {
        "enabled": False,
        "model_id": "./models/voxtral-mini-3b-2507",
        "torch_dtype": "bfloat16",
        "chunk_length_s": 30,
        "max_new_tokens": 2000,
        "max_new_tokens_per_second": 10.0,
        "min_new_tokens": 64,
        "collapse_repetition_loops": True,
        "repetition_loop_min_repeats": 4,
        "repetition_loop_max_phrase_words": 10,
        "repetition_loop_keep_repeats": 2,
    },
    "moss": {
        "enabled": False,
        "model_path": "OpenMOSS-Team/MOSS-Transcribe-Diarize",
        "moss_site": "./runtimes/moss_site",  # persistant — JAMAIS /tmp (purgé au reboot)
        "timeout_s": 7200,
        "max_new_tokens": 8192,
        "gap_alert_s": 10.0,
        # Enveloppe du profil single-pass srt_moss (§4.1) : au-delà, la génération
        # unique TRONQUE silencieusement (mur mesuré ~17 min) — le job est refusé
        # AVANT toute dépense GPU. Ne concerne PAS models.stt_backend=moss (historique).
        "single_pass_max_s": 600,
        "collapse_repetition_loops": True,
        "repetition_loop_min_repeats": 4,
        "repetition_loop_max_phrase_words": 10,
        "repetition_loop_keep_repeats": 2,
    },
    "kroko": {
        "enabled": False,
        "model_dir": "./models/kroko",
        "repo_id": "Banafo/Kroko-ASR",
        "variant": "128",
        "num_threads": 8,
        "decoding_method": "greedy_search",
        "tail_padding_s": 0.66,
        "segment_max_gap_s": 0.8,
        "segment_max_len_s": 15.0,
        "collapse_repetition_loops": True,
        "repetition_loop_min_repeats": 4,
        "repetition_loop_max_phrase_words": 10,
        "repetition_loop_keep_repeats": 2,
    },
    "sortformer": {
        "model_id": "nvidia/diar_streaming_sortformer_4spk-v2.1",
        "vram_mb": 3500,
    },
    # Diarisation Nemotron 3 (8 locuteurs, non gated) servie par le binaire audiocpp_cli
    # en sous-process — cf. transcria/stt/nemotron_diarizer.py.
    "nemotron_diar": {
        "cli_path": "",              # vide = <runtimes>/audiocpp/bin/audiocpp_cli
        "model_path": "",            # vide = <models>/nemotron-3-diarization/nemotron-3-diarization-bf16.gguf
        "backend": "auto",           # auto (GPU réservé par la phase, sinon CPU) | cuda | cpu
        "threads": 0,                # 0 = min(16, cœurs de la machine)
        "timeout_s": 1800,
        # Un locuteur qui parle moins que cela au total est un fantôme du modèle : ses
        # tours sont rattachés à la voix voisine (rien n'est jeté).
        "min_speaker_total_s": 2.0,
        # Deux tours consécutifs du même locuteur séparés d'au plus ce silence sont fusionnés.
        "merge_gap_s": 0.35,
    },
    "parakeet": {
        "enabled": False,
        "model_id": "nvidia/parakeet-tdt-0.6b-v3",
        "use_local_attention": True,
        "att_context_size": [256, 256],
        "decoding_strategy": "greedy_batch",
        "decoding_beam_size": 2,
        "max_chunk_duration_s": 1200,
        "collapse_repetition_loops": True,
        "repetition_loop_min_repeats": 4,
        "repetition_loop_max_phrase_words": 10,
        "repetition_loop_keep_repeats": 2,
    },
    "workflow": {
        "enable_quick_summary": True,
        "enable_speaker_detection": True,
        "enable_quality_mode": True,
        "enable_vad": True,
        "progress": {
            "enabled": True,
            "update_interval_s": 10.0,
        },
        "audio_quality": {
            "force_quality_backend": True,
            "degraded_levels": ["degrade"],
            "suspect_levels": ["suspect"],
            "min_bit_rate": 64000,
            "min_sample_rate_hz": 16000,
            "max_non_latin_segments": 2,
            "max_short_segment_ratio": 0.2,
            "min_speech_ratio": 0.35,
            "max_speech_ratio": 0.95,
            "scene_affects_quality_score": False,
            "max_scene_music_ratio": 0.15,
            "max_scene_noise_ratio": 0.20,
            "max_scene_no_energy_ratio": 0.30,
            "min_scene_speech_ratio": 0.55,
            "max_scene_problem_segments": 3,
        },
        "quality_transcription": {
            "force_stt_backend": None,
            "enabled_for_modes": [],
            "force_on_degraded_summary": False,
            "degraded_summary_levels": ["degrade"],
        },
        # WAV 16 kHz canonique produit une fois apres le preflight (opt-in §2.6) :
        # la chaine aval (scene, VAD, STT, diarisation) lit ce fichier au lieu de
        # re-decoder l'original. false = comportement historique.
        "audio_canonical_16k": {"enabled": False},
        "audio_preflight": {
            "enabled": True,
            # Réutilise le préflight de la phase analyze si l'audio n'a pas changé
            # (sortie-équivalent) ; false = recalcul systématique dans le pipeline.
            "reuse_analysis": True,
            "frame_ms": 30,
            "low_rms_threshold": 0.02,
            "very_low_rms_threshold": 0.008,
            "silence_rms_threshold": 0.003,
            "low_snr_db_threshold": 6.0,
            "narrowband_hz_threshold": 3800.0,
            "clipping_threshold": 0.98,
            "clipping_ratio_threshold": 0.001,
            # Qualification du son par fenêtre (SQUIM : STOI/PESQ/SI-SDR → difficulty_map).
            "squim": {
                "enabled": True,          # SQUIM global toujours (cheap) quand le preflight tourne
                "segment_s": 5.0,
                "hop_s": 2.5,             # pas de la frise SQUIM sur GPU (pleine résolution)
                "hop_s_cpu": 5.0,         # pas élargi en repli CPU (≈ ÷2 fenêtres → vitesse, cf. hybride)
                "device": "auto",         # auto = GPU le PLUS libre (≥ vram_mb), sinon CPU. Contourne le GPU du LLM sans le tuer.
                "vram_mb": 5000,          # VRAM requise pour placer SQUIM sur un GPU (≈4,8 Go observés + marge)
                "stoi_threshold": 0.70,
                "pesq_threshold": 2.5,
                "sisdr_threshold": 5.0,
                # difficulty_map par fenêtre : lazy (seulement si l'audio n'est pas « ok »).
                # true = toujours la calculer (utile pour constituer le corpus de bench).
                "difficulty_map_always": False,
            },
            # DNSMOS P.835 (SIG/BAK/OVRL, MOS 1-5) : perceptif, distingue bruit vs
            # parole dégradée. Modèle ONNX embarqué (CC-BY-4.0, cf. THIRD_PARTY_NOTICES.md).
            "dnsmos": {
                "enabled": True,
                "ovrl_threshold": 2.5,    # OVRL < 2.5 → qualité globale dégradée
                "sig_bak_margin": 0.0,    # SIG < BAK - marge → parole intrinsèquement dégradée
            },
            # Métriques acoustiques par fenêtre (numpy/scipy, sans dépendance lourde).
            "acoustic": {
                "enabled": True,
                "rt60_threshold": 0.6,    # réverbération longue (s)
                "snr_threshold": 6.0,     # SNR par fenêtre (dB)
                "c50_threshold": -5.0,    # clarté faible (dB)
            },
        },
        "segment_reliability": {
            "enabled": True,
            "no_speech_prob_threshold": 0.5,
            "low_word_confidence_ratio": 0.5,
            "low_word_confidence_min": 0.4,
            "micro_segment_s": 0.35,
            "short_segment_s": 0.8,
            # Débit anormalement bas sur segment long (LLM-STT sans confiances) :
            # signale un probable remplissage sur audio quasi muet, sans rien supprimer.
            "sparse_min_duration_s": 8.0,
            "sparse_words_per_second": 0.5,
            "detect_non_latin": True,
            "non_latin_char_pattern": (
                r"[\u0400-\u04FF\u0600-\u06FF\u0750-\u077F"
                r"\u4E00-\u9FFF\u3040-\u30FF\uAC00-\uD7AF]"
            ),
            "non_latin_min_chars": 2,
            "detect_generic_hallucinations": True,
            "degrade_on_text_flags": True,
            # Étage A anti-hallucination : suppression d'un segment quand une signature
            # `delete` du catalogue par moteur (transcria/data/hallucination_signatures.yaml)
            # est CORROBORÉE par l'acoustique (segment muet/musical). Toujours tracée
            # dans metadata/removed_hallucinations.json + rapport qualité.
            "delete_confirmed_hallucinations": True,
            "generic_hallucination_patterns": [
                r"\bpour plus d['’]informations\b",
                r"\babonnez[- ]?vous\b",
                r"\bcontactez[- ]?nous\b",
                r"\bsite web\b",
                r"\bregard[ée] cette vid[ée]o\b",
                r"\bsous[- ]?titrage\b",
                r"\bradio[- ]?canada\b",
                r"\buniversit[eé] d['’]ottawa\b",
                r"^\s*thank\s+you\s*[.!?…]*\s*$",
                r"^\s*thank\s+you\s+very\s+much\s*[.!?…]*\s*$",
                r"^\s*thanks\s*[.!?…]*\s*$",
            ],
        },
        # Phase Résumé « diariser d'abord » (étude docs/ATTRIBUTION_LOCUTEURS_RESUME.md,
        # option A) : la détection des locuteurs tourne AVANT la transcription rapide, qui
        # est alors découpée par tours exclusifs — chaque segment naît avec son locuteur, la
        # LLM lit une transcription entièrement attribuée. false = ordre historique
        # (STT par blocs VAD/30 s, diarisation ensuite). En cours de MESURE.
        "summary_by_turns": True,
        # « Discuter avec mes réunions » (docs/DISCUTER_REUNIONS.md) : demandes consommées par le
        # worker sous verrou LLM ; plafonds dimensionnés sur la mesure des fiches (lot 0).
        "ask_meetings": {
            "enabled": True,
            "max_cards": 40,
            "max_context_tokens": 24000,
            "level2_meetings": 3,
            "context_turns": 6,
            "retention_days": 30,
            "timeout_s": 900,
            "llm_lock_timeout_s": 30,
            "max_question_chars": 2000,
            "max_answer_tokens": 1200,
        },
        "pyannote_chunking": {
            "merge_micro_chunks": True,
            "micro_chunk_s": 0.35,
            "micro_chunk_neighbor_gap_s": 0.4,
            "isolated_min_chunk_s": 0.3,
            "padding_s": 0.15,
            "max_chunk_s": 45,
            "min_chunk_s": 1.5,
        },
        "vad": {
            "enabled_summary": True,
        "enabled_final": False,
        "auto_enable_final_on_degraded": False,
            "hysteresis_enabled": False,
            "onset": 0.5,
            "offset": 0.35,
            "auto_enable_final_levels": ["degrade"],
            "adaptive": True,
            "threshold": 0.5,
            "threshold_low_quality": 0.35,
            "threshold_high_noise": 0.6,
            "threshold_final_degraded": 0.6,
            "min_speech_duration_ms": 250,
            "min_silence_duration_ms": 400,
            "min_silence_duration_ms_low_quality": 250,
            "speech_pad_ms": 200,
            "speech_pad_ms_low_quality": 350,
        },
        "transcription_cleanup": {
            "enabled": True,
            "remove_subtitle_artifacts": True,
            "remove_obvious_hallucinations": True,
            "remove_non_latin_hallucinations": True,
            "remove_generic_hallucinations": True,
            "non_latin_char_pattern": (
                r"[\u0400-\u04FF\u0600-\u06FF\u0750-\u077F"
                r"\u4E00-\u9FFF\u3040-\u30FF\uAC00-\uD7AF]"
            ),
            "non_latin_min_chars": 2,
            "non_latin_min_ratio": 0.25,
            "generic_hallucination_languages": ["fr"],
            "generic_hallucination_patterns": [],
            "isolated_noise_artifact_words": ["501"],
            "isolated_noise_artifact_max_s": 0.8,
            "merge_short_segments": True,
            "short_segment_max_s": 0.45,
            "short_segment_max_words": 2,
            "merge_gap_s": 0.5,
            "merge_max_chars": 220,
            "subtitle_artifact_patterns": [],
            "subtitle_artifact_words": [],
        },
        "stt_corpus": {
            "enabled": True,
        },
        # Multi-STT ciblé EXPÉRIMENTAL : les segments chevauchant des fenêtres
        # dégradées de la difficulty_map sont retranscrits par un 2e moteur, puis la
        # LLM d'arbitrage choisit (A/B). Distinct de stt_hybrid (prototype hors
        # pipeline qui compare N transcriptions COMPLÈTES par fenêtres).
        "multi_stt": {
            # ON par défaut (0.3.4) : coût NUL sur audio sain (l'étape ne s'insère que
            # si le pré-vol voit des fenêtres dégradées) et best-effort intégral (VRAM
            # ou modèle secondaire manquants → étape sautée, pipeline intact).
            "enabled": True,
            # voxtral : tête-à-tête E2E réel du 2026-07-11 — remplacements tous
            # pertinents, zéro anglicisation (langue forcée nativement), et 10/20
            # candidats identiques au primaire = confirmation mutuelle gratuite.
            "secondary_backend": "voxtral",
            "levels": ["degrade"],
            "max_segments": 20,
            "min_segment_s": 0.8,
            "padding_s": 0.2,
        },
        "stt_hybrid": {
            "enabled": False,
            "primary_backend": "cohere",
            "fallback_backend": "whisper",
            "fallback_on_reliability": ["degrade"],
            "review_on_reliability": ["suspect"],
            "decision_margin": 3,
            "window_s": 30.0,
            "llm_arbitration_enabled": False,
            "write_audit_artifacts": True,
        },
        "audio_scene": {
            "enabled": False,
            "timeout_s": 120,
            "detect_gender": True,
            "thresholds": {
                "energy_ratio": 0.03,
                "min_segment_s": 0.3,
                "noise_flatness_min": 0.40,
                "music_flatness_max": 0.12,
                "music_zcr_max": 0.10,
                "music_suppress_bandwidth_hz": 3000.0,
                "female_pitch_hz": 165.0,
                "problem_segment_min_s": 2.0,
            },
        },
        "audio_scene_filter": {
            "enabled": False,
            "enabled_for_modes": ["quality"],
            "target_labels": ["music", "noise"],
            "min_segment_s": 2.0,
            "min_total_muted_s": 2.0,
            "edge_keep_s": 0.15,
            "max_intervals": 100,
            "timeout_s": 300,
        },
        "audio_normalization": {
            "enabled": False,
            "enabled_for_modes": ["quality"],
            "loudnorm_enabled": True,
            "target_i": -23.0,
            "true_peak": -2.0,
            "lra": 11.0,
            "highpass_hz": None,
            "timeout_s": 300,
            "auto_loudnorm_rms_threshold": 0.02,
            "weak_voice": {
                "enabled": True,
                "target_rms": 0.05,
                "max_gain": 8.0,
                "loudnorm_after_gain": True,
                "target_i": -23.0,
                "true_peak": -2.0,
                "lra": 11.0,
            },
        },
        "audio_denoise": {
            "enabled": False,
            "enabled_for_modes": ["quality"],
            "backend": "ffmpeg_afftdn",
            "force": False,
            "trigger_flags": ["snr_faible"],
            "noise_reduction_db": 12.0,
            "noise_floor_db": -25.0,
            "timeout_s": 300,
        },
        "source_separation": {
            "enabled": False,
            "backend": "demucs",
            "model": "htdemucs",
            "device": "auto",
            "segment_s": 10,
            "stem": "vocals",
            "decision": {
                "min_score": 3,
                "min_duration_s": 60,
                "scene_music_min_ratio": 0.80,
                "scene_music_min_duration_s": 60,
                "scene_music_min_speech_ratio_for_force": 0.08,
                "scene_noise_score_ratio": 0.35,
                "scene_noise_score": 1,
                "scene_problem_segments_score_threshold": 3,
                "scene_problem_segments_score": 1,
            },
        },
        "speaker_realignment": {
            "enabled": True,
            "min_word_overlap_s": 0.01,
            "punctuation_chars": ".,;:!?)]}»",
        },
        "execution": {"max_concurrent_jobs": 1},
        # Borne d'attente VRAM locale (0 = illimité, comportement historique). Au-delà :
        # dépassement marqué une fois par épisode (ré-alerte admin + drapeau exposé au
        # propriétaire via l'API de statut) — le job continue d'attendre, jamais de
        # bascule automatique de backend. Symétrique de inference.max_unavailable_s.
        "vram_wait": {"max_wait_s": 0},
        # Autostart du résumé dès la fin de l'upload (§5.6) : analyse + mise en file
        # du résumé en tâche de fond pendant la saisie du wizard. false = historique.
        "summary_autostart": {"enabled": False},
        # Profil de concurrence (C7/B8) : surcharges déclaratives de la classe d'une étape.
        # Ex. {"transcribe": {"class": "delegated", "resource": "stt_backend"}}. Vide = la
        # classe est dérivée automatiquement (STT distant = délégué, sinon sériel).
        "concurrency_profile": {},
        "queue": {
            "enabled": True,
            "default_priority": 50,
            "aging_enabled": True,
            "aging_interval_minutes": 30,
            "aging_max_bonus": 49,
            "poll_interval_s": 5,
            "use_listen_notify": False,
            "starvation_timeout_hours": 24,
        },
        "scheduling": {
            "enabled": False,
            "timezone": "Europe/Paris",
            "kill_patterns": [
                "vllm",
                "llama-server",
                "text-generation-server",
                "aphrodite",
                "sglang",
                "lmdeploy",
                "exllamav2",
            ],
            "windows": [],
        },
        "summary_llm": {
            "enabled": False,
            "model_id": "",
            "api_base": "http://127.0.0.1:8080/v1",
            # Garde-fou ABSOLU du run opencode, pas une estimation de durée : les vraies
            # pannes (gel, LLM injoignable) sont attrapées en ~120 s par les gardes
            # d'INACTIVITÉ. Trop bas, il tue un agent EN TRAIN de produire et la phase
            # rend un livrable vide. 120 s ne couvrait même pas le boot nominal
            # d'opencode (12-17 s) suivi d'un seul appel LLM. MESURÉ (2026-10-12) :
            # 2 163 s pour une réunion réelle de 64 min avec un modèle dense de 27B.
            "timeout_seconds": 7200,
        },
        "arbitration_llm": {
            "enabled": False,
            "model_id": "",
            "api_base": "http://127.0.0.1:8080/v1",
            # « Serveur de mon organisation » protégé par une clé : NOM de la variable
            # d'environnement qui la porte (jamais la clé) ; vide = sans clé.
            "api_key_env": "",
            # Même garde-fou pour la correction (cf. summary_llm ci-dessus).
            "timeout_seconds": 7200,
            "opencode_bin": "opencode",
            # Arrêter la LLM en fin de pipeline (rendre la VRAM tout de suite). Défaut
            # false : elle reste chargée, le job suivant la réutilise ; la VRAM est rendue à
            # la demande (une LLM inactive LANCÉE PAR TranscrIA est arrêtée quand un
            # STT/une diarisation en a besoin). Une LLM démarrée ailleurs n'est jamais arrêtée.
            "stop_after_pipeline": False,
            # Avec stop_after_pipeline: true seulement — sauter l'arrêt tant que des jobs
            # attendent en file (le suivant la réutilise chaude).
            "keep_warm": False,
            # Pré-lancer la LLM dès l'étape ANALYSE du wizard : les secondes de
            # démarrage s'absorbent pendant la saisie. false = comportement historique.
            "prelaunch_at_analyze": False,
        },
        # LLM d'arbitrage chez un FOURNISSEUR EXTERNE (services.backend: cloud, docs/LLM_CLOUD.md).
        # La clé d'API n'est JAMAIS ici : variable d'environnement du fournisseur (.env du
        # service), nommée par la table transcria/data/llm_providers.yaml ; `api_key_env` ne
        # sert qu'à un fournisseur NON listé (avec workflow.arbitration_llm.api_base).
        "llm_cloud": {
            "api_key_env": "",
            # Champs fusionnés dans le corps des appels DIRECTS (ex. {"reasoning_effort": "none"}
            # chez Ollama cloud, {"zdr": true} chez OpenRouter). Vide = corps standard.
            "extra_request_fields": {},
        },
    },
    "quality": {
        "asr_noise_markers": [
            # --- Formules courtes ambiguës (suspicieuses dans un segment < 1 s) ---
            "thank you",
            "thanks",
            "okay",
            "all right",
            "bye",
            "absolutely",
            # --- Fillers français sur silence (Whisper génère sur bruit/silence court) ---
            "voilà",
            "et voilà",
            "voilà voilà",
            "c'est bon",
            "c'est ça",
            "c'est juste",
            "d'accord",
            "tout à fait",
            "très bien",
            "bien sûr",
            "effectivement",
            "exactement",
            "parfait",
            # --- Outros YouTube / vidéo — anglais ---
            "thanks for watching",
            "thank you for watching",
            "thank you for watching please subscribe",
            "please subscribe to my channel",
            "like and subscribe",
            "don't forget to subscribe",
            "please like and subscribe",
            # --- Outros YouTube / vidéo — français ---
            "merci d'avoir regardé cette vidéo",
            "merci d'avoir regardé",
            "n'oubliez pas de vous abonner",
            # --- Outros YouTube / vidéo — autres langues (Whisper hallucine même sur audio FR) ---
            "gracias",
            "gracias por ver el video",
            "gracias por ver",
            "obrigado",
            "obrigado por assistir",
            "e aí",
            # --- Crédits sous-titrage et services de transcription tiers ---
            "subtitles by the amara org community",
            "transcription by castingwords",
            "rev.com",
            "otter.ai",
            # --- Descriptions acoustiques (Whisper remplace parfois les hallucinations par des labels) ---
            "music",
            "applause",
            "clapping",
            "typing",
            "buzzing",
            # --- Artefacts de corpus divers documentés ---
            "come on",
            "hollywood",
        ],
        "thresholds": {
            # Détection de confiance STT (Whisper word-level probability)
            # no_speech_prob > seuil → segment probablement halluciné sur silence/bruit
            "no_speech_prob_threshold": 0.5,
            # Fraction de mots avec prob < low_word_confidence_min pour déclencher l'alerte
            "low_word_confidence_ratio": 0.5,
            # Seuil de confiance individuel par mot (prob < ce seuil = mot peu fiable)
            "low_word_confidence_min": 0.4,
        },
    },
    "diarization": {
        "cache_enabled": True,
        "cache_audio_fingerprint": True,
        "embedding_cache_enabled": True,
        "embedding_clip_seconds": 12.0,
        "preload_audio": True,
        "prepare_pcm_audio": False,
        "prepare_pcm_timeout_s": 1800,
        "prepare_pcm_duration_tolerance_s": 0.25,
        "embedding_batch_size": 64,
        "segmentation_batch_size": None,
        "progress_log_enabled": True,
        "progress_log_interval_s": 30.0,
        "min_speakers": 2,
        "max_speakers": 20,
        "num_speakers": None,
        "pipeline_params": {
            "segmentation": {
                "min_duration_off": None,
            },
            "clustering": {
                "threshold": None,
                "Fa": None,
                "Fb": None,
            },
        },
    },
    "notifications": {
        "email": {
            "enabled": False,
            "smtp_host": "",
            "smtp_port": 587,
            "smtp_username": "",
            "smtp_password": "",
            "use_starttls": True,
            "use_ssl": False,
            "from_address": "",
            "from_name": "TranscrIA",
            "base_url": "http://localhost:7870",
        }
    },
    "security": {
        "retention_days": 365,
        "allow_job_delete": True,
        "max_upload_size_mb": 1024,
        # .webm = conteneur natif de MediaRecorder (micro direct, Chrome → opus) ; lu
        # par ffmpeg. Garder EN PHASE avec la détection de JobFilesystem.get_original_audio_path.
        "allowed_upload_extensions": [".mp3", ".wav", ".m4a", ".mp4", ".flac", ".ogg", ".webm"],
        # Documents présentés joints au contexte du résumé (étape 3 du wizard). Formats
        # XML modernes uniquement (extraction pur-Python) ; distinct de l'audio ci-dessus.
        "allowed_document_extensions": [".pdf", ".docx", ".pptx", ".txt"],
        "max_document_size_mb": 25,
        "max_document_chars": 12000,
        "max_documents_per_job": 15,
        "audit_retention_days": 1095,
        "lexicon_export_admin_only": False,
        # Durcissement HTTP(S) — tout OPT-IN, défaut = comportement historique inchangé
        # (dev / all-in-one en HTTP). Détail : docs/SECURITY_MODEL.md.
        "session_cookie_secure": False,   # cookie de session marqué Secure (HTTPS uniquement)
        "behind_tls_proxy": False,        # ProxyFix x_proto SEUL (jamais x_for) : connaît HTTPS + auto-Secure
        "hsts_enabled": False,            # en-tête HSTS, émis UNIQUEMENT sur une réponse HTTPS réelle
        "hsts_max_age_days": 365,         # durée du HSTS
        "csrf_origin_check": False,       # rejette un POST cookie d'origine croisée (défense CSRF en plus de SameSite)
        "csrf_tokens": False,             # jeton CSRF synchroniseur par requête mutante (défense forte)
        "csp": "off",
        "audit_retention_by_family": {
            "auth": 1095,
            "job": 1095,
            "lexicon": 1095,
            "voice": 1095,
            "config": 1095,
            "other": 1095,
        },
    },
    # Inférence distante : permet à TranscrIA d'être une frontale dont les
    # ressources GPU (diarisation, empreinte vocale, STT) tournent ailleurs —
    # ou sur la même machine via 127.0.0.1. mode="local" (défaut) = tout local,
    # aucun appel réseau : le comportement historique est strictement préservé.
    "inference": {
        "mode": "local",                       # local | remote | hybrid
        # Service Flask maison (diarisation + empreinte vocale), ex http://HOST:8002
        "url": "",
        # Failover actif/passif (C6 / B7) : liste ordonnée de nœuds (priorité = ordre).
        # La frontale vise le premier joignable et bascule automatiquement. Vide → on
        # retombe sur `url` ci-dessus (un seul nœud). Ex :
        #   [{"url": "http://gpu-1:8002", "priority": 1}, {"url": "http://gpu-2:8002", "priority": 2}]
        "nodes": [],
        "fallback_local": True,                # bascule locale si le service tombe
        # Sécurité S1.1 — le service refuse de démarrer sans posture explicite.
        # `api_key_env` est VIDE par défaut : la déclarer est un acte volontaire qui dit
        # « ce service est authentifié ». Si elle est déclarée et que la variable manque,
        # le service refuse (c'est le scénario « clé perdue au déploiement »). Sans clé du
        # tout, il faut demander le mode ouvert — réservé au développement en loopback.
        "auth": {"api_key_env": "", "api_key": "", "allow_unauthenticated": False},
        "transport": {"audio": "file_ref"},    # file_ref (mono-machine) | upload (distant)
        "resilience": {"timeout_s": 1800, "retries": 2},
        # STT via un serveur compatible OpenAI (vLLM, SGLang, … — non hardcodé),
        # endpoint /v1/audio/transcriptions, un port par moteur. Voir
        # scripts/launch_stt_*.sh. WAV/OGG acceptés, pas le MP3 (RemoteTranscriber
        # convertit automatiquement avant l'envoi).
        "stt": {
            "fallback_local": True,
            # Défaut global ; surchargeable par backend (voir ci-dessous).
            "response_format": "verbose_json",  # verbose_json (segments) | json (texte)
            "collapse_repetition_loops": True,
            # Transcription par tour en parallèle (distant uniquement). 1 = séquentiel
            # (défaut, comportement historique). >1 exploite le batching continu de vLLM.
            "concurrency": 1,
            "timeout_s": 600,
            "retries": 2,
            "auth": {"api_key_env": "TRANSCRIA_STT_API_KEY", "api_key": ""},
            "backends": {
                # url vide = ce moteur reste local même en mode remote/hybrid.
                # Exemple distant : "url": "http://127.0.0.1:8003/v1" (cohere).
                # response_format par moteur : Cohere Transcribe (vLLM) ne supporte
                # PAS verbose_json (400) → "json" (texte) ; Whisper gère les segments.
                "cohere": {"url": "", "model": "cohere-transcribe", "response_format": "json"},
                "whisper": {"url": "", "model": "whisper-large-v3", "response_format": "verbose_json"},
            },
        },
    },
    # Maintenance opérateur : dossier des sauvegardes + planification (timer systemd).
    # Géré via la page Administration → Maintenance et la CLI `transcria.maintenance.cli`.
    "maintenance": {
        "backup_dir": "./backups",
        "schedule": {
            "enabled": False,                  # timer systemd installé/activé ?
            "on_calendar": "*-*-* 02:00:00",   # syntaxe systemd OnCalendar (défaut : 02h00)
            "keep": 7,                         # rotation : nombre d'archives conservées
            "exclude_audio": False,            # sauvegardes planifiées sans les audios
            # Timer de PURGE de rétention (schedule --enable --purge) : décalé après la
            # sauvegarde pour n'effacer qu'une fois l'archive du jour produite.
            "purge_on_calendar": "*-*-* 03:30:00",
        },
        # Vérification de nouvelle version (API GitHub Releases). OPT-IN : aucun appel
        # réseau sortant par défaut — le bouton « Vérifier maintenant » de la page
        # Maintenance reste utilisable quel que soit ce réglage.
        "update_check": {
            "enabled": False,
        },
    },
    # Internationalisation de l'INTERFACE (chrome applicatif). Distinct de la langue des
    # livrables générés, qui est un réglage PAR JOB (pré-rempli par la langue détectée de
    # l'audio). default_locale = langue par défaut de l'instance ; available_locales =
    # allowlist des langues proposées (sélecteur navbar + négociation Accept-Language).
    # Ajouter une langue = ajouter un catalogue transcria/web/translations/<code>/ + son
    # code ici (aucun autre changement de code requis).
    "i18n": {
        "default_locale": "fr",
        # de/es/it = locales BÊTA (traduction machine relue, pas encore validée par un
        # natif) — badgées « bêta » dans le sélecteur tant qu'elles sont dans BETA_LOCALES.
        "available_locales": ["fr", "en", "de", "es", "it", "pt"],
    },
}

_CONFIG_PATH_ENV = "TRANSCRIA_CONFIG"
_DEFAULT_CONFIG_PATH = "config.yaml"


def _deep_merge(base: dict, override: dict) -> dict:
    result = copy.deepcopy(base)
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def get_default_config() -> dict:
    """Retourne une copie isolée de la configuration par défaut."""
    return copy.deepcopy(_DEFAULT_CONFIG)


def default_at(dotted: str):
    """Défaut d'une clé, par son chemin pointé — la SEULE source légitime.

    POURQUOI CETTE FONCTION EXISTE. Un consommateur qui écrit
    `cfg.get("gpu", {}).get("pyannote_vram_mb", 3000)` crée une seconde réponse à une
    question déjà tranchée ici. Constaté : ce défaut valait 2 000 dans ce fichier et 3 000
    dans le chemin de diarisation, si bien qu'une réservation VRAM pouvait être calculée à
    3 000 Mo là où l'admission en avait compté 2 000 — un écart qui ne se voit qu'à la
    saturation, et jamais dans un test.

    Lève sur une clé inconnue : un défaut silencieux serait exactement le problème qu'on
    ferme.
    """
    noeud: object = _DEFAULT_CONFIG
    for segment in dotted.split("."):
        if not isinstance(noeud, dict) or segment not in noeud:
            raise KeyError(f"clé de configuration inconnue : {dotted}")
        noeud = noeud[segment]
    return copy.deepcopy(noeud)


def _normalize_config(cfg: dict) -> dict:
    normalized = copy.deepcopy(cfg)
    normalized.setdefault("auth", {})["enabled"] = True
    services = normalized.setdefault("services", {})
    if "arbitrage_llm_port" not in services and "qwen_port" in services:
        services["arbitrage_llm_port"] = services["qwen_port"]
    if "llm_cleanup_ports" not in services and "vllm_port" in services:
        services["llm_cleanup_ports"] = [services["vllm_port"]]
    workflow = normalized.setdefault("workflow", {})
    vad = workflow.setdefault("vad", {})
    if "enable_vad" in workflow:
        vad.setdefault("enabled_summary", bool(workflow["enable_vad"]))
        vad.setdefault("enabled_final", bool(workflow["enable_vad"]))
    # Override d'environnement de la langue par défaut de l'instance (ergonomie Docker/CI :
    # choisir la langue sans éditer le YAML). Ignoré si hors de l'allowlist available_locales.
    env_locale = os.environ.get("TRANSCRIA_DEFAULT_LOCALE")
    if env_locale:
        i18n = normalized.setdefault("i18n", {})
        available = i18n.get("available_locales") or ["fr"]
        if env_locale in available:
            i18n["default_locale"] = env_locale
    return normalized


def _normalize_legacy_user_config(user_cfg: dict) -> dict:
    normalized = copy.deepcopy(user_cfg)
    services = normalized.get("services", {})
    if (
        isinstance(services, dict)
        and "vllm_port" in services
        and "llm_cleanup_ports" not in services
    ):
        services["llm_cleanup_ports"] = [services["vllm_port"]]
    workflow = normalized.get("workflow", {})
    if (
        isinstance(workflow, dict)
        and "enable_vad" in workflow
        and "vad" not in workflow
    ):
        enabled = bool(workflow["enable_vad"])
        workflow["vad"] = {
            "enabled_summary": enabled,
            "enabled_final": enabled,
        }
    return normalized


def _warn_removed_keys(user_cfg: dict) -> None:
    """Clés retirées, IGNORÉES avec avertissement (dépréciation douce, une version).

    L'éditeur de transcription est désormais intégré (docs/archive/EDITEUR_SRT_INTEGRE.md §8) :
    le lien vers le fork externe « SRT Editor EASY » n'existe plus. Warning retiré à la 0.2.0.

    Retirées après la 0.4.0 : trois clés validées par le schéma mais consommées NULLE PART
    (`voice_enrollment.audit.*` promettait même une journalisation d'audit qui n'a jamais
    existé — inacceptable dans un produit documenté pour un DPO ; le poll effectif de la
    file est `queue.poll_interval_s`).
    """
    import logging

    removed = []
    if isinstance(user_cfg.get("services"), dict) and "srt_editor_easy_url" in user_cfg["services"]:
        removed.append("services.srt_editor_easy_url")
    if isinstance(user_cfg.get("services"), dict) and "dashboard_llm_url" in user_cfg["services"]:
        removed.append("services.dashboard_llm_url")
    if isinstance(user_cfg.get("workflow"), dict) and "enable_external_srt_editor_link" in user_cfg["workflow"]:
        removed.append("workflow.enable_external_srt_editor_link")
    for key in removed:
        logging.getLogger(__name__).warning(
            "Clé de configuration obsolète ignorée : %s — retirez-la de config.yaml "
            "(cf. CHANGELOG : fork SRT intégré en beta.9, llmdashboard retiré en 0.2.0).", key)

    sans_effet = []
    if isinstance(user_cfg.get("voice_enrollment"), dict) and "audit" in user_cfg["voice_enrollment"]:
        sans_effet.append("voice_enrollment.audit")
    workflow_cfg = user_cfg.get("workflow")
    scheduling = workflow_cfg.get("scheduling") if isinstance(workflow_cfg, dict) else None
    if isinstance(scheduling, dict) and "poll_interval_s" in scheduling:
        sans_effet.append("workflow.scheduling.poll_interval_s")
    for key in sans_effet:
        hint = (" (le poll effectif de la file est queue.poll_interval_s)"
                if key == "workflow.scheduling.poll_interval_s" else "")
        logging.getLogger(__name__).warning(
            "Clé de configuration sans effet ignorée : %s — elle n'a jamais été consommée "
            "par le code, retirez-la de config.yaml%s.", key, hint)


def load_config(config_path: str | None = None) -> dict:
    cfg = copy.deepcopy(_DEFAULT_CONFIG)

    if config_path is None:
        config_path = os.environ.get(_CONFIG_PATH_ENV, _DEFAULT_CONFIG_PATH)

    if os.path.isfile(config_path):
        with open(config_path, encoding="utf-8") as fh:
            user_cfg = yaml.safe_load(fh)
        if user_cfg:
            user_cfg = _normalize_legacy_user_config(user_cfg)
            _warn_removed_keys(user_cfg)
            cfg = _deep_merge(cfg, user_cfg)

    return _normalize_config(cfg)


def get_config_path(config_path: str | None = None) -> str:
    return config_path or os.environ.get(_CONFIG_PATH_ENV, _DEFAULT_CONFIG_PATH) or _DEFAULT_CONFIG_PATH


#: La configuration porte des SECRETS saisis depuis l'interface (OIDC, LDAP, SMTP, identités
#: de plateformes). Elle ne doit pas être lisible par les autres comptes de la machine —
#: constaté en `0644` sur une installation réelle, alors que `.env` était bien en `0600`.
CONFIG_FILE_MODE = 0o600


def save_config(cfg: dict, config_path: str | None = None) -> str:
    """Écrit la configuration : ATOMIQUEMENT, et lisible par son seul propriétaire.

    Deux soins, deux incidents distincts qu'ils ferment :

    - **écriture atomique** (fichier temporaire puis remplacement) — une écriture directe
      interrompue laisse une configuration TRONQUÉE, que le démarrage suivant refuse ; et
      le portail lit ce fichier en permanence, y compris pendant qu'on l'écrit ;
    - **permissions** — sans `chmod`, le fichier hérite du masque et se retrouve
      world-readable avec des secrets dedans.
    """
    path = get_config_path(config_path)
    parent = os.path.dirname(os.path.abspath(path)) or "."
    os.makedirs(parent, exist_ok=True)
    # Le fichier temporaire naît dans le MÊME répertoire : `os.replace` n'est atomique que
    # sur un même système de fichiers.
    # Propriétaire CONSERVÉ : le service tourne souvent en root alors que config.yaml appartient
    # au compte d'administration — sans ça, une sauvegarde depuis l'interface rend le fichier
    # illisible au doctor, aux tests et à l'installateur lancés par ce compte (vécu 2026-11-07).
    owner: tuple[int, int] | None = None
    with contextlib.suppress(OSError):
        st = os.stat(path)
        owner = (st.st_uid, st.st_gid)
    fd, provisoire = tempfile.mkstemp(prefix=".config-", suffix=".yaml", dir=parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            yaml.safe_dump(_normalize_config(cfg), fh, allow_unicode=True, sort_keys=False)
        os.chmod(provisoire, CONFIG_FILE_MODE)
        if owner is not None and os.geteuid() == 0:
            with contextlib.suppress(OSError):
                os.chown(provisoire, owner[0], owner[1])
        os.replace(provisoire, path)
    except BaseException:
        # Ne JAMAIS laisser un fichier temporaire derrière : le répertoire de configuration
        # se remplirait de fragments porteurs de secrets.
        with contextlib.suppress(OSError):
            os.unlink(provisoire)
        raise
    return path


_config_singleton: dict | None = None


def get_config() -> dict:
    global _config_singleton
    if _config_singleton is None:
        _config_singleton = load_config()
    return _config_singleton


def set_config(cfg: dict) -> None:
    global _config_singleton
    _config_singleton = cfg
