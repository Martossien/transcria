# From zero to your first meeting minutes

*([Version française](QUICKSTART.md))*

> **On Windows 11?** The WSL2 + Docker path is described step by step in
> [QUICKSTART_WINDOWS.en.md](QUICKSTART_WINDOWS.en.md).

One page, two paths — pick **one**. Common prerequisite: a Linux machine with an NVIDIA
GPU (compute capability ≥ 7.5; **from 8 GB VRAM** — native and Docker alike, slim and
bundled; on a card under 12 GB the 8 GB-tier LLM is picked automatically — and even
**without a GPU**: CPU transcription via the Kroko engine, no
LLM phases) and its driver installed (`nvidia-smi` must respond).

## Path 1 — Docker (try the project, recommended)

**Step 0 — prepare the host (once).** Docker **≥ 25** (Docker CE — the `docker.io`
package from Ubuntu/Debian repos is not enough), then clone the repo and grant GPU
access:

```bash
git clone https://github.com/Martossien/transcria.git && cd transcria
scripts/setup_docker_gpu.sh          # nvidia-container-toolkit + CDI spec + verification
```

**Step 1 — one command.**

```bash
scripts/docker_quickstart.sh --bundled     # → http://localhost:7870
```

`--bundled` pulls the image with models **baked in** (~60 GB — the size of a big video
game — but then: zero downloads, works offline). Without `--bundled`, the slim image is
light but downloads models at the first job.

**Step 2 — first account.** Open `http://localhost:7870`: on the **first visit**, the
portal asks you to **create the administrator account** (username + password of your
choice). Nothing to remember, nothing to dig up — you are signed in right away.
(Automation: setting `auth.first_admin_password` in `config.yaml` creates the account
at first boot, no page shown.)

**Step 3 — first minutes.** "New processing" → drop the meeting audio (or record from
the mic) → pick a **profile** (e.g. *Corrected Word report*) → let it run → download
the DOCX (plus the SRT and the full ZIP).

## Path 2 — Native install (deploy on a GPU host)

```bash
git clone https://github.com/Martossien/transcria.git && cd transcria
./install.sh          # EXPRESS mode: detections, one summary, one confirmation
./start.sh            # migrations, then the server → http://localhost:7870
```

Express mode detects everything (GPU → LLM tier, psql → PostgreSQL, HF token → models)
and shows "here is what I am going to do" before acting. If PostgreSQL is missing, it
offers to install it (or to start it when it is merely stopped) — one question, never
silently; declining keeps SQLite, which is fine for single-user use; `./install.sh --expert` brings
back the step-by-step questions. Without an HF token, the install picks, with a GPU of 12 GB or more, **Cohere Transcribe 2.0**
served by audio.cpp (`cohere2`, not gated; whisper is the fallback if its setup fails), **Kroko** otherwise, and
**"auto"** diarization (Nemotron 3, 1 to 8 voices, no account required) — the gated Cohere
STT can be enabled later from **Administration → Models** with a token.

After login, the **first-run checklist** on the home page points out what is missing
(absent models, GPU not seen…) with a link to fix each item, and disappears once
everything is green. For production: `sudo systemctl enable --now transcria`, and
`venv/bin/python scripts/doctor.py` validates the install at any time.

## Next

- [INSTALL.md](INSTALL.md) — full reference (options, distributed roles, troubleshooting)
- [DOCKER.md](DOCKER.md) — slim/bundled images, GPU, compose, rollback
- [TESTERS.md](TESTERS.md) — the 15-minute smoke test
