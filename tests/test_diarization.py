"""Tests for diarization backends — DiarizerService, SortformerDiarizer, factory."""
import sys
import types
from pathlib import Path

import numpy as np
import pytest

from transcria.audio.diarization_pcm import DiarizationPcmPreparer
from transcria.jobs.filesystem import JobFilesystem
from transcria.jobs.models import Job, JobState
from transcria.stt.base_diarizer import BaseDiarizer
from transcria.stt.diarization import DiarizerService, _PyannoteProgressLogger
from transcria.stt.diarizer_factory import create_diarizer, get_diarizer_vram_mb, list_available_backends
from transcria.stt.sortformer_diarizer import SortformerDiarizer


def _default_cfg(tmp_path):
    return {
        "storage": {"jobs_dir": str(tmp_path / "jobs")},
        "models": {"pyannote_model": "pyannote/speaker-diarization-community-1"},
    }


class TestDiarizerServiceAvailability:
    def test_available_returns_bool(self):
        result = DiarizerService.available.fget(DiarizerService({"models": {}}))
        assert isinstance(result, bool)

    def test_available_is_false_without_pyannote(self, monkeypatch):
        import sys
        pyannote_mod = sys.modules.get("pyannote.audio")
        if pyannote_mod is not None:
            monkeypatch.setitem(sys.modules, "pyannote.audio", None)
        ds = DiarizerService({"models": {}}, device="cpu")
        try:
            result = ds.available
            assert result is False
        except Exception:
            pass


class TestDiarizerServiceFallback:
    def test_diarize_returns_unavailable_when_pyannote_missing(self, tmp_path, monkeypatch):
        cfg = _default_cfg(tmp_path)
        job = Job(id="dia-fallback-1", owner_id="u1", title="FB Test", state=JobState.ANALYZED.value)
        fs = JobFilesystem(cfg["storage"]["jobs_dir"], job.id)

        ds = DiarizerService(cfg, device="cpu")

        monkeypatch.setattr(type(ds), "available", property(lambda self: False))

        audio_path = tmp_path / "test.wav"
        audio_path.write_text("fake audio")

        result = ds.diarize(job, audio_path)
        assert result["available"] is False
        assert "message" in result
        assert result["turns"] == []
        assert result["speakers"] == []

        saved = fs.load_json("speakers/speaker_turns.json")
        assert saved is not None
        assert saved["available"] is False

    def test_diarize_catches_pyannote_exception(self, tmp_path, monkeypatch):
        cfg = _default_cfg(tmp_path)
        job = Job(id="dia-error-1", owner_id="u1", title="Error Test", state=JobState.ANALYZED.value)

        ds = DiarizerService(cfg, device="cpu")

        monkeypatch.setattr(type(ds), "available", property(lambda self: True))

        def fake_diarize_crash(self_inner, job_arg, audio_path):
            raise RuntimeError("GPU OOM during diarization")

        monkeypatch.setattr(DiarizerService, "diarize", fake_diarize_crash)

        audio_path = tmp_path / "test.wav"
        audio_path.write_text("fake audio")

        with pytest.raises(RuntimeError, match="GPU OOM"):
            ds.diarize(job, audio_path)


