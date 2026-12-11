#!/usr/bin/env python3
"""Banc Playwright de l'étape 5 « Participants » — écoute des extraits d'un locuteur.

Instance JETABLE (config scratch, SQLite), sans GPU ni LLM. Un job est posé à l'étape 5 avec
six locuteurs et trois extraits chacun (WAV de silence). Retour utilisateur 2026-12 : les
lecteurs s'ouvraient tout en bas de la liste, sous le dernier locuteur. Vérifie : les extraits
s'ouvrent DANS la ligne du locuteur cliqué, juste sous son bouton ; ouvrir un second locuteur
ne ferme pas le premier ; un second clic referme ; la saisie des noms n'est pas perturbée.

    S=/tmp/clips_bench ; mkdir -p $S
    venv/bin/python scripts/bench/speaker_clips_walkthrough.py seed --config $S/config.yaml --db $S/app.db
    venv/bin/python ~/.claude/skills/webapp-testing/scripts/with_server.py \\
        --server "TRANSCRIA_CONFIG=$S/config.yaml TRANSCRIA_DATABASE_URL=sqlite:///$S/app.db TRANSCRIA_SECRET=bench \\
                  venv/bin/python app.py --port 7899" --port 7899 \\
        -- venv/bin/python scripts/bench/speaker_clips_walkthrough.py walk --base-url http://localhost:7899 \\
           --scratch $S --out $S/shots

Échoue (exit ≠ 0) sur toute erreur serveur, assertion manquée ou erreur console JS. Les captures
sont ensuite RELUES par un humain (règle du projet : piloter ET voir).
"""
from __future__ import annotations

import argparse
import os
import sys
import wave
from pathlib import Path

ADMIN_PW = "clips-bench-admin-pw"
SPEAKERS = [f"SPEAKER_{i:02d}" for i in range(6)]
CLIPS_PER_SPEAKER = 3


def _write_silence(path: Path, seconds: float = 1.0) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(b"\x00\x00" * int(16000 * seconds))


def cmd_seed(args) -> int:
    scratch = Path(args.config).resolve().parent
    (scratch / "jobs").mkdir(parents=True, exist_ok=True)
    Path(args.config).write_text(f"""
runtime: {{role: all}}
auth: {{first_admin_username: admin, first_admin_password: {ADMIN_PW}}}
storage: {{jobs_dir: {scratch / 'jobs'}, shared_backend: fs}}
notifications: {{email: {{enabled: false}}}}
workflow:
  queue: {{enabled: false}}
""", encoding="utf-8")
    os.environ["TRANSCRIA_CONFIG"] = str(args.config)
    os.environ["TRANSCRIA_DATABASE_URL"] = f"sqlite:///{args.db}"
    os.environ.setdefault("TRANSCRIA_SECRET", "bench")
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from app import create_app

    app = create_app(str(args.config), start_background_services=False)
    with app.app_context():
        from transcria.auth.store import UserStore
        from transcria.jobs.filesystem import JobFilesystem
        from transcria.jobs.models import JobState
        from transcria.jobs.store import JobStore

        admin = UserStore.get_by_username("admin")
        assert admin is not None, "admin non créé"
        job = JobStore.create_job(admin.id, title="Banc étape 5")
        fs = JobFilesystem(str(scratch / "jobs"), job.id)
        fs.save_json("context/meeting_context.json", {"title": "Banc étape 5", "meeting_type": "Formation",
                                                      "language": "fr"})
        fs.save_json("speakers/speaker_stats.json", {"speakers": [
            {"speaker_id": sid, "speaking_time_seconds": 120.0 - 10 * i, "turn_count": 12 - i}
            for i, sid in enumerate(SPEAKERS)
        ]})
        clips: dict[str, list[str]] = {}
        for sid in SPEAKERS:
            clips[sid] = []
            for n in range(CLIPS_PER_SPEAKER):
                name = f"{sid}_{n}.wav"
                _write_silence(fs.job_dir / "speakers" / "samples" / name)
                clips[sid].append(name)
        fs.save_json("speakers/speaker_clips.json", clips)
        JobStore.update_state(job.id, JobState.CONTEXT_DONE)
        (scratch / "job_id").write_text(job.id, encoding="utf-8")
    print(f"seed OK → {args.config} (job {job.id})")
    return 0


