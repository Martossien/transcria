from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path

import pytest
import yaml

from transcria.installer import arbitrage as arbitrage_module
from transcria.installer.arbitrage import (
    DownloadClient,
    LlamaFallback,
    PlacementRecommendation,
    apply_placement_calibration,
    apply_profile,
    get_tier_metadata,
    parse_gpu_sizes_csv,
    recommend_placement_tier,
    recommend_tier,
    render_download_client_shell,
    render_llama_fallback_shell,
    render_placement_recommendation_shell,
    render_prompt,
    render_setup_log,
    render_tier_metadata_shell,
    render_wrapper,
    retarget_wrapper_gpu,
    run_llama_detector,
    select_download_client,
    select_llama_fallback,
    status,
)


def _make_repo(tmp_path: Path) -> tuple[Path, Path]:
    repo = tmp_path / "repo"
    profiles = repo / "scripts" / "arbitrage_profiles"
    profiles.mkdir(parents=True)
    profile = profiles / "48gb_test.sh"
    profile.write_text("#!/usr/bin/env bash\nexec llama-server \"$@\"\n", encoding="utf-8")
    profile.chmod(0o755)
    config = repo / "config.yaml"
    config.write_text(
        """services:
  arbitrage_script: ./scripts/launch_arbitrage.sh
gpu:
  llm_vram_mb: 1
  llm_gpu_indices:
  - 9
  llm_vram_mb_per_gpu:
  - 1
""",
        encoding="utf-8",
    )
    return repo, config


def test_render_wrapper_sets_local_defaults_without_literal_quotes(tmp_path):
    profile = tmp_path / "profile's dir" / "launch.sh"

    content = render_wrapper(
        profile_path=profile,
        models_dir="/models with spaces",
        llama_server="/opt/llama's/bin/llama-server",
        gpu_indices=[0, 1],
    )

    assert "export MODELS_DIR='/models with spaces'" in content
    assert "export LLAMA_SERVER='/opt/llama'\"'\"'s/bin/llama-server'" in content
    assert 'export MODELS_DIR="${MODELS_DIR:-' not in content
    assert 'export ARBITRAGE_GPU="${ARBITRAGE_GPU:-0,1}"' in content
    assert "exec '/" in content


def test_apply_profile_generates_wrapper_and_updates_config(tmp_path):
    repo, config = _make_repo(tmp_path)

    output = apply_profile(
        repo_root=repo,
        config_path=config,
        tier="48gb",
        models_dir="/srv/models",
        llama_server="/opt/llama/bin/llama-server",
        gpu_sizes_csv="",  # topologie inconnue → indices du palier (test hermétique)
    )

    assert output == (repo / "scripts" / "generated" / "launch_arbitrage.local.sh").resolve()
    wrapper = output.read_text(encoding="utf-8")
    assert "Fichier généré localement" in wrapper
    assert "export MODELS_DIR='/srv/models'" in wrapper
    assert "export LLAMA_SERVER='/opt/llama/bin/llama-server'" in wrapper
    assert str((repo / "scripts" / "arbitrage_profiles" / "48gb_test.sh").resolve()) in wrapper
    assert stat.S_IMODE(os.stat(output).st_mode) & stat.S_IXUSR

    cfg = yaml.safe_load(config.read_text(encoding="utf-8"))
    assert cfg["services"]["arbitrage_script"] == str(output)
    assert cfg["gpu"]["llm_vram_mb"] == 48000
    assert cfg["gpu"]["llm_gpu_indices"] == [0, 1]
    assert cfg["gpu"]["llm_vram_mb_per_gpu"] == [24000, 24000]


def test_status_reports_configured_script(tmp_path):
    repo, config = _make_repo(tmp_path)

    lines = status(repo_root=repo, config_path=config)

    assert lines[0] == "services.arbitrage_script: ./scripts/launch_arbitrage.sh"
    assert "script introuvable" in lines[1]


