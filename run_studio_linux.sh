#!/bin/bash
# IIMK MLM & SEM Studio - Linux launcher. Needs Python 3.12+ (python3-venv) and, for CFA/SEM/GLMM, R + packages (README).
set -e
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
  python3 -m venv .venv
  .venv/bin/python -m pip install --upgrade pip
  .venv/bin/python -m pip install -r requirements.txt
fi
command -v Rscript >/dev/null || echo "NOTE: R not found. HLM works; CFA, multilevel SEM and GLMM need R (see README)."
exec .venv/bin/python -m streamlit run app.py --browser.gatherUsageStats false "$@"