def cmd_walk(args) -> int:
    from playwright.sync_api import sync_playwright

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    job_id = (Path(args.scratch) / "job_id").read_text(encoding="utf-8").strip()
    failures: list[str] = []
    console_errors: list[str] = []
    server_errors: list[str] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        print(("[OK]   " if ok else "[FAIL] ") + name + (f" — {detail}" if detail else ""))
        if not ok:
            failures.append(name)

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        # Fenêtre basse : la liste des six locuteurs dépasse l'écran, comme chez l'utilisateur.
        page = browser.new_page(viewport={"width": 1280, "height": 620})
        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
        page.on("response", lambda r: server_errors.append(f"{r.status} {r.url}") if r.status >= 500 else None)

        page.goto(f"{args.base_url}/login", wait_until="networkidle")
        page.fill("input[name=username]", args.user)
        page.fill("input[name=password]", args.password)
        page.click("button[type=submit]")
        page.wait_for_load_state("load")
        page.goto(f"{args.base_url}/jobs/{job_id}", wait_until="load")

        first, second, last = (page.locator(f"#spk-{sid}") for sid in (SPEAKERS[0], SPEAKERS[1], SPEAKERS[-1]))
        if not first.is_visible():
            page.locator("details:has(#participants-list) > summary").first.click()
        first.scroll_into_view_if_needed()
        check("page : six locuteurs affichés", page.locator("#participants-list .speaker-item").count() == len(SPEAKERS))
        page.screenshot(path=str(out / "01_avant.png"))

        def play(row):
            row.locator("[data-action='TranscrIA.loadClips']").click()

        # 1. Les extraits s'ouvrent dans la ligne du locuteur cliqué, sous son bouton.
        play(first)
        first.locator(".clips-audio audio").first.wait_for(state="attached", timeout=5000)
        check("extraits : trois lecteurs dans la ligne du 1er locuteur",
              first.locator(".clips-audio audio").count() == CLIPS_PER_SPEAKER)
        check("extraits : aucun bloc hors d'une ligne de locuteur",
              page.locator("#participants-list > .clips-audio").count() == 0)
        box_btn = first.locator("[data-action='TranscrIA.loadClips']").bounding_box()
        box_clips = first.locator(".clips-audio").bounding_box()
        box_second = second.bounding_box()
        check("extraits : sous le bouton, au-dessus du locuteur suivant",
              bool(box_btn and box_clips and box_second)
              and box_btn["y"] < box_clips["y"] < box_second["y"],
              f"bouton y={box_btn and round(box_btn['y'])}, extraits y={box_clips and round(box_clips['y'])}, "
              f"suivant y={box_second and round(box_second['y'])}")
        in_view = page.evaluate(
            "(id) => { const r = document.querySelector('#spk-' + id + ' .clips-audio').getBoundingClientRect();"
            " return r.top >= 0 && r.bottom <= window.innerHeight; }", SPEAKERS[0])
        check("extraits : entièrement dans la fenêtre, sans ascenseur", bool(in_view))
        page.screenshot(path=str(out / "02_extraits_premier_locuteur.png"))

        # 2. Ouvrir un second locuteur ne ferme pas le premier.
        play(second)
        second.locator(".clips-audio audio").first.wait_for(state="attached", timeout=5000)
        check("deux locuteurs ouverts : le premier reste ouvert", first.locator(".clips-audio").count() == 1)
        check("deux locuteurs ouverts : le second a ses trois lecteurs",
              second.locator(".clips-audio audio").count() == CLIPS_PER_SPEAKER)
        src = second.locator(".clips-audio source").first.get_attribute("src") or ""
        check("second locuteur : ses propres extraits", SPEAKERS[1] in src, src)
        page.screenshot(path=str(out / "03_deux_locuteurs.png"), full_page=True)

        # 3. Un second clic referme, sans toucher à l'autre.
        play(first)
        check("second clic : extraits du premier refermés", first.locator(".clips-audio").count() == 0)
        check("second clic : extraits du second intacts", second.locator(".clips-audio").count() == 1)

        # 4. Dernier locuteur : les extraits restent dans sa ligne.
        last.scroll_into_view_if_needed()
        play(last)
        last.locator(".clips-audio audio").first.wait_for(state="attached", timeout=5000)
        check("dernier locuteur : trois lecteurs dans sa ligne",
              last.locator(".clips-audio audio").count() == CLIPS_PER_SPEAKER)

        # 5. Le fichier d'un extrait est bien servi.
        status = page.evaluate("(u) => fetch(u).then(r => r.status)", src)
        check("extrait servi (200)", status == 200, str(status))

        # 6. La saisie reste possible avec les extraits ouverts.
        second.locator(".speaker-name").fill("Personne A")
        check("saisie : le nom se remplit avec les extraits ouverts",
              second.locator(".speaker-name").input_value() == "Personne A")
        page.screenshot(path=str(out / "04_fin.png"), full_page=True)

        browser.close()

    check("aucune erreur serveur (≥ 500)", not server_errors, "; ".join(server_errors[:3]))
    check("aucune erreur console JS", not console_errors, "; ".join(console_errors[:3]))
    print(f"\n{len(failures)} échec(s) — captures dans {out}")
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("seed")
    s.add_argument("--config", required=True)
    s.add_argument("--db", required=True)
    s.set_defaults(fn=cmd_seed)
    w = sub.add_parser("walk")
    w.add_argument("--base-url", default="http://localhost:7899")
    w.add_argument("--scratch", required=True)
    w.add_argument("--out", required=True)
    w.add_argument("--user", default="admin")
    w.add_argument("--password", default=ADMIN_PW)
    w.set_defaults(fn=cmd_walk)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