def test_render_setup_log_for_llm_selection_events():
    assert render_setup_log(event="profile-skipped", profile="web") == "INFO:Profil web : LLM d'arbitrage locale non requise\n"
    assert render_setup_log(event="vram-too-low", value="8192") == "WARN:VRAM totale 8192 Mio (< 12 Go) — pas de LLM d'arbitrage local.\n"
    assert render_setup_log(event="raw-mode") == (
        "INFO:TranscrIA fonctionnera en TRANSCRIPTION BRUTE (résumé/correction LLM désactivés).\n"
    )
    assert render_setup_log(event="opencode-missing") == (
        "WARN:opencode absent — LLM d'arbitrage non configurable (transcription brute).\n"
    )
    assert render_setup_log(event="opencode-install-later") == (
        "INFO:Installez opencode puis relancez, ou utilisez scripts/switch_arbitrage_llm.sh plus tard.\n"
    )
    assert render_setup_log(event="vram-status", value="49152", gpu_count="2", max_mb="24576") == (
        "OK:VRAM : total 49152 Mio sur 2 GPU (plus grande carte 24576 Mio)\n"
    )
    assert render_setup_log(event="planner-fallback") == (
        "WARN:Planner de placement indisponible — recommandation par VRAM totale (moins fiable).\n"
    )
    assert render_setup_log(event="no-tier") == (
        "WARN:Aucun palier LLM ne tient sur cette topologie — transcription brute conseillée.\n"
    )
    assert render_setup_log(event="recommended-tier", tier="24", label="Qwen test") == (
        "INFO:Palier recommandé : 24 Go → Qwen test\n"
    )
    assert render_setup_log(event="tiers-info") == (
        "INFO:Paliers : 12 / 16 / 24 / 32 / 48 / 64 (Go) — laisser vide pour ignorer.\n"
    )


def test_render_setup_log_for_llm_download_and_activation_events():
    assert render_setup_log(event="llama-qualified", value="/opt/llama-server", tier="9632", label="git") == (
        "OK:llama-server qualifié : /opt/llama-server (build 9632, source git)\n"
    )
    assert render_setup_log(event="llama-unusable", value="/opt/llama-server", tier="too-old") == (
        "WARN:llama-server trouvé mais NON utilisable (too-old) : /opt/llama-server\n"
    )
    assert render_setup_log(event="llama-ld-hint", value="/opt/llama/lib") == (
        "WARN:Libs llama hors chemins standard — exportez LLAMA_LD_LIBRARY_PATH=/opt/llama/lib "
        "dans l'environnement du service (les profils l'honorent).\n"
    )
    assert render_setup_log(event="model-present", value="/models/model.gguf") == "OK:Modèle déjà présent : /models/model.gguf\n"
    assert render_setup_log(event="hf-cli-missing") == (
        "ERROR:Ni 'hf' ni 'huggingface-cli' trouvés — installez : pip install -U huggingface_hub\n"
    )
    assert render_setup_log(event="download-start", value="model.gguf", tier="hf", label="/models") == (
        "INFO:Téléchargement (hf) de model.gguf → /models (peut prendre plusieurs minutes)…\n"
    )
    assert render_setup_log(event="model-downloaded", value="/models/model.gguf") == "OK:Modèle téléchargé : /models/model.gguf\n"
    assert render_setup_log(event="download-failed") == "ERROR:Téléchargement échoué — vérifiez la connectivité / le HF_TOKEN.\n"
    assert render_setup_log(event="download-skipped") == "INFO:Téléchargement ignoré.\n"
    assert render_setup_log(event="tier-activated", tier="48") == "OK:Palier 48 Go activé (alias générique 'arbitrage').\n"
    assert render_setup_log(event="calibration-ok") == "OK:Calibration GPU écrite (placement réel par carte).\n"
    assert render_setup_log(event="calibration-failed") == "WARN:Calibration auto échouée — vérifiez : scripts/check_arbitrage_llm.sh\n"
    assert render_setup_log(event="start-managed") == (
        "INFO:Démarrage de la LLM : géré par TranscrIA via services.arbitrage_script.\n"
    )
    assert render_setup_log(event="switch-incomplete", tier="48") == (
        "WARN:Bascule de palier incomplète — voir scripts/switch_arbitrage_llm.sh 48gb\n"
    )
    assert render_setup_log(event="model-absent") == (
        "INFO:Modèle absent — palier non activé (transcription brute pour l'instant).\n"
    )
    assert render_setup_log(event="ignored") == "INFO:LLM d'arbitrage ignoré — transcription brute. Activable plus tard :\n"
    assert render_setup_log(event="manual-switch") == (
        "INFO:  scripts/switch_arbitrage_llm.sh <palier>  (après téléchargement du modèle)\n"
    )


