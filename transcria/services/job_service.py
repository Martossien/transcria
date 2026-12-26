import logging
import re
from pathlib import Path
from typing import Any

from transcria.audio.analyzer import AudioAnalyzer
from transcria.audio.preflight import AudioPreflightAnalyzer
from transcria.config import get_config
from transcria.jobs import artifact_store
from transcria.jobs.filesystem import JobFilesystem
from transcria.jobs.models import JobState
from transcria.jobs.store import JobStore
from transcria.logging_setup import get_structured_logger
from transcria.quality.audio_quality import AudioQualityEvaluator
from transcria.workflow.agent_workspace import AgentWorkspace

logger = logging.getLogger(__name__)


class JobService:

    @staticmethod
    def create(owner_id: str, title: str) -> dict:
        job = JobStore.create_job(owner_id, title)
        sl = get_structured_logger(__name__)
        sl.info("Job créé", job_id=job.id, owner_id=owner_id)
        return {"job_id": job.id, "title": job.title, "state": job.state}

    @staticmethod
    def upload(job_id: str, file_data: bytes | Any, filename: str, jobs_dir: str) -> dict:
        """Enregistre l'audio d'un job. `file_data` : des `bytes`, ou un FLUX lisible par
        blocs (cf. `JobFilesystem.save_upload`, sécurité S3.4)."""
        job = JobStore.get_by_id(job_id)
        if job is None:
            return {"error": "Job introuvable"}

        fs = JobFilesystem(jobs_dir, job.id)
        result = fs.save_upload(file_data, filename)

        # Backend `pg` (split sans filesystem partagé) : l'audio doit être durable en base
        # AVANT de déclarer l'upload réussi — sinon le worker ne le verra jamais. Une
        # erreur ici doit remonter (l'utilisateur saura que l'upload a échoué).
        artifact_store.push_job_files(get_config(), job.id, prefixes=("input/",))

        stem = Path(filename).stem or filename
        current_title = (job.title or "").strip()
        if not current_title or current_title == "Réunion sans titre":
            # Même règle que web.request_helpers.clean_job_title (le nom de fichier est une saisie).
            job.title = (re.sub(r"[\x00-\x1f\x7f<>]", "", stem).strip() or "Réunion sans titre")[:255]

        JobStore.update_state(job.id, JobState.UPLOADED)

        sl = get_structured_logger(__name__)
        sl.info("Fichier uploadé", job_id=job.id, filename=filename,
                size_bytes=result.get("size_bytes", 0))

        return result

    @staticmethod
    def analyze(job_id: str, jobs_dir: str, config: dict) -> dict:
        job = JobStore.get_by_id(job_id)
        if job is None:
            return {"error": "Job introuvable"}

        fs = JobFilesystem(jobs_dir, job.id)
        audio_path = fs.get_original_audio_path()
        if audio_path is None:
            return {"error": "Aucun fichier audio"}

        result: dict = AudioAnalyzer.analyze(audio_path)
        fs.save_json("metadata/audio_analysis.json", result)
        preflight = {}
        try:
            analyzer = AudioPreflightAnalyzer(config)
            if analyzer.enabled:
                preflight = analyzer.analyze(audio_path)
                if preflight:
                    fs.save_json("metadata/audio_preflight.json", preflight)
        except Exception as exc:
            logger.warning("Pré-diagnostic audio indisponible pour %s: %s", job.id, exc)
        try:
            quality_decision = AudioQualityEvaluator(config).evaluate(
                result,
                _quality_summary_from_preflight(preflight),
            )
            fs.save_json("metadata/audio_quality_decision.json", quality_decision)
        except Exception as exc:
            logger.warning("Décision qualité audio indisponible pour %s: %s", job.id, exc)

        # Résumé audio compact en base (queryable à travers les jobs, sans la frise
        # par fenêtre qui reste dans le JSON). Première brique d'un corpus pour calibrer
        # l'arbitrage STT (difficulté ↔ moteur ↔ qualité). Best-effort, jamais bloquant.
        summary = _audio_summary_from_preflight(preflight)
        if summary:
            try:
                JobStore.update_extra_data(
                    job.id, lambda extra: {**extra, "audio_summary": summary}
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("Résumé audio non persisté pour %s: %s", job.id, exc)

        # L'état n'avance vers ANALYZED que depuis UPLOADED/ANALYZED : l'autostart analyse en
        # arrière-plan (plus d'une minute avec DNSMOS) pendant que l'utilisateur peut déjà avoir
        # lancé le résumé — vécu 2026-11-07 : SUMMARY_RUNNING écrasé en ANALYZED, puis un second
        # résumé enfilé et exécuté EN PARALLÈLE du premier (fichiers canoniques altérés).
        current = JobStore.get_by_id(job.id)
        if current is not None and current.state in (JobState.CREATED.value, JobState.UPLOADED.value, JobState.ANALYZED.value):
            JobStore.update_state(job.id, JobState.ANALYZED)
        else:
            logger.info("Analyse audio terminée sans toucher à l'état du job %s (%s) — une étape a déjà pris la main",
                        job.id, getattr(current, "state", "?"))

        sl = get_structured_logger(__name__)
        sl.info("Audio analysé", job_id=job.id,
                duree=result.get("duration_seconds", 0),
                codec=result.get("codec", "?"),
                audio_risk=preflight.get("risk_level"),
                audio_flags=preflight.get("flags"))

        return result

    @staticmethod
    def get_context(job_id: str, jobs_dir: str) -> dict:
        fs = JobFilesystem(jobs_dir, job_id)
        job = JobStore.get_by_id(job_id)

        summary = fs.load_text("summary/summary.md") or ""
        meeting_ctx = fs.load_json("context/meeting_context.json") or {}
        lexicon = fs.load_json("context/session_lexicon.json") or []
        speaker_stats = fs.load_json("speakers/speaker_stats.json") or {}
        speaker_mapping = fs.load_json("speakers/speaker_mapping.json") or {}
        participants = fs.load_json("context/participants.json") or []
        analysis = fs.load_json("metadata/audio_analysis.json") or {}
        quality_report = fs.load_json("quality/quality_report.json") or {}

        merged = _merge_speakers_with_participants(speaker_mapping, participants)

        return {
            "job": job,
            "summary": summary,
            "meeting_context": meeting_ctx,
            "lexicon": lexicon,
            "speakers": speaker_stats.get("speakers", []),
            "speaker_count": speaker_stats.get("speaker_count", 0),
            "speaker_mapping": merged,
            "participants": participants,
            "analysis": analysis,
            "quality_report": quality_report,
        }

    @staticmethod
    def delete(job_id: str, jobs_dir: str, agent_work_dir: str | None = None) -> bool:
        job = JobStore.get_by_id(job_id)
        if job is None:
            return False
        fs = JobFilesystem(jobs_dir, job.id)
        fs.cleanup()
        # Scratch d'agent conservé après échec : vit hors de job_dir (cf. AgentWorkspace),
        # donc non couvert par rmtree(job_dir) ci-dessus — purge explicite pour éviter
        # les orphelins sous agent_work_dir. No-op si rien à supprimer (cas nominal :
        # cleanup(success) a déjà purgé).
        AgentWorkspace.purge_job(agent_work_dir, job.id)
        # Purge explicite des blobs (la FK CASCADE est une ceinture supplémentaire ;
        # inconditionnel : la table peut contenir des lignes d'une période en backend pg).
        artifact_store.delete_job_files(job.id)
        JobStore.delete_job(job.id)
        logger.info("Job supprimé: %s", job.id)
        return True


def _merge_speakers_with_participants(
    mapping: dict, participants: list[dict]
) -> list[dict]:
    result = []
    for spk_id, info in (mapping or {}).items():
        entry: dict = {
            "speaker_id": spk_id,
            "name": info if isinstance(info, str) else (info.get("name", spk_id) if isinstance(info, dict) else spk_id),
            "participant_id": info.get("participant_id", "") if isinstance(info, dict) else "",
        }
        if isinstance(info, dict) and info.get("participant_id"):
            for p in participants:
                if p.get("id") == info["participant_id"]:
                    entry["participant"] = p
                    break
        result.append(entry)
    return result


def _quality_summary_from_preflight(preflight: dict) -> dict:
    """Expose le pré-diagnostic sous le format attendu par AudioQualityEvaluator."""
    if not preflight:
        return {}
    level = str(preflight.get("risk_level") or "").strip()
    if not level:
        return {}
    return {"diagnostics": {"level": level}}


def _audio_summary_from_preflight(preflight: dict) -> dict:
    """Résumé audio **compact** destiné à la base (`extra_data.audio_summary`).

    Volontairement sans la `difficulty_map` (1620 fenêtres → reste dans le JSON du
    job) : on n'expose que des scalaires agrégés, requêtables à travers les jobs pour
    échantillonner un corpus (p. ex. « jobs `degrade_ratio > 0.5` »). Les valeurs
    absentes sont omises plutôt que mises à None."""
    if not preflight:
        return {}
    keys = {
        "risk_level": preflight.get("risk_level"),
        "flags": preflight.get("flags"),
        "duration_s": preflight.get("duration_seconds"),
        "snr_db": preflight.get("estimated_snr_db"),
        "bandwidth_95_hz": preflight.get("bandwidth_95_hz"),
        "squim": preflight.get("squim_global"),          # {stoi, pesq, sisdr}
        "dnsmos": preflight.get("dnsmos_global"),         # {sig, bak, ovrl}
        "difficulty": preflight.get("difficulty_summary"),  # {windows, degrade, …, degrade_ratio}
    }
    return {k: v for k, v in keys.items() if v is not None}
