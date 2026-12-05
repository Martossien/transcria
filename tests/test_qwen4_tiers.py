"""Paliers Qwen4 (48/64 Go) : GGUF découpé (poids + table n-gram), RAM, version llama.cpp."""
from __future__ import annotations

from pathlib import Path

from transcria.gpu.llm_placement import TIERS_BY_GB, plan_for_tier, recommend
from transcria.installer.arbitrage import render_tier_metadata_shell
from transcria.installer.tiers import LLM_TIERS, find_tier_profile, gguf_split_parts
from transcria.llm_tools.llama_runtime import evaluate_runtime
from transcria.models_catalog import ModelSpec, model_status

_REPO = Path(__file__).resolve().parents[1]
_3090 = [24576, 24576, 24576]


class TestGgufSplitParts:
    def test_fichier_unique_inchange(self):
        assert gguf_split_parts("Modele-A-Q5_K_M.gguf") == ["Modele-A-Q5_K_M.gguf"]

    def test_toutes_les_parties_dans_l_ordre_avec_dossier(self):
        assert gguf_split_parts("Q8/Modele-A-Q8-00001-of-00003.gguf") == [
            "Q8/Modele-A-Q8-00001-of-00003.gguf",
            "Q8/Modele-A-Q8-00002-of-00003.gguf",
            "Q8/Modele-A-Q8-00003-of-00003.gguf",
        ]

    def test_nom_qui_ressemble_sans_l_etre(self):
        assert gguf_split_parts("Modele-00001-of-2.gguf") == ["Modele-00001-of-2.gguf"]


class TestCatalogueQwen4:
    def test_paliers_48_64_declares_ram_et_version(self):
        for tid in ("48", "64"):
            meta = LLM_TIERS[tid]
            assert meta.repo == "unsloth/Qwen4-35B-A3B-GGUF"
            parts = gguf_split_parts(meta.file)
            assert len(parts) == 2 and parts[0] == meta.file
            assert meta.ram_gb > 20
            assert meta.min_llama_build == 12969 and meta.min_llama_semver == "1.1.1"
            assert "-00001-of-" not in meta.label

    def test_petits_paliers_sans_ram_ni_version_propre(self):
        meta = LLM_TIERS["32"]
        assert gguf_split_parts(meta.file) == [meta.file] and meta.ram_gb == 0 and meta.min_llama_build == 0

    def test_profil_livre_pointe_la_premiere_partie(self):
        for tid in ("48", "64"):
            profile = find_tier_profile(_REPO / "scripts" / "arbitrage_profiles", tid)
            assert profile is not None and "qwen4" in profile.name
            text = profile.read_text()
            assert "-ot per_layer_token_embd=CPU" in text and "--lazy-mode off" in text
            assert "--spec-type" not in text  # MTP non activé par défaut (qualité avant vitesse)

    def test_metadonnees_shell_pour_install_sh(self):
        rendered = render_tier_metadata_shell("64")
        assert "LLM_FILES='UD-Q8_K_XL/Qwen4-35B-A3B-UD-Q8_K_XL-00001-of-00002.gguf " in rendered
        assert "LLM_MIN_LLAMA_BUILD=12969" in rendered
        assert "LLM_MIN_LLAMA_SEMVER='1.1.1'" in rendered


class TestRamDuPlacement:
    def test_tiers_qwen4_portent_la_ram(self):
        assert TIERS_BY_GB[48].ram_mb > 20000 and TIERS_BY_GB[64].ram_mb > 20000
        assert TIERS_BY_GB[32].ram_mb == 0

    def test_ram_insuffisante_refuse_avec_raison(self):
        placement = plan_for_tier(64, _3090, ram_total_mb=32 * 1024)
        assert not placement.feasible and "RAM système insuffisante" in placement.reason

    def test_ram_suffisante_accepte(self):
        assert plan_for_tier(64, _3090, ram_total_mb=128 * 1024).feasible

    def test_ram_inconnue_avertit_sans_refuser(self):
        placement = plan_for_tier(64, _3090, ram_total_mb=None)
        assert placement.feasible
        assert any("RAM système non mesurée" in w for w in placement.warnings)

    def test_recommend_descend_au_palier_sans_table(self):
        placement = recommend(_3090, ram_total_mb=32 * 1024)
        assert placement.feasible and placement.tier_gb is not None and placement.tier_gb < 48


class TestVersionDuModele:
    def _report(self, semver: str, min_semver: str | None):
        return evaluate_runtime(
            path="/x", version_build=None, version_commit=None, describe_build=None,
            describe_ahead=0, describe_commit=None, missing_libs=[], has_cuda=True,
            semver=semver, min_build=12969, min_semver=min_semver,
        )

    def test_semver_trop_ancien_pour_le_modele_avertit(self):
        report = self._report("0.8.0", "1.1.1")
        assert report.level == "warn" and report.usable
        assert any("v1.1.1" in f.message for f in report.findings)

    def test_semver_suffisant(self):
        assert self._report("1.1.1", "1.1.1").level == "ok"
        assert self._report("1.10.0", "1.1.1").level == "ok"


class TestPresenceDesParties:
    def _spec(self) -> ModelSpec:
        return ModelSpec("arbitrage_llm", "L", "unsloth/X", "Q8/X-Q8-00001-of-00002.gguf", "gguf",
                         "X", False, "Apache-2.0", "u", 1.0)

    def test_absent_si_une_partie_manque(self, tmp_path: Path):
        d = tmp_path / "X" / "Q8"
        d.mkdir(parents=True)
        (d / "X-Q8-00001-of-00002.gguf").write_bytes(b"a" * 10)
        assert model_status(self._spec(), hf_home=tmp_path / "hf", models_dir=tmp_path)["present"] is False

    def test_present_et_taille_cumulee(self, tmp_path: Path):
        d = tmp_path / "X" / "Q8"
        d.mkdir(parents=True)
        (d / "X-Q8-00001-of-00002.gguf").write_bytes(b"a" * 10)
        (d / "X-Q8-00002-of-00002.gguf").write_bytes(b"b" * 5)
        status = model_status(self._spec(), hf_home=tmp_path / "hf", models_dir=tmp_path)
        assert status["present"] is True and status["size_bytes"] == 15


def _load_detector():
    import importlib.util
    from pathlib import Path as _P
    path = _P(__file__).resolve().parent.parent / "scripts" / "detect_llama_server.py"
    spec = importlib.util.spec_from_file_location("detect_llama_server_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_detector_probes_with_the_profile_library_path():
    """Le précompilé ai-dock v1.1.1 a ses .so à côté du binaire et un RUNPATH vers son
    dossier de build : sonder sans le dossier du binaire le déclarait « ne se chargera pas »."""
    detector = _load_detector()
    env = detector.launch_env("/opt/llama/bin/llama-server",
                              {"LLAMA_LD_LIBRARY_PATH": "/opt/extra", "LD_LIBRARY_PATH": "/usr/x"})
    assert env["LD_LIBRARY_PATH"] == "/opt/llama/bin:/opt/extra:/usr/x"
    assert detector.launch_env("/b/llama-server", {})["LD_LIBRARY_PATH"] == "/b"