def test_render_setup_log_rejects_unknown_event():
    with pytest.raises(ValueError, match="événement LLM inconnu : bad"):
        render_setup_log(event="bad")


def test_render_prompt_for_llm_interactive_questions():
    assert render_prompt(prompt="tier") == "Palier LLM à installer"
    assert render_prompt(prompt="models-dir") == "Répertoire de téléchargement des modèles"
    assert render_prompt(prompt="llama-server") == "Chemin du binaire llama-server (≥ b9630 — voir scripts/detect_llama_server.py)"
    assert render_prompt(prompt="download", label="Qwen test", repo="org/model") == "Télécharger Qwen test depuis org/model ?"


def test_render_prompt_rejects_unknown_prompt():
    with pytest.raises(ValueError, match="prompt LLM inconnu : bad"):
        render_prompt(prompt="bad")


def test_recommend_tier_from_total_vram():
    assert recommend_tier(61000) == "64"
    assert recommend_tier(46000) == "48"
    assert recommend_tier(31000) == "32"
    assert recommend_tier(23000) == "24"
    assert recommend_tier(15500) == "16"
    assert recommend_tier(11500) == "12"
    assert recommend_tier(11499) == "8"    # palier 8 Go (LFM2.5-2.6B, 2026-08)
    assert recommend_tier(7500) == "8"
    assert recommend_tier(7499) == "0"


def test_parse_gpu_sizes_csv_accepts_commas_and_spaces():
    assert parse_gpu_sizes_csv("24576, 49152 65536") == [24576, 49152, 65536]


def test_parse_gpu_sizes_csv_rejects_invalid_token():
    with pytest.raises(ValueError, match="taille GPU invalide : nope"):
        parse_gpu_sizes_csv("24576,nope")


def test_recommend_placement_tier_prefers_topology_planner(monkeypatch):
    # RAM fixée : le palier 48 (Qwen4) exige ~38 Go de RAM système — un runner CI en a moins.
    monkeypatch.setattr(arbitrage_module, "system_ram_mb", lambda: 128 * 1024)
    recommendation = recommend_placement_tier(gpu_sizes_csv="24576,24576", total_vram_mb=49152)

    assert recommendation.tier == "48"
    assert recommendation.planner_fallback is False
    assert recommendation.feasible is True


def test_recommend_placement_tier_steps_down_when_ram_is_short(monkeypatch):
    """Même GPU, RAM système trop faible pour la table n-gram de Qwen4 → palier 32."""
    monkeypatch.setattr(arbitrage_module, "system_ram_mb", lambda: 16 * 1024)
    recommendation = recommend_placement_tier(gpu_sizes_csv="24576,24576", total_vram_mb=49152)

    assert recommendation.tier == "32"


def test_recommend_placement_tier_does_not_fallback_when_topology_has_no_feasible_tier():
    # Sous le palier 8 (2026-08) : des cartes de 6 Go restent infaisables.
    recommendation = recommend_placement_tier(gpu_sizes_csv="6144,6144", total_vram_mb=12288)

    assert recommendation.tier == ""
    assert recommendation.planner_fallback is False
    assert recommendation.feasible is False


def test_recommend_placement_tier_two_gaming_cards_pick_tier_8():
    # 2× 8 Go : le palier 8 mono (LFM2.5-2.6B) est désormais plaçable sur une carte.
    recommendation = recommend_placement_tier(gpu_sizes_csv="8192,8192", total_vram_mb=16384)

    assert recommendation.tier == "8"
    assert recommendation.feasible is True


def test_recommend_placement_tier_falls_back_only_without_gpu_sizes():
    recommendation = recommend_placement_tier(gpu_sizes_csv="", total_vram_mb=16384)

    assert recommendation == PlacementRecommendation(tier="16", planner_fallback=True, feasible=True)


