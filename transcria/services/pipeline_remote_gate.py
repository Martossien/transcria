"""Pré-vol des ressources distantes du pipeline (vague B2, lot 2).

Corps extrait de ``PipelineService._remote_resource_gate`` (admission §7.2 +
auto-lancement STT). Les tests substituent ``prepare_remote_resources`` ICI
(chez le consommateur), l'import étant fait en tête (vague C5).
"""
from transcria.inference.resource_gate import prepare_remote_resources
from transcria.inference.resource_status import remote_requirements
from transcria.jobs.models import Job
from transcria.jobs.store import JobStore
from transcria.workflow.outcomes import OutcomeKind, PhaseOutcome


def remote_resource_gate(config: dict, job: Job, sl, reclaim=None) -> PhaseOutcome | None:
    """Retourne None si on peut poursuivre ; sinon l'issue qui arrête le pipeline
    (FAILED, ou DEFERRED si l'indisponibilité est transitoire). Aucun coût en mode
    tout-local (sortie immédiate du gate). Voir docs/SERVICE_RESSOURCES_GPU.md §7.
    """

    # Tout-local : aucun pré-vol, aucun effet de bord (cas le plus courant).
    if not remote_requirements(config):
        return None

    try:
        since = job.get_extra_data().get("_remote_unavailable_since")
    except Exception:  # noqa: BLE001
        since = None

    verdict = prepare_remote_resources(config, unavailable_since=since, reclaim=reclaim)

    # Suivi de la durée d'indisponibilité (best-effort : nécessite un contexte DB).
    try:
        JobStore.update_extra_data(
            job.id, lambda d: {**d, "_remote_unavailable_since": verdict.unavailable_since}
        )
    except Exception:  # noqa: BLE001 — hors app context (tests) : non bloquant
        pass

    if verdict.action == "proceed":
        return None
    if verdict.action == "fail":
        sl.warning("Pré-vol ressources : ÉCHEC — %s", verdict.reason, job_id=job.id)
        return PhaseOutcome(
            OutcomeKind.FAILED,
            phase="preflight",
            reason=f"ressources_distantes_indisponibles: {verdict.reason}",
        )
    # defer (transitoire) — re-queue différé (§7.2) : le job patiente puis re-tente.
    sl.warning("Pré-vol ressources : indisponibles (transitoire) — mise en file différée (%s)",
               verdict.reason, job_id=job.id)
    return PhaseOutcome(
        OutcomeKind.DEFERRED,
        phase="preflight",
        reason=verdict.reason,
        retry_after_s=verdict.retry_after_s,
    )