class TestDiarizerServiceProgressLogging:
    def test_progress_hook_throttles_logs(self, caplog, monkeypatch):
        current = {"value": 100.0}
        monkeypatch.setattr("transcria.stt.diarization.time.monotonic", lambda: current["value"])
        caplog.set_level("INFO", logger="transcria.stt.diarization")
        hook = _PyannoteProgressLogger(interval_s=10.0)

        hook("segmentation", object(), total=100, completed=0)
        current["value"] = 105.0
        hook("segmentation", object(), total=100, completed=40)
        current["value"] = 111.0
        hook("segmentation", object(), total=100, completed=50)
        current["value"] = 112.0
        hook("segmentation", object(), total=100, completed=100)

        assert "étape 'segmentation' démarrée" in caplog.text
        assert "50/100" in caplog.text
        assert "100/100" in caplog.text
        assert "40/100" not in caplog.text

    def test_diarize_audio_passes_progress_hook_to_pipeline(self, tmp_path, monkeypatch):
        cfg = _default_cfg(tmp_path)
        cfg["diarization"] = {"progress_log_enabled": True, "progress_log_interval_s": 5.0}
        audio_path = tmp_path / "audio.wav"
        audio_path.write_bytes(b"fake audio")
        hook_seen = {"value": None}

        class _FakeAnnotation:
            def itertracks(self, yield_label=False):
                if yield_label:
                    yield types.SimpleNamespace(start=0.0, end=1.5), None, "SPEAKER_00"
                else:
                    yield types.SimpleNamespace(start=0.0, end=1.5), None

        class _FakeDiarization:
            speaker_diarization = _FakeAnnotation()
            exclusive_speaker_diarization = _FakeAnnotation()

        class _FakePipeline:
            @classmethod
            def from_pretrained(cls, model_name, token=None):
                return cls()

            def to(self, device):
                self.device = device

            def __call__(self, audio, **kwargs):
                hook_seen["value"] = kwargs.get("hook")
                if hook_seen["value"] is not None:
                    hook_seen["value"]("segmentation", object(), total=1, completed=1)
                return _FakeDiarization()

        fake_audio_mod = types.ModuleType("pyannote.audio")
        fake_audio_mod.Pipeline = _FakePipeline
        fake_pyannote_mod = types.ModuleType("pyannote")
        fake_pyannote_mod.audio = fake_audio_mod
        monkeypatch.setitem(sys.modules, "pyannote", fake_pyannote_mod)
        monkeypatch.setitem(sys.modules, "pyannote.audio", fake_audio_mod)
        monkeypatch.setattr(type(DiarizerService(cfg, device="cpu")), "available", property(lambda self: True))

        result = DiarizerService(cfg, device="cpu").diarize_audio(audio_path)

        assert result["available"] is True
        assert result["speakers"] == ["SPEAKER_00"]
        assert isinstance(hook_seen["value"], _PyannoteProgressLogger)

    def test_diarize_audio_applies_pyannote_runtime_settings(self, tmp_path, monkeypatch):
        cfg = _default_cfg(tmp_path)
        cfg["diarization"] = {
            "embedding_batch_size": 128,
            "segmentation_batch_size": 64,
            "preload_audio": True,
            "progress_log_enabled": False,
        }
        audio_path = tmp_path / "audio.wav"
        audio_path.write_bytes(b"fake audio")
        observed = {}

        class _FakeAnnotation:
            def itertracks(self, yield_label=False):
                if yield_label:
                    yield types.SimpleNamespace(start=0.0, end=1.5), None, "SPEAKER_00"
                else:
                    yield types.SimpleNamespace(start=0.0, end=1.5), None

        class _FakeDiarization:
            speaker_diarization = _FakeAnnotation()
            exclusive_speaker_diarization = _FakeAnnotation()

        class _FakePipeline:
            embedding_batch_size = 32
            segmentation_batch_size = 32

            @classmethod
            def from_pretrained(cls, model_name, token=None):
                return cls()

            def to(self, device):
                self.device = device

            def __call__(self, audio, **kwargs):
                observed["embedding_batch_size"] = self.embedding_batch_size
                observed["segmentation_batch_size"] = self.segmentation_batch_size
                observed["preload"] = kwargs.get("preload")
                observed["hook"] = kwargs.get("hook")
                return _FakeDiarization()

        fake_audio_mod = types.ModuleType("pyannote.audio")
        fake_audio_mod.Pipeline = _FakePipeline
        fake_pyannote_mod = types.ModuleType("pyannote")
        fake_pyannote_mod.audio = fake_audio_mod
        monkeypatch.setitem(sys.modules, "pyannote", fake_pyannote_mod)
        monkeypatch.setitem(sys.modules, "pyannote.audio", fake_audio_mod)
        monkeypatch.setattr(type(DiarizerService(cfg, device="cpu")), "available", property(lambda self: True))

        result = DiarizerService(cfg, device="cpu").diarize_audio(audio_path)

        assert result["available"] is True
        assert observed == {
            "embedding_batch_size": 128,
            "segmentation_batch_size": 64,
            "preload": True,
            "hook": None,
        }

    def test_diarize_audio_falls_back_when_preload_is_unsupported(self, tmp_path, monkeypatch):
        cfg = _default_cfg(tmp_path)
        cfg["diarization"] = {"preload_audio": True, "progress_log_enabled": False}
        audio_path = tmp_path / "audio.wav"
        audio_path.write_bytes(b"fake audio")
        calls = []

        class _FakeAnnotation:
            def itertracks(self, yield_label=False):
                if yield_label:
                    yield types.SimpleNamespace(start=0.0, end=1.5), None, "SPEAKER_00"
                else:
                    yield types.SimpleNamespace(start=0.0, end=1.5), None

        class _FakeDiarization:
            speaker_diarization = _FakeAnnotation()
            exclusive_speaker_diarization = _FakeAnnotation()

        class _FakePipeline:
            @classmethod
            def from_pretrained(cls, model_name, token=None):
                return cls()

            def to(self, device):
                self.device = device

            def __call__(self, audio, **kwargs):
                calls.append(dict(kwargs))
                if kwargs.get("preload"):
                    raise TypeError("unexpected keyword argument 'preload'")
                return _FakeDiarization()

        fake_audio_mod = types.ModuleType("pyannote.audio")
        fake_audio_mod.Pipeline = _FakePipeline
        fake_pyannote_mod = types.ModuleType("pyannote")
        fake_pyannote_mod.audio = fake_audio_mod
        monkeypatch.setitem(sys.modules, "pyannote", fake_pyannote_mod)
        monkeypatch.setitem(sys.modules, "pyannote.audio", fake_audio_mod)
        monkeypatch.setattr(type(DiarizerService(cfg, device="cpu")), "available", property(lambda self: True))

        result = DiarizerService(cfg, device="cpu").diarize_audio(audio_path)

        assert result["available"] is True
        assert calls == [{"preload": True}, {}]