def test_render_placement_recommendation_shell_is_filterable():
    rendered = render_placement_recommendation_shell(PlacementRecommendation(tier="48", planner_fallback=False, feasible=True))

    assert "LLM_REC_TIER='48'" in rendered
    assert "LLM_PLANNER_FALLBACK=0" in rendered
    assert "LLM_PLACEMENT_FEASIBLE=1" in rendered


def test_apply_placement_calibration_writes_topology_plan(tmp_path: Path):
    config = tmp_path / "config.yaml"
    config.write_text("gpu:\n  llm_vram_mb: 1\n", encoding="utf-8")

    placement = apply_placement_calibration(gpu_sizes_csv="24576,24576", tier="32", config_path=config)

    cfg = yaml.safe_load(config.read_text(encoding="utf-8"))
    assert placement.feasible is True
    assert cfg["gpu"]["llm_vram_mb"] == 28500
    assert cfg["gpu"]["llm_gpu_indices"] == [0, 1]
    assert cfg["gpu"]["llm_vram_mb_per_gpu"] == [14250, 14250]


def test_apply_profile_cible_la_plus_grosse_carte_de_la_machine(tmp_path: Path):
    """Issue #14 : le palier est écrit pour un banc (carte 0) ; la machine peut différer.

    Vaut aussi pour la bascule manuelle `scripts/switch_arbitrage_llm.sh`, qui ne passe
    pas par la calibration de install.sh.
    """
    repo, config = _make_repo(tmp_path)
    profile = repo / "scripts" / "arbitrage_profiles" / "16gb_test.sh"
    profile.write_text("#!/usr/bin/env bash\nexec llama-server \"$@\"\n", encoding="utf-8")
    profile.chmod(0o755)

    output = apply_profile(
        repo_root=repo,
        config_path=config,
        tier="16gb",
        gpu_sizes_csv="8192,16311",  # RTX 2070 en slot 0, 5060 Ti 16 Go en slot 1
    )

    assert 'export ARBITRAGE_GPU="${ARBITRAGE_GPU:-1}"' in output.read_text(encoding="utf-8")
    cfg = yaml.safe_load(config.read_text(encoding="utf-8"))
    assert cfg["gpu"]["llm_gpu_indices"] == [1]


def test_apply_placement_calibration_retargets_wrapper_on_biggest_card(tmp_path: Path):
    """Issue #14 : machine dont la plus grosse carte est l'index 1 (RTX 2070 + 5060 Ti).

    Le wrapper est écrit depuis le palier (carte 0) ; la calibration doit le réaligner,
    sinon la LLM part sur la petite carte alors que la config réserve l'autre.
    """
    config = tmp_path / "config.yaml"
    wrapper = tmp_path / "launch_arbitrage.local.sh"
    wrapper.write_text(render_wrapper(profile_path=Path("/opt/profile.sh"), gpu_indices=[0]), encoding="utf-8")
    config.write_text(
        f"gpu:\n  llm_vram_mb: 1\nservices:\n  arbitrage_script: {wrapper}\n", encoding="utf-8"
    )

    placement = apply_placement_calibration(gpu_sizes_csv="8192,16311", tier="16", config_path=config)

    cfg = yaml.safe_load(config.read_text(encoding="utf-8"))
    assert placement.gpu_indices == [1]
    assert cfg["gpu"]["llm_gpu_indices"] == [1]
    assert 'export ARBITRAGE_GPU="${ARBITRAGE_GPU:-1}"' in wrapper.read_text(encoding="utf-8")


def test_retarget_wrapper_gpu_est_idempotent_et_sans_effet_hors_cible(tmp_path: Path):
    wrapper = tmp_path / "launch.sh"
    wrapper.write_text(render_wrapper(profile_path=Path("/opt/profile.sh"), gpu_indices=[1]), encoding="utf-8")

    assert retarget_wrapper_gpu(wrapper, [1]) is False  # déjà aligné : pas de réécriture
    assert retarget_wrapper_gpu(tmp_path / "absent.sh", [1]) is False
    assert retarget_wrapper_gpu(wrapper, [0, 1]) is True
    assert 'export ARBITRAGE_GPU="${ARBITRAGE_GPU:-0,1}"' in wrapper.read_text(encoding="utf-8")


