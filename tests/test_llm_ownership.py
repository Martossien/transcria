"""Propriété de la LLM d'arbitrage : TranscrIA n'arrête que ce qu'il a lancé.

Défaut signalé (2026-12) : une LLM démarrée par un service système était arrêtée en fin
de traitement ; sortie propre ⇒ systemd ne la relançait pas ⇒ rechargement manuel.
"""
from __future__ import annotations

import json

from transcria.gpu import pid_registry, vram_manager
from transcria.gpu.pid_registry import ARBITRAGE_PID_LABEL, launched_by_us, tracked_pids_labelled
from transcria.gpu.vram_manager import VRAMManager


def _cfg(tmp_path) -> dict:
    return {
        "storage": {"jobs_dir": str(tmp_path)},
        "workflow": {"scheduling": {"pid_file": str(tmp_path / "pids.json")}},
        "services": {"backend": "script", "arbitrage_llm_port": 18080},
    }


class TestLaunchedByUs:
    def test_pid_lance_qui_ecoute_lui_meme(self):
        assert launched_by_us([100], {100}, getsid=lambda pid: 1) is True

    def test_enfant_de_la_session_du_lanceur(self):
        """Le lanceur bash démarre une session ; llama-server (exec ou enfant) en hérite."""
        assert launched_by_us([250], {100}, getsid=lambda pid: 100) is True

    def test_serveur_d_une_autre_session(self):
        assert launched_by_us([250], {100}, getsid=lambda pid: 7) is False

    def test_aucun_lancement_trace(self):
        assert launched_by_us([250], set(), getsid=lambda pid: 250) is False

    def test_session_illisible_dans_le_doute_non(self):
        def _boom(pid):
            raise ProcessLookupError(pid)
        assert launched_by_us([250], {100}, getsid=_boom) is False

    def test_personne_n_ecoute(self):
        assert launched_by_us([], {100}, getsid=lambda pid: 100) is False


class TestTrackedPidsLabelled:
    def test_ne_rend_que_le_libelle_demande(self, tmp_path):
        cfg = _cfg(tmp_path)
        pid_registry.pid_file_path(cfg).write_text(
            json.dumps({"100": ARBITRAGE_PID_LABEL, "200": "stt_engine", "x": ARBITRAGE_PID_LABEL}),
            encoding="utf-8")
        assert tracked_pids_labelled(cfg, ARBITRAGE_PID_LABEL) == {100}

    def test_fichier_absent_ou_illisible(self, tmp_path):
        cfg = _cfg(tmp_path)
        assert tracked_pids_labelled(cfg, ARBITRAGE_PID_LABEL) == set()
        pid_registry.pid_file_path(cfg).write_text("[1, 2]", encoding="utf-8")
        assert tracked_pids_labelled(cfg, ARBITRAGE_PID_LABEL) == set()


class TestOwnsArbitrageLlm:
    def _manager(self, tmp_path, monkeypatch, *, registry, listeners, sid):
        cfg = _cfg(tmp_path)
        if registry is not None:
            pid_registry.pid_file_path(cfg).write_text(json.dumps(registry), encoding="utf-8")
        monkeypatch.setattr(vram_manager, "listening_pids", lambda port: listeners)
        monkeypatch.setattr(vram_manager.os, "getsid", lambda pid: sid)
        return VRAMManager(config=cfg)

    def test_lancee_par_transcria_avant_un_redemarrage(self, tmp_path, monkeypatch):
        """Le registre persistant survit au redémarrage du service : toujours à nous."""
        mgr = self._manager(tmp_path, monkeypatch, registry={"4242": ARBITRAGE_PID_LABEL},
                            listeners=[4300], sid=4242)
        assert mgr.owns_arbitrage_llm() is True

    def test_service_systeme(self, tmp_path, monkeypatch):
        mgr = self._manager(tmp_path, monkeypatch, registry={"4242": ARBITRAGE_PID_LABEL},
                            listeners=[9000], sid=9000)
        assert mgr.owns_arbitrage_llm() is False

    def test_rien_de_trace(self, tmp_path, monkeypatch):
        mgr = self._manager(tmp_path, monkeypatch, registry=None, listeners=[9000], sid=9000)
        assert mgr.owns_arbitrage_llm() is False

    def test_lancement_de_ce_process_meme_sans_registre(self, tmp_path, monkeypatch):
        mgr = self._manager(tmp_path, monkeypatch, registry=None, listeners=[5001], sid=5000)
        mgr._arbitrage_llm_pid = 5000
        assert mgr.owns_arbitrage_llm() is True

    def test_sonde_lsof_indisponible(self, tmp_path, monkeypatch):
        mgr = self._manager(tmp_path, monkeypatch, registry={"4242": ARBITRAGE_PID_LABEL},
                            listeners=[], sid=4242)

        def _boom(port):
            raise FileNotFoundError("lsof")
        monkeypatch.setattr(vram_manager, "listening_pids", _boom)
        assert mgr.owns_arbitrage_llm() is False