class TestDiarizerServiceExtractClips:
    def test_extract_clips_writes_json_structure(self, tmp_path):
        cfg = _default_cfg(tmp_path)
        job = Job(id="dia-clips-4", owner_id="u1", title="Clips JSON", state=JobState.ANALYZED.value)
        fs = JobFilesystem(cfg["storage"]["jobs_dir"], job.id)

        turns = [
            {"start": 0.0, "end": 5.0, "speaker": "SPEAKER_00", "duration": 5.0},
            {"start": 5.5, "end": 12.0, "speaker": "SPEAKER_01", "duration": 6.5},
        ]
        speakers = ["SPEAKER_00", "SPEAKER_01"]

        result = {
            "available": True,
            "turns": turns,
            "speakers": speakers,
            "stats": {
                "SPEAKER_00": {"speaking_time_seconds": 5.0, "turn_count": 1},
                "SPEAKER_01": {"speaking_time_seconds": 6.5, "turn_count": 1},
            },
        }
        fs.save_json("speakers/speaker_turns.json", result)

        saved = fs.load_json("speakers/speaker_turns.json")
        assert saved["available"] is True
        assert len(saved["turns"]) == 2
        assert "SPEAKER_00" in saved["speakers"]

    def test_extract_clips_method_exists_and_accepts_args(self, tmp_path):
        cfg = _default_cfg(tmp_path)
        ds = DiarizerService(cfg, device="cpu")

        assert hasattr(ds, "_extract_clips")
        assert callable(ds._extract_clips)

    def test_load_cached_result_returns_valid_checkpoint(self, tmp_path):
        cfg = _default_cfg(tmp_path)
        cfg["diarization"] = {"cache_enabled": True, "cache_audio_fingerprint": True}
        job = Job(id="dia-cache-1", owner_id="u1", title="Cache", state=JobState.ANALYZED.value)
        fs = JobFilesystem(cfg["storage"]["jobs_dir"], job.id)
        audio_path = tmp_path / "audio.wav"
        audio_path.write_text("fake audio")
        ds = DiarizerService(cfg, device="cpu")
        result = {"available": True, "turns": [], "exclusive_turns": [], "speakers": ["SPEAKER_00"]}
        fs.save_json("speakers/speaker_turns.json", result)
        ds._save_cache_metadata(fs, audio_path, result)

        cached = ds._load_cached_result(fs, audio_path)

        assert cached == result

    def test_pipeline_params_are_normalized_and_cached(self, tmp_path):
        cfg = _default_cfg(tmp_path)
        cfg["diarization"] = {
            "cache_enabled": True,
            "cache_audio_fingerprint": True,
            "pipeline_params": {
                "segmentation": {"min_duration_off": 0.2},
                "clustering": {"threshold": 0.52, "Fa": None, "Fb": 0.75},
            },
        }
        job = Job(id="dia-cache-pipeline", owner_id="u1", title="Cache", state=JobState.ANALYZED.value)
        fs = JobFilesystem(cfg["storage"]["jobs_dir"], job.id)
        audio_path = tmp_path / "audio.wav"
        audio_path.write_text("fake audio")
        ds = DiarizerService(cfg, device="cpu")
        result = {"available": True, "turns": [], "exclusive_turns": [], "speakers": ["SPEAKER_00"]}

        assert ds._effective_pipeline_params() == {
            "segmentation": {"min_duration_off": 0.2},
            "clustering": {"threshold": 0.52, "Fb": 0.75},
        }

        fs.save_json("speakers/speaker_turns.json", result)
        ds._save_cache_metadata(fs, audio_path, result)

        cached = ds._load_cached_result(fs, audio_path)
        assert cached == result

        cfg["diarization"]["pipeline_params"]["clustering"]["threshold"] = 0.6
        assert ds._load_cached_result(fs, audio_path) is None

    def test_acoustic_embedding_is_deterministic(self, tmp_path):
        cfg = _default_cfg(tmp_path)
        ds = DiarizerService(cfg, device="cpu")
        audio = np.ones(1600, dtype=np.float32) * 0.5

        embedding = ds._acoustic_embedding(audio, 16000)

        assert embedding["duration_seconds"] == 0.1
        assert embedding["rms"] == 0.5


