"""Tests du RemoteTranscriber — modes fichier/array, parsing, fallback.

Le client ASR est remplacé par un double qui capture le WAV envoyé. La
conversion ffmpeg (mode fichier) est remplacée par une écriture WAV directe pour
ne pas dépendre du binaire dans la CI.
"""
from __future__ import annotations

import wave
from pathlib import Path

import numpy as np
import pytest

from transcria.inference.client import InferenceRequestError, InferenceUnavailable
from transcria.stt.remote_transcriber import RemoteTranscriber


class _FakeClient:
    """Client ASR factice. `behavior` = payload dict, ou Exception à lever."""

    base_url = "http://fake/v1"
    model = "cohere-transcribe"

    def __init__(self, behavior):
        self.behavior = behavior
        self.sent_wavs: list[dict] = []

    def health(self):
        return True

    def transcribe(self, wav_path, *, language="fr", prompt=None):
        # Capturer la preuve que c'est bien un WAV lisible avant nettoyage.
        with wave.open(str(wav_path), "rb") as wf:
            self.sent_wavs.append({
                "suffix": Path(wav_path).suffix,
                "rate": wf.getframerate(),
                "channels": wf.getnchannels(),
                "language": language,
            })
        if isinstance(self.behavior, Exception):
            raise self.behavior
        return self.behavior


def _cfg():
    return {"inference": {"mode": "remote", "stt": {"fallback_local": True}}}


def test_array_mode_sends_wav_16k_mono():
    payload = {"segments": [{"start": 0.0, "end": 1.0, "text": "bonjour"}], "text": "bonjour"}
    client = _FakeClient(payload)
    rt = RemoteTranscriber(_cfg(), backend="cohere", client=client)
    audio = np.zeros(16000, dtype=np.float32)

    segs = rt.transcribe(audio_path=None, audio_array=audio, sample_rate=16000)

    assert segs == [{"start": 0.0, "end": 1.0, "text": "bonjour"}]
    assert client.sent_wavs[0]["rate"] == 16000
    assert client.sent_wavs[0]["channels"] == 1
    assert client.sent_wavs[0]["suffix"] == ".wav"


