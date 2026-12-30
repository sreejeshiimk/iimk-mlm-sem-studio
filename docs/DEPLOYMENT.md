# Deployment

## A. Your own computer (recommended for confidential research data)
See README → Quick start. Data never leave the machine (keep AI off for confidential data).

## B. An institutional server or VM (Ubuntu 24.04)
```bash
sudo apt-get update && sudo apt-get install -y python3-venv r-base-core r-cran-jsonlite r-cran-lme4 r-cran-lmertest \
     r-cran-pbkrtest r-cran-glmmtmb r-cran-lavaan r-cran-semtools r-cran-mice r-cran-performance r-cran-openmx
git clone <this repository> studio && cd studio
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python tools/smoke_test.py                     # must print RESULT: PASS
.venv/bin/streamlit run app.py --server.address 0.0.0.0 --server.port 8501
```
Put it behind the institution's HTTPS reverse proxy (nginx/Apache) and single sign-on if access should be restricted. Run it as a
systemd service for restarts. Health check: `GET /_stcore/health` → 200.

**Verified:** this exact recipe (Ubuntu 24.04, R 4.3.3 and packages from the Ubuntu repositories, Python 3.12 from `requirements.txt`)
passed the full test suite (33 tests) and the browser end-to-end test.

## C. Container (Docker)
```bash
docker build -t iimk-studio .
docker run -p 8501:8501 --memory 6g iimk-studio
```
The `Dockerfile` uses the same recipe as B. **Not verified:** the image itself could not be built in the development environment (no
access to Docker Hub); its steps were run on an identical Ubuntu 24.04 host instead. Build and run `tools/smoke_test.py` inside the container
once (`docker run --rm iimk-studio python tools/smoke_test.py`) before production use.

Container hosts: Google Cloud Run, Azure Container Apps, AWS App Runner, Render, Railway, Fly.io. Settings: at least 2 vCPU and 4–6 GB
memory; request timeout ≥ 300 s (two-level SEM can take a minute); session affinity on (Streamlit keeps state per connection); minimum
1 instance to avoid cold starts during class. Set AI keys as secrets (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`), never in the image.

## D. Streamlit Community Cloud
May work with a `packages.txt` listing the R packages above (`r-base-core`, `r-cran-lavaan`, …), but this is **not verified** and the free
tier's memory and CPU are limited; it is not recommended for a class of students running SEMs at the same time.

## E. Lite edition on Cloudflare Pages (browser only, HLM)
Upload the `site/` folder (see `site/` and the earlier `DEPLOY_CLOUDFLARE.md`). It contains the browser engine v1.3.0 (with the
standard-error fix), the case pages and the datasets. Cloudflare Pages cannot run the Studio (it hosts static files only).

## Operations
* Per-job limits: `IIMK_R_TIMEOUT` (default 300 s), `IIMK_R_MEMORY_MB` (default 3072, Linux/macOS); Advanced page: `IIMK_OMX_TIMEOUT`
  (default 3600 s) and `IIMK_JOB_WORKERS` (background analyses at once, default 2 — keep it at or below the number of CPU cores).
* Upload limit: `.streamlit/config.toml` → `server.maxUploadSize` (MB).
* Sessions are isolated: each browser session has its own project; the Python engine runs one HLM at a time across sessions (a lock), R jobs run in parallel subprocesses.
* Logs: Streamlit's stdout; R errors are shown to users (technical details only in research mode); no data or keys are logged.