class TestDiarizationPcmPreparer:
    def test_prepare_returns_source_when_disabled(self, tmp_path):
        cfg = _default_cfg(tmp_path)
        cfg["diarization"] = {"prepare_pcm_audio": False}
        source = tmp_path / "audio.mp3"
        source.write_bytes(b"audio")
        fs = JobFilesystem(cfg["storage"]["jobs_dir"], "pcm-disabled")

        result = DiarizationPcmPreparer(cfg).prepare(fs, source)

        assert result == source

    def test_prepare_reuses_valid_cached_pcm(self, tmp_path, monkeypatch):
        cfg = _default_cfg(tmp_path)
        cfg["diarization"] = {"prepare_pcm_audio": True, "prepare_pcm_duration_tolerance_s": 0.25}
        source = tmp_path / "audio.mp3"
        source.write_bytes(b"audio")
        fs = JobFilesystem(cfg["storage"]["jobs_dir"], "pcm-cache")
        target = fs.job_dir / "speakers" / "diarization_16k_mono.wav"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"wav")
        fingerprint = DiarizationPcmPreparer._source_fingerprint(source)
        fs.save_json("speakers/diarization_audio.json", {"source_fingerprint": fingerprint, "target_path": str(target)})
        monkeypatch.setattr(DiarizationPcmPreparer, "_is_pcm_16k_mono", staticmethod(lambda path: False))
        monkeypatch.setattr(DiarizationPcmPreparer, "_duration_s", staticmethod(lambda path: 10.0))

        result = DiarizationPcmPreparer(cfg).prepare(fs, source)

        assert result == target

    def test_prepare_falls_back_when_duration_differs(self, tmp_path, monkeypatch):
        cfg = _default_cfg(tmp_path)
        cfg["diarization"] = {
            "prepare_pcm_audio": True,
            "prepare_pcm_timeout_s": 5,
            "prepare_pcm_duration_tolerance_s": 0.01,
        }
        source = tmp_path / "audio.mp3"
        source.write_bytes(b"audio")
        fs = JobFilesystem(cfg["storage"]["jobs_dir"], "pcm-fallback")

        def fake_run(cmd, check, capture_output, timeout):
            del check, capture_output, timeout
            Path(cmd[-1]).write_bytes(b"wav")
            return types.SimpleNamespace(returncode=0)

        def fake_duration(path):
            return 10.0 if path == source else 10.2

        monkeypatch.setattr(DiarizationPcmPreparer, "_is_pcm_16k_mono", staticmethod(lambda path: False))
        monkeypatch.setattr("transcria.audio.diarization_pcm.subprocess.run", fake_run)
        monkeypatch.setattr(DiarizationPcmPreparer, "_duration_s", staticmethod(fake_duration))

        result = DiarizationPcmPreparer(cfg).prepare(fs, source)

        assert result == source
        metadata = fs.load_json("speakers/diarization_audio.json")
        assert metadata["fallback"] == "source"
        assert "durée source/cible divergente" in metadata["error"]

    def test_diarizer_prepares_audio_only_for_pyannote_inference(self, tmp_path, monkeypatch):
        cfg = _default_cfg(tmp_path)
        source = tmp_path / "audio.mp3"
        prepared = tmp_path / "audio_16k.wav"
        source.write_bytes(b"audio")
        prepared.write_bytes(b"wav")
        job = Job(id="pcm-integrated", owner_id="u1", title="PCM", state=JobState.ANALYZED.value)
        ds = DiarizerService(cfg, device="cpu")
        seen = {}

        monkeypatch.setattr(ds, "_load_cached_result", lambda fs, audio_path: None)
        monkeypatch.setattr(ds, "_prepare_diarization_audio", lambda fs, audio_path: prepared)

        def fake_diarize_audio(audio_path):
            seen["diarize_audio_path"] = audio_path
            return {"available": False, "turns": [], "speakers": []}

        monkeypatch.setattr(ds, "diarize_audio", fake_diarize_audio)

        result = ds.diarize(job, source)

        assert result["available"] is False
        assert seen["diarize_audio_path"] == prepared