def test_file_mode_converts_then_sends(monkeypatch, tmp_path):
    src = tmp_path / "in.mp3"
    src.write_bytes(b"not-real-mp3")

    def fake_convert(inp, outp):
        with wave.open(str(outp), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(16000)
            wf.writeframes(b"\x00\x00" * 1600)
        return True

    monkeypatch.setattr(
        "transcria.stt.remote_transcriber.AudioConverter.convert_to_wav_mono_16k",
        staticmethod(fake_convert),
    )
    client = _FakeClient({"text": "salut", "duration": 2.5})
    rt = RemoteTranscriber(_cfg(), backend="whisper", client=client)

    segs = rt.transcribe(audio_path=src, language="fr")

    assert segs == [{"start": 0.0, "end": 2.5, "text": "salut"}]
    assert client.sent_wavs[0]["suffix"] == ".wav"  # MP3 jamais envoyé tel quel
    assert client.sent_wavs[0]["language"] == "fr"


def test_plain_text_single_segment_uses_array_duration():
    client = _FakeClient({"text": "un deux trois"})  # pas de segments ni duration
    rt = RemoteTranscriber(_cfg(), backend="cohere", client=client)
    audio = np.zeros(32000, dtype=np.float32)  # 2.0 s @ 16k

    segs = rt.transcribe(audio_path=None, audio_array=audio, sample_rate=16000)

    assert len(segs) == 1
    assert segs[0]["text"] == "un deux trois"
    assert segs[0]["end"] == pytest.approx(2.0)


def test_unavailable_falls_back_to_local():
    client = _FakeClient(InferenceUnavailable("server down"))
    rt = RemoteTranscriber(_cfg(), backend="cohere", client=client)

    class _Local:
        def transcribe(self, audio_path, **kw):
            return [{"start": 0, "end": 1, "text": "local-result"}]

    rt._local = _Local()
    segs = rt.transcribe(audio_path=None, audio_array=np.zeros(16000, dtype=np.float32))
    assert segs == [{"start": 0, "end": 1, "text": "local-result"}]


def test_unavailable_without_fallback_returns_error():
    cfg = {"inference": {"mode": "remote", "stt": {"fallback_local": False}}}
    client = _FakeClient(InferenceUnavailable("server down"))
    rt = RemoteTranscriber(cfg, backend="cohere", client=client)
    segs = rt.transcribe(audio_path=None, audio_array=np.zeros(16000, dtype=np.float32))
    assert len(segs) == 1 and segs[0]["error"].startswith("asr_remote_indisponible")


def test_request_error_returns_error_no_fallback():
    client = _FakeClient(InferenceRequestError("bad", status=400, code="invalid_file"))
    rt = RemoteTranscriber(_cfg(), backend="cohere", client=client)

    # Un fallback ne doit PAS être tenté sur une 4xx.
    called = {"n": 0}

    class _Local:
        def transcribe(self, *a, **k):
            called["n"] += 1
            return [{"text": "should-not-run"}]

    rt._local = _Local()
    segs = rt.transcribe(audio_path=None, audio_array=np.zeros(16000, dtype=np.float32))
    assert segs[0]["error"].startswith("asr_remote_4xx")
    assert called["n"] == 0


def test_no_client_no_endpoint_falls_back():
    # mode remote mais aucun backend configuré → client None → fallback local.
    rt = RemoteTranscriber(_cfg(), backend="cohere", client=None)
    assert rt.available is False

    class _Local:
        def transcribe(self, *a, **k):
            return [{"text": "local"}]

    rt._local = _Local()
    segs = rt.transcribe(audio_path=None, audio_array=np.zeros(16000, dtype=np.float32))
    assert segs == [{"text": "local"}]


def test_model_name_distinct_from_local():
    rt = RemoteTranscriber(_cfg(), backend="cohere", client=_FakeClient({"text": ""}))
    assert rt.model_name == "remote:cohere:cohere-transcribe"


def test_factory_routes_to_remote_when_configured():
    from transcria.stt.transcriber_factory import _should_use_remote_stt

    cfg = {"inference": {"mode": "remote", "stt": {"backends": {"cohere": {"url": "http://h/v1"}}}}}
    assert _should_use_remote_stt(cfg, "cohere") is True
    assert _should_use_remote_stt(cfg, "whisper") is False  # pas d'url
    assert _should_use_remote_stt({"inference": {"mode": "local"}}, "cohere") is False


@pytest.mark.parametrize("mode", ["remote", "hybrid"])
def test_create_transcriber_returns_remote_for_configured_backend(mode):
    """Topologie : mode remote OU hybride → RemoteTranscriber pour un backend
    dont l'URL est renseignée (construction sans réseau)."""
    from transcria.stt.transcriber_factory import create_transcriber

    cfg = {"inference": {"mode": mode, "stt": {
        "backends": {"cohere": {"url": "http://h:8003/v1", "model": "cohere-transcribe"}}}}}
    t = create_transcriber(cfg, backend="cohere")
    assert isinstance(t, RemoteTranscriber)
    assert t.model_name == "remote:cohere:cohere-transcribe"


def test_hybrid_is_mix_by_capability():
    """Hybride = mix par capacité : seul le backend avec URL part en distant ;
    les autres restent locaux (URL vide), sans appel réseau au routage."""
    from transcria.stt.transcriber_factory import _should_use_remote_stt

    cfg = {"inference": {"mode": "hybrid", "stt": {"backends": {
        "cohere": {"url": "http://h:8003/v1"},   # distant
        "whisper": {"url": ""},                    # local
    }}}}
    assert _should_use_remote_stt(cfg, "cohere") is True
    assert _should_use_remote_stt(cfg, "whisper") is False


# ── Pool multi-instance (§2.9) ──────────────────────────────────────────────────


class _PoolClient(_FakeClient):
    """Fake distinguable par URL pour tracer la distribution du pool."""

    def __init__(self, behavior, base_url):
        super().__init__(behavior)
        self.base_url = base_url


def _rt_with_pool(monkeypatch, clients):
    monkeypatch.setattr(
        "transcria.stt.remote_transcriber.build_asr_clients_from_config",
        lambda _cfg, _backend: clients,
    )
    return RemoteTranscriber(_cfg(), backend="cohere")


def test_pool_affinite_par_thread_round_robin(monkeypatch):
    """Chaque thread reçoit UNE instance (round-robin) et la garde."""
    a = _PoolClient({"text": "a"}, "http://a/v1")
    b = _PoolClient({"text": "b"}, "http://b/v1")
    rt = _rt_with_pool(monkeypatch, [a, b])

    import threading

    picked: dict[str, list] = {"t1": [], "t2": []}

    def worker(key):
        picked[key].append(rt._pick_client())
        picked[key].append(rt._pick_client())  # 2e appel : la même instance

    t1 = threading.Thread(target=worker, args=("t1",))
    t2 = threading.Thread(target=worker, args=("t2",))
    t1.start()
    t1.join()
    t2.start()
    t2.join()

    assert picked["t1"][0] is picked["t1"][1]  # affinité stable
    assert picked["t2"][0] is picked["t2"][1]
    assert picked["t1"][0] is not picked["t2"][0]  # instances distinctes


def test_pool_bascule_sur_instance_vivante(monkeypatch):
    """Instance du thread en panne → les AUTRES instances sont tentées avant
    tout repli local (une panne dégrade le débit, pas le job)."""
    down = _PoolClient(InferenceUnavailable("connexion refusée"), "http://down/v1")
    up = _PoolClient({"segments": [{"start": 0.0, "end": 1.0, "text": "ok"}]}, "http://up/v1")
    rt = _rt_with_pool(monkeypatch, [down, up])

    segs = rt.transcribe(audio_path=None, audio_array=np.zeros(1600, dtype=np.float32), sample_rate=16000)

    assert segs == [{"start": 0.0, "end": 1.0, "text": "ok"}]
    assert len(down.sent_wavs) == 1 and len(up.sent_wavs) == 1  # détour unique


def test_pool_toutes_instances_mortes_repli_local(monkeypatch):
    """Pool entier injoignable → chemin de repli local historique."""
    down1 = _PoolClient(InferenceUnavailable("down1"), "http://d1/v1")
    down2 = _PoolClient(InferenceUnavailable("down2"), "http://d2/v1")
    rt = _rt_with_pool(monkeypatch, [down1, down2])

    class _Local:
        def transcribe(self, *a, **k):
            return [{"start": 0.0, "end": 1.0, "text": "local"}]

    rt._local = _Local()
    segs = rt.transcribe(audio_path=None, audio_array=np.zeros(1600, dtype=np.float32), sample_rate=16000)
    assert segs == [{"start": 0.0, "end": 1.0, "text": "local"}]
    assert len(down1.sent_wavs) == 1 and len(down2.sent_wavs) == 1


def test_build_asr_clients_pool_depuis_config():
    """`url` + `extra_urls` → pool ordonné, URL primaire dédupliquée, non-liste ignorée."""
    from transcria.inference.asr_client import build_asr_clients_from_config

    cfg = {"inference": {"stt": {"backends": {"qwen3asr": {
        "url": "http://127.0.0.1:8021/v1",
        "extra_urls": ["http://127.0.0.1:8022/v1", "http://127.0.0.1:8021/v1"],
        "model": "qwen3-asr-1.7b",
    }}}}}
    clients = build_asr_clients_from_config(cfg, "qwen3asr")
    assert [c.base_url for c in clients] == ["http://127.0.0.1:8021/v1", "http://127.0.0.1:8022/v1"]
    assert all(c.model == "qwen3-asr-1.7b" for c in clients)

    cfg["inference"]["stt"]["backends"]["qwen3asr"]["extra_urls"] = "pas-une-liste"
    assert len(build_asr_clients_from_config(cfg, "qwen3asr")) == 1


# ── Mots horodatés (route enrichie d'audio.cpp, backend cohere2) ─────────────


class _DetailsClient(_FakeClient):
    """Client à deux routes : `details_behavior` répond à la route enrichie."""

    def __init__(self, behavior, details_behavior):
        super().__init__(behavior)
        self.details_behavior = details_behavior
        self.routes: list[str] = []

    def transcribe(self, wav_path, *, language="fr", prompt=None, details=False):
        self.routes.append("details" if details else "plain")
        if not details:
            return super().transcribe(wav_path, language=language, prompt=prompt)
        if isinstance(self.details_behavior, Exception):
            raise self.details_behavior
        return self.details_behavior


def _details_payload(words, rate=16000, text="bonjour à tous."):
    return {"text": text, "language": "fr", "words": words, "sample_rate": rate}


def test_cohere2_demande_la_route_enrichie_et_convertit_les_echantillons():
    words = [
        {"word": "bonjour", "start_sample": 800, "end_sample": 8000, "confidence": 0},
        {"word": "à", "start_sample": 8000, "end_sample": 9600, "confidence": 0},
        {"word": "tous.", "start_sample": 9600, "end_sample": 16000, "confidence": 0},
    ]
    client = _DetailsClient({"text": "inutilisé"}, _details_payload(words))
    rt = RemoteTranscriber(_cfg(), backend="cohere2", client=client, word_timestamps=True)

    segs = rt.transcribe(audio_path=None, audio_array=np.zeros(32000, dtype=np.float32), sample_rate=16000)

    assert client.routes == ["details"]
    assert segs[0]["text"] == "bonjour à tous."
    assert (segs[0]["start"], segs[0]["end"]) == (0.0, 2.0)
    assert segs[0]["words"] == [
        {"word": "bonjour", "start": 0.05, "end": 0.5},
        {"word": "à", "start": 0.5, "end": 0.6},
        {"word": "tous.", "start": 0.6, "end": 1.0},
    ]
    # La confiance 0 du serveur n'est jamais une probabilité : sinon tout segment serait suspect.
    assert all("probability" not in w and "confidence" not in w for w in segs[0]["words"])


def test_backend_route_sans_convention_garde_la_route_standard():
    client = _DetailsClient({"text": "bonjour"}, _details_payload([]))
    rt = RemoteTranscriber(_cfg(), backend="cohere", client=client)

    rt.transcribe(audio_path=None, audio_array=np.zeros(16000, dtype=np.float32), sample_rate=16000)

    assert client.routes == ["plain"]


def test_la_fabrique_decide_des_mots_par_convention_ou_par_reglage():
    """cohere2 : NON par défaut (issue #16 — le réalignement mot à mot éparpillait les répliques
    courtes en découpage par tours) ; le réglage explicite tranche ; un backend routé sans
    convention (vLLM) : non."""
    from transcria.stt.served_runtimes import wants_word_timestamps
    from transcria.stt.transcriber_factory import create_transcriber

    def cfg(spec):
        return {"inference": {"mode": "hybrid", "stt": {"backends": {"cohere2": {"url": "http://x/v1", **spec},
                                                                     "cohere": {"url": "http://y/v1"}}}}}

    assert wants_word_timestamps(cfg({}), "cohere2") is False
    assert wants_word_timestamps(cfg({"word_timestamps": True}), "cohere2") is True
    assert wants_word_timestamps(cfg({"word_timestamps": False}), "cohere2") is False
    assert wants_word_timestamps(cfg({}), "cohere") is False
    assert wants_word_timestamps({}, "inconnu") is False
    assert create_transcriber(cfg({}), backend="cohere2")._word_timestamps is False
    assert create_transcriber(cfg({"word_timestamps": True}), backend="cohere2")._word_timestamps is True
    assert create_transcriber(cfg({}), backend="cohere")._word_timestamps is False


@pytest.mark.parametrize("status", [404, 405])
def test_route_enrichie_inconnue_replie_une_fois_sur_la_route_standard(status):
    client = _DetailsClient({"text": "bonjour"}, InferenceRequestError("absent", status=status, code=""))
    rt = RemoteTranscriber(_cfg(), backend="cohere2", client=client, word_timestamps=True)
    audio = np.zeros(16000, dtype=np.float32)

    first = rt.transcribe(audio_path=None, audio_array=audio, sample_rate=16000)
    second = rt.transcribe(audio_path=None, audio_array=audio, sample_rate=16000)

    assert first[0]["text"] == "bonjour" and "words" not in first[0]
    assert second[0]["text"] == "bonjour"
    assert client.routes == ["details", "plain", "plain"]


def test_route_enrichie_refusee_pour_une_autre_raison_reste_une_erreur():
    client = _DetailsClient({"text": "bonjour"}, InferenceRequestError("audio illisible", status=400, code="bad_audio"))
    rt = RemoteTranscriber(_cfg(), backend="cohere2", client=client, word_timestamps=True)

    segs = rt.transcribe(audio_path=None, audio_array=np.zeros(16000, dtype=np.float32), sample_rate=16000)

    assert segs == [{"error": "asr_remote_4xx: bad_audio"}]
    assert client.routes == ["details"]


@pytest.mark.parametrize("payload", [
    {"text": "bonjour"},                                             # serveur sans l'option : pas de mots
    {"text": "bonjour", "words": [], "sample_rate": 16000},
    {"text": "bonjour", "words": "pas une liste", "sample_rate": 16000},
    {"text": "bonjour", "words": [{"word": "bonjour", "start_sample": 0, "end_sample": 100}]},   # sans cadence
    {"text": "bonjour", "words": [{"word": "bonjour", "start_sample": 0, "end_sample": 100}], "sample_rate": 0},
    {"text": "bonjour", "words": [{"word": "bonjour", "start_sample": 0, "end_sample": 100}], "sample_rate": "x"},
])
def test_reponse_enrichie_sans_mots_exploitables_rend_le_texte_seul(payload):
    client = _DetailsClient({"text": "inutilisé"}, payload)
    rt = RemoteTranscriber(_cfg(), backend="cohere2", client=client, word_timestamps=True)

    segs = rt.transcribe(audio_path=None, audio_array=np.zeros(16000, dtype=np.float32), sample_rate=16000)

    assert segs[0]["text"] == "bonjour"
    assert "words" not in segs[0]


def test_mots_malformes_ecartes_un_par_un():
    words = [
        {"word": "bon", "start_sample": 0, "end_sample": 1600},
        {"word": "", "start_sample": 1600, "end_sample": 3200},            # vide
        {"word": "sans_fin", "start_sample": 3200},                        # borne absente
        {"word": "inversé", "start_sample": 6400, "end_sample": 4800},     # fin avant début
        {"word": "négatif", "start_sample": -10, "end_sample": 4800},
        {"word": "texte", "start_sample": "x", "end_sample": 4800},        # type incorrect
        "pas un objet",
        {"word": "  ça  ", "start_sample": 8000, "end_sample": 9600},
    ]
    client = _DetailsClient({"text": "inutilisé"}, _details_payload(words, text="bon ça"))
    rt = RemoteTranscriber(_cfg(), backend="cohere2", client=client, word_timestamps=True)

    segs = rt.transcribe(audio_path=None, audio_array=np.zeros(16000, dtype=np.float32), sample_rate=16000)

    assert segs[0]["words"] == [
        {"word": "bon", "start": 0.0, "end": 0.1},
        {"word": "ça", "start": 0.5, "end": 0.6},
    ]


def test_texte_reduit_par_l_anti_boucle_ne_garde_pas_les_mots():
    looped = " ".join(["merci beaucoup"] * 40)
    words = [{"word": "merci", "start_sample": i * 1600, "end_sample": (i + 1) * 1600} for i in range(80)]
    client = _DetailsClient({"text": "inutilisé"}, _details_payload(words, text=looped))
    rt = RemoteTranscriber(_cfg(), backend="cohere2", client=client, word_timestamps=True)

    segs = rt.transcribe(audio_path=None, audio_array=np.zeros(16000, dtype=np.float32), sample_rate=16000)

    assert segs[0].get("hallucination_loops")
    assert "words" not in segs[0]


def test_ponctuation_isolee_a_la_francaise_rattachee_au_mot_precedent():
    """« matin ? » : le « ? » est dans le texte, pas dans les mots (mesuré sur le serveur réel).
    Reconstruit depuis les mots, le segment doit le garder."""
    words = [
        {"word": "Fait", "start_sample": 0, "end_sample": 1600},
        {"word": "chaud", "start_sample": 1600, "end_sample": 3200},
        {"word": "Non,", "start_sample": 4800, "end_sample": 6400},
        {"word": "merci", "start_sample": 6400, "end_sample": 8000},
    ]
    client = _DetailsClient({"text": "x"}, _details_payload(words, text="Fait chaud ? Non, merci ! »"))
    rt = RemoteTranscriber(_cfg(), backend="cohere2", client=client, word_timestamps=True)

    segs = rt.transcribe(audio_path=None, audio_array=np.zeros(16000, dtype=np.float32), sample_rate=16000)

    assert [w["word"] for w in segs[0]["words"]] == ["Fait", "chaud ?", "Non,", "merci ! »"]
    assert " ".join(w["word"] for w in segs[0]["words"]) == segs[0]["text"]


@pytest.mark.parametrize("text", [
    "Fait très chaud ?",      # un mot du texte absent des mots
    "? Fait chaud",           # ponctuation avant tout mot
    "Fait",                   # texte plus court que les mots
    "",
])
def test_mots_qui_ne_retracent_pas_le_texte_laisses_tels_quels(text):
    words = [
        {"word": "Fait", "start_sample": 0, "end_sample": 1600},
        {"word": "chaud", "start_sample": 1600, "end_sample": 3200},
    ]
    assert RemoteTranscriber._attach_isolated_punctuation(
        [{"word": w["word"], "start": 0.0, "end": 0.1} for w in words], text,
    ) == [{"word": "Fait", "start": 0.0, "end": 0.1}, {"word": "chaud", "start": 0.0, "end": 0.1}]