def test_get_tier_metadata_for_download_plan():
    metadata = get_tier_metadata("24")

    assert metadata.repo == "unsloth/Qwen3.6-35B-A3B-GGUF"
    assert metadata.file == "Qwen3.6-35B-A3B-UD-IQ4_NL_XL.gguf"
    assert metadata.directory == "Qwen3.6-35B-A3B-UD-IQ4_NL_XL"
    assert metadata.context == 262144
    # Libellé généré SANS taille en dur (l'empreinte est dérivée) : nom du modèle + contexte.
    assert "Qwen3.6-35B-A3B-UD-IQ4_NL_XL" in metadata.label and "Go" not in metadata.label


def test_get_tier_metadata_rejects_unknown_tier():
    with pytest.raises(ValueError, match="palier LLM inconnu : 18"):
        get_tier_metadata("18")


def test_render_tier_metadata_shell_is_filterable():
    rendered = render_tier_metadata_shell("48")

    assert "LLM_REPO='unsloth/Qwen4-35B-A3B-GGUF'" in rendered
    assert "LLM_FILE='UD-Q6_K_XL/Qwen4-35B-A3B-UD-Q6_K_XL-00001-of-00002.gguf'" in rendered
    assert "LLM_DIR='Qwen4-35B-A3B-GGUF'" in rendered
    assert "LLM_LABEL='Qwen4-35B-A3B-UD-Q6_K_XL (256K ctx)'" in rendered
    assert "LLM_CONTEXT=262144" in rendered
    # Chaque ligne passe le filtre d'install.sh (eval_prefixed_shell_assignments).
    import re
    pattern = re.compile(r"^LLM_[A-Z_]+=(\"[^\"]*\"|'[^']*'|[A-Za-z0-9_./:+,=-]*)$")
    assert all(pattern.match(line) for line in rendered.splitlines() if line)


def test_select_download_client_prefers_hf(monkeypatch):
    monkeypatch.setattr(
        "transcria.installer.arbitrage.first_available",
        lambda names: type("Check", (), {"name": names[0], "path": Path("/usr/bin/hf")})(),
    )

    assert select_download_client() == DownloadClient(name="hf", path=Path("/usr/bin/hf"))


def test_select_download_client_handles_missing_client(monkeypatch):
    monkeypatch.setattr("transcria.installer.arbitrage.first_available", lambda _names: None)

    assert select_download_client() == DownloadClient(name="", path=None)


def test_render_download_client_shell_is_filterable():
    rendered = render_download_client_shell(DownloadClient(name="huggingface-cli", path=Path("/opt/hf cli")))

    assert "LLM_HF_DL='huggingface-cli'" in rendered
    assert "LLM_HF_DL_PATH='/opt/hf cli'" in rendered


def test_select_llama_fallback_uses_user_tree_when_path_missing(monkeypatch, tmp_path: Path):
    server = tmp_path / "llama.cpp" / "build" / "bin" / "llama-server"
    server.parent.mkdir(parents=True)
    server.write_text("#!/bin/sh\n", encoding="utf-8")
    server.chmod(0o755)
    monkeypatch.setattr("transcria.installer.arbitrage.first_available", lambda _names: None)

    assert select_llama_fallback(user_home=tmp_path) == LlamaFallback(server=server)


def test_select_llama_fallback_handles_missing_server(monkeypatch, tmp_path: Path):
    monkeypatch.setattr("transcria.installer.arbitrage.first_available", lambda _names: None)

    assert select_llama_fallback(user_home=tmp_path) == LlamaFallback(server=None)


def test_render_llama_fallback_shell_is_filterable():
    rendered = render_llama_fallback_shell(LlamaFallback(server=Path("/opt/llama server")))

    assert "LLAMA_FALLBACK='/opt/llama server'" in rendered