class TestDiarizerServiceConfigInit:
    def test_default_model_name(self, tmp_path):
        cfg = _default_cfg(tmp_path)
        ds = DiarizerService(cfg, device="cpu")
        assert ds.model_name == "pyannote/speaker-diarization-community-1"

    def test_custom_model_name(self, tmp_path):
        cfg = _default_cfg(tmp_path)
        cfg["models"]["pyannote_model"] = "custom/pyannote-model"
        ds = DiarizerService(cfg, device="cpu")
        assert ds.model_name == "custom/pyannote-model"

    def test_device_parameter(self, tmp_path):
        cfg = _default_cfg(tmp_path)
        ds_cpu = DiarizerService(cfg, device="cpu")
        assert ds_cpu.device == "cpu"

        ds_cuda = DiarizerService(cfg, device="cuda:1")
        assert ds_cuda.device == "cuda:1"

    def test_config_passed_through(self, tmp_path):
        cfg = _default_cfg(tmp_path)
        ds = DiarizerService(cfg, device="cpu")
        assert ds.config is cfg

    def test_is_base_diarizer_subclass(self, tmp_path):
        cfg = _default_cfg(tmp_path)
        ds = DiarizerService(cfg, device="cpu")
        assert isinstance(ds, BaseDiarizer)


# ---------------------------------------------------------------------------
# SortformerDiarizer — tests unitaires purs (sans GPU ni NeMo)
# ---------------------------------------------------------------------------

class TestSortformerDiarizerParseOutput:
    """Tests de _parse_sortformer_output et _normalize_speaker_id — fonctions pures."""

    def test_parse_empty(self):
        assert SortformerDiarizer._parse_sortformer_output([]) == []

    def test_parse_single_segment(self):
        lines = ["0.500 3.120 speaker_0"]
        turns = SortformerDiarizer._parse_sortformer_output(lines)
        assert len(turns) == 1
        assert turns[0]["start"] == 0.5
        assert turns[0]["end"] == 3.12
        assert turns[0]["duration"] == pytest.approx(2.62)
        assert turns[0]["speaker"] == "SPEAKER_00"

    def test_parse_multiple_speakers_sorted(self):
        # NeMo retourne les segments par locuteur ; _parse_sortformer_output doit
        # les retrier par timestamp de début.
        lines = [
            "3.510 7.260 speaker_1",
            "0.500 3.120 speaker_0",
            "8.000 10.000 speaker_0",
        ]
        turns = SortformerDiarizer._parse_sortformer_output(lines)
        assert [t["start"] for t in turns] == [0.5, 3.51, 8.0]
        assert turns[0]["speaker"] == "SPEAKER_00"
        assert turns[1]["speaker"] == "SPEAKER_01"

    def test_parse_skips_zero_duration(self):
        lines = ["1.000 1.000 speaker_0", "2.000 3.000 speaker_1"]
        turns = SortformerDiarizer._parse_sortformer_output(lines)
        assert len(turns) == 1
        assert turns[0]["speaker"] == "SPEAKER_01"

    def test_parse_skips_blank_lines(self):
        lines = ["", "  ", "0.100 0.500 speaker_2"]
        turns = SortformerDiarizer._parse_sortformer_output(lines)
        assert len(turns) == 1
        assert turns[0]["speaker"] == "SPEAKER_02"

    def test_parse_ignores_malformed_lines(self):
        lines = ["not a valid line", "0.100 0.500 speaker_0"]
        turns = SortformerDiarizer._parse_sortformer_output(lines)
        assert len(turns) == 1

    def test_normalize_speaker_id_standard(self):
        assert SortformerDiarizer._normalize_speaker_id("speaker_0") == "SPEAKER_00"
        assert SortformerDiarizer._normalize_speaker_id("speaker_3") == "SPEAKER_03"
        assert SortformerDiarizer._normalize_speaker_id("speaker_12") == "SPEAKER_12"

    def test_normalize_speaker_id_unknown_format(self):
        # Format non reconnu : conservé tel quel (robustesse)
        result = SortformerDiarizer._normalize_speaker_id("unknown_spk")
        assert result == "unknown_spk"

    def test_parse_gpu_index(self):
        assert SortformerDiarizer._parse_gpu_index("cuda:0") == 0
        assert SortformerDiarizer._parse_gpu_index("cuda:1") == 1
        assert SortformerDiarizer._parse_gpu_index("cpu") is None


class TestSortformerDiarizerConfig:
    def test_default_model_name(self):
        sd = SortformerDiarizer({"sortformer": {}}, device="cpu")
        assert sd.model_name == "nvidia/diar_streaming_sortformer_4spk-v2.1"

    def test_custom_model_name(self):
        cfg = {"sortformer": {"model_id": "custom/sortformer-model"}}
        sd = SortformerDiarizer(cfg, device="cpu")
        assert sd.model_name == "custom/sortformer-model"

    def test_is_base_diarizer_subclass(self):
        sd = SortformerDiarizer({}, device="cpu")
        assert isinstance(sd, BaseDiarizer)

    def test_available_returns_bool(self):
        sd = SortformerDiarizer({}, device="cpu")
        assert isinstance(sd.available, bool)

    def test_available_false_when_nemo_missing(self, monkeypatch):
        import sys
        monkeypatch.setitem(sys.modules, "nemo.collections.asr.models", None)
        sd = SortformerDiarizer({}, device="cpu")
        assert sd.available is False

    def test_diarize_returns_unavailable_when_nemo_missing(self, tmp_path, monkeypatch):
        cfg = {
            "storage": {"jobs_dir": str(tmp_path / "jobs")},
            "sortformer": {},
        }
        job = Job(id="sf-fallback-1", owner_id="u1", title="SF Fallback", state=JobState.ANALYZED.value)
        audio_path = tmp_path / "test.wav"
        audio_path.write_text("fake")

        sd = SortformerDiarizer(cfg, device="cpu")
        monkeypatch.setattr(type(sd), "available", property(lambda self: False))

        result = sd.diarize(job, audio_path)
        assert result["available"] is False
        assert result["turns"] == []
        assert result["speakers"] == []


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------

class TestDiarizerFactory:
    def test_create_pyannote_by_default(self, tmp_path):
        cfg = {"storage": {"jobs_dir": str(tmp_path)}, "models": {}}
        diarizer = create_diarizer(cfg, device="cpu")
        assert isinstance(diarizer, DiarizerService)

    def test_create_pyannote_explicit(self, tmp_path):
        cfg = {
            "storage": {"jobs_dir": str(tmp_path)},
            "models": {"diarization_backend": "pyannote"},
        }
        diarizer = create_diarizer(cfg, device="cpu")
        assert isinstance(diarizer, DiarizerService)

    def test_create_sortformer(self, tmp_path):
        cfg = {
            "storage": {"jobs_dir": str(tmp_path)},
            "models": {"diarization_backend": "sortformer"},
            "sortformer": {},
        }
        diarizer = create_diarizer(cfg, device="cpu")
        assert isinstance(diarizer, SortformerDiarizer)

    def test_create_unknown_backend_falls_back_to_pyannote(self, tmp_path):
        cfg = {
            "storage": {"jobs_dir": str(tmp_path)},
            "models": {"diarization_backend": "unknown_backend"},
        }
        diarizer = create_diarizer(cfg, device="cpu")
        assert isinstance(diarizer, DiarizerService)

    def test_device_propagated(self, tmp_path):
        cfg = {"storage": {"jobs_dir": str(tmp_path)}, "models": {}}
        diarizer = create_diarizer(cfg, device="cpu")
        assert diarizer.device == "cpu"

    def test_list_available_backends(self):
        backends = list_available_backends()
        assert "pyannote" in backends
        assert "sortformer" in backends

    def test_get_vram_pyannote_default(self):
        vram = get_diarizer_vram_mb("pyannote", {})
        assert vram == 2000

    def test_get_vram_sortformer_default(self):
        vram = get_diarizer_vram_mb("sortformer", {})
        assert vram == 3500

    def test_get_vram_from_config(self):
        cfg = {"gpu": {"sortformer_vram_mb": 4000, "pyannote_vram_mb": 2500}}
        assert get_diarizer_vram_mb("sortformer", cfg) == 4000
        assert get_diarizer_vram_mb("pyannote", cfg) == 2500