def test_run_llama_detector_is_non_blocking(monkeypatch, tmp_path: Path):
    calls: list[list[str]] = []

    def fake_run(cmd: list[str], **_kwargs) -> subprocess.CompletedProcess[str]:
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 2, stdout='LLAMA_FOUND=0\nLLAMA_SERVER=""\n', stderr="introuvable\n")

    monkeypatch.setattr("transcria.installer.arbitrage.subprocess.run", fake_run)

    stdout, stderr = run_llama_detector(repo_root=tmp_path, python_bin="/venv/bin/python")

    assert calls == [["/venv/bin/python", str(tmp_path / "scripts" / "detect_llama_server.py"), "--format", "shell"]]
    assert 'LLAMA_SERVER=""' in stdout
    assert stderr == "introuvable\n"


# Options llama-server qu'AUCUN profil livré ne doit passer : elles n'existent que sur une
# partie de la plage de versions supportée (b9630 → semver), et un argument inconnu fait
# sortir llama-server avant d'ouvrir son port.
#   --no-mmap / --mmap / --mlock : retirées en v0.5.0 (remplacées par --load-mode) ;
#   --load-mode                  : absente avant b10105.
# Le chargement par défaut (mmap) marche partout ; mesuré à +1,5 s sur un 27B, RSS égal.
_VERSION_BOUND_LLAMA_FLAGS = ("--no-mmap", "--mmap", "--mlock", "--load-mode")


def test_shipped_launch_profiles_avoid_version_bound_llama_flags():
    scripts = Path(__file__).resolve().parents[1] / "scripts"
    shipped = sorted((scripts / "arbitrage_profiles").glob("*.sh")) + [
        scripts / "launch_arbitrage.sh", scripts / "launch_arbitrage.sh.template"]
    assert len(shipped) >= 9
    for script in shipped:
        code = [line for line in script.read_text(encoding="utf-8").splitlines() if not line.lstrip().startswith("#")]
        for flag in _VERSION_BOUND_LLAMA_FLAGS:
            assert not any(flag in line.split() for line in code), f"{script.name} passe {flag}"


def test_each_llamacpp_tier_has_exactly_one_profile_launching_the_catalogue_model():
    # Le catalogue et les profils livrés ne doivent pas dériver : pour chaque palier, UN
    # script charge le fichier du catalogue, et c'est celui que rend la recherche — même
    # quand un ancien profil du même palier est conservé pour les installations existantes.
    from transcria.installer.tiers import LLM_TIERS, find_tier_profile

    profiles_dir = Path(__file__).resolve().parents[1] / "scripts" / "arbitrage_profiles"
    for tier_id, meta in LLM_TIERS.items():
        launching = [p.name for p in sorted(profiles_dir.glob(f"{tier_id}gb_*.sh"))
                     if meta.file in p.read_text(encoding="utf-8")]
        assert len(launching) == 1, f"palier {tier_id} : {launching} chargent {meta.file}"
        found = find_tier_profile(profiles_dir, tier_id)
        assert found is not None and found.name == launching[0]
        assert find_tier_profile(profiles_dir, f"{tier_id}gb") == found   # les deux graphies


def test_find_tier_profile_prefers_the_catalogue_model_over_alphabetical_order(tmp_path, monkeypatch):
    import transcria.installer.tiers as tiers_mod

    (tmp_path / "32gb_ancien.sh").write_text('--model "$MODELS_DIR/ancien/ancien.gguf"\n')
    (tmp_path / "32gb_nouveau.sh").write_text('--model "$MODELS_DIR/nouveau/nouveau.gguf"\n')
    meta = tiers_mod.LlmTierMetadata(tier="32", repo="r", file="nouveau.gguf", directory="nouveau", label="l")
    monkeypatch.setattr(tiers_mod, "get_tier_metadata", lambda tier: meta)

    assert tiers_mod.find_tier_profile(tmp_path, "32").name == "32gb_nouveau.sh"
    assert tiers_mod.find_tier_profile(tmp_path, "99") is None


def test_find_tier_profile_falls_back_to_first_match_outside_the_catalogue(tmp_path):
    from transcria.installer.tiers import find_tier_profile

    (tmp_path / "99gb_b.sh").write_text("x\n")
    (tmp_path / "99gb_a.sh").write_text("x\n")
    assert find_tier_profile(tmp_path, "99").name == "99gb_a.sh"