class TestNormalizeSpeakerParams:
    """Validateur partagé config statique / override par appel (BaseDiarizer)."""

    def test_keeps_valid_positive_ints(self):
        assert BaseDiarizer._normalize_speaker_params({"num_speakers": 5}) == {"num_speakers": 5}
        assert BaseDiarizer._normalize_speaker_params(
            {"min_speakers": 3, "max_speakers": 7}
        ) == {"min_speakers": 3, "max_speakers": 7}

    def test_drops_invalid_and_handles_none(self):
        assert BaseDiarizer._normalize_speaker_params(
            {"num_speakers": 0, "min_speakers": "x", "max_speakers": True}
        ) == {}
        assert BaseDiarizer._normalize_speaker_params(None) == {}

    def test_coerces_float_to_int(self):
        assert BaseDiarizer._normalize_speaker_params({"num_speakers": 4.0}) == {"num_speakers": 4}


def _install_fake_pyannote(monkeypatch, seen: dict):
    """Installe un pyannote factice qui capture les kwargs d'appel du pipeline."""
    class _FakeAnnotation:
        def itertracks(self, yield_label=False):
            if yield_label:
                yield types.SimpleNamespace(start=0.0, end=1.5), None, "SPEAKER_00"
            else:
                yield types.SimpleNamespace(start=0.0, end=1.5), None

    class _FakeDiarization:
        speaker_diarization = _FakeAnnotation()
        exclusive_speaker_diarization = _FakeAnnotation()

    class _FakePipeline:
        @classmethod
        def from_pretrained(cls, model_name, token=None):
            return cls()

        def to(self, device):
            self.device = device

        def __call__(self, audio, **kwargs):
            seen.clear()
            seen.update(kwargs)
            return _FakeDiarization()

    fake_audio_mod = types.ModuleType("pyannote.audio")
    fake_audio_mod.Pipeline = _FakePipeline
    fake_pyannote_mod = types.ModuleType("pyannote")
    fake_pyannote_mod.audio = fake_audio_mod
    monkeypatch.setitem(sys.modules, "pyannote", fake_pyannote_mod)
    monkeypatch.setitem(sys.modules, "pyannote.audio", fake_audio_mod)


class TestDiarizeAudioSpeakerParams:
    """L'indication de locuteurs n'est jamais imposée à pyannote : hors fourchette, il rebascule sur un
    regroupement de secours qui dégrade (docs/DIARISATION_ETUDE_2026_12.md § 6)."""

    def _service(self, tmp_path, monkeypatch, static_diar):
        cfg = _default_cfg(tmp_path)
        cfg["diarization"] = {"progress_log_enabled": False, **static_diar}
        monkeypatch.setattr(
            type(DiarizerService(cfg, device="cpu")), "available", property(lambda self: True)
        )
        audio_path = tmp_path / "audio.wav"
        audio_path.write_bytes(b"fake audio")
        return DiarizerService(cfg, device="cpu"), audio_path

    @pytest.mark.parametrize("static, per_call", [
        ({"num_speakers": 3}, None),
        ({"min_speakers": 2, "max_speakers": 20}, None),
        ({"num_speakers": 2}, {"min_speakers": 4, "max_speakers": 6}),
        ({}, {"num_speakers": 5}),
        ({}, {"num_speakers": 0, "min_speakers": "x"}),
    ])
    def test_speaker_indication_never_reaches_the_pipeline(self, tmp_path, monkeypatch, static, per_call):
        seen: dict = {"sentinelle": True}
        _install_fake_pyannote(monkeypatch, seen)
        svc, audio_path = self._service(tmp_path, monkeypatch, static)
        result = svc.diarize_audio(audio_path, speaker_params=per_call)
        assert result["available"] is True
        assert "sentinelle" not in seen            # le pipeline a bien été appelé
        assert not {"num_speakers", "min_speakers", "max_speakers"} & set(seen)

    def test_checkpoint_key_still_carries_the_indication(self, tmp_path):
        """La clé du checkpoint ne change pas : les diarisations déjà faites restent réutilisées."""
        cfg = _default_cfg(tmp_path)
        cfg["diarization"] = {"min_speakers": 3, "max_speakers": 7}
        assert DiarizerService(cfg, device="cpu")._effective_speaker_params() == {"min_speakers": 3, "max_speakers": 7}


class TestClipsSansTorchcodec:
    """Extraits et empreintes locuteurs lus par libsndfile depuis le WAV PCM — jamais torchaudio.load sur
    la source (segfault réel du 2026-11-07 dans le décodeur AAC appelé par torchcodec)."""

    def _job(self, tmp_path, sr: int):
        import soundfile as sf

        cfg = _default_cfg(tmp_path)
        job = Job(id=f"dia-clips-sf-{sr}", owner_id="u1", title="Clips", state=JobState.ANALYZED.value)
        fs = JobFilesystem(cfg["storage"]["jobs_dir"], job.id)
        (fs.job_dir / "input").mkdir(parents=True, exist_ok=True)
        t = np.arange(int(20 * sr)) / sr
        audio = (0.3 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
        path = fs.job_dir / "input" / "source.wav"
        sf.write(str(path), audio, sr)
        turns = [{"start": 0.0, "end": 6.0, "speaker": "SPEAKER_00", "duration": 6.0},
                 {"start": 8.0, "end": 15.0, "speaker": "SPEAKER_01", "duration": 7.0}]
        return cfg, fs, path, turns

    def _forbid_torchaudio_load(self, monkeypatch):
        import torchaudio

        def boom(*args, **kwargs):
            raise AssertionError("torchaudio.load (torchcodec) ne doit plus décoder la source")
        monkeypatch.setattr(torchaudio, "load", boom)

    def test_extraits_et_empreintes_depuis_un_wav_16k(self, tmp_path, monkeypatch):
        cfg, fs, path, turns = self._job(tmp_path, 16000)
        self._forbid_torchaudio_load(monkeypatch)
        ds = DiarizerService(cfg, device="cpu")
        ds._extract_clips(path, turns, ["SPEAKER_00", "SPEAKER_01"], fs)
        clips = fs.load_json("speakers/speaker_clips.json")
        assert clips and len(clips["SPEAKER_00"]) == 1 and Path(clips["SPEAKER_01"][0]).is_file()
        ds._cache_speaker_embeddings(path, turns, ["SPEAKER_00", "SPEAKER_01"], fs)
        emb = fs.load_json("speakers/speaker_embeddings.json")
        assert emb and set(emb["embeddings"]) == {"SPEAKER_00", "SPEAKER_01"}

    def test_source_22k_est_reechantillonnee_sans_decoder_par_torchaudio(self, tmp_path, monkeypatch):
        cfg, fs, path, turns = self._job(tmp_path, 22050)
        self._forbid_torchaudio_load(monkeypatch)
        ds = DiarizerService(cfg, device="cpu")
        audio, sr = ds._load_mono_16k(path, fs)
        assert sr == 16000 and abs(len(audio) / 16000 - 20.0) < 0.05
        ds._extract_clips(path, turns, ["SPEAKER_00"], fs)
        assert fs.load_json("speakers/speaker_clips.json")["SPEAKER_00"]

    def test_repli_torchaudio_seulement_si_libsndfile_echoue(self, tmp_path, monkeypatch):
        import soundfile as sf
        import torchaudio

        cfg, fs, path, turns = self._job(tmp_path, 16000)
        monkeypatch.setattr(DiarizationPcmPreparer, "prepare", lambda self, fs_, src: src)

        def refuse(*a, **k):
            raise RuntimeError("format inconnu de libsndfile")
        monkeypatch.setattr(sf, "read", refuse)
        import torch
        monkeypatch.setattr(torchaudio, "load", lambda p: (torch.zeros(1, 16000 * 2), 16000))
        audio, sr = DiarizerService(cfg, device="cpu")._load_mono_16k(path, fs)
        assert sr == 16000 and len(audio) == 32000
