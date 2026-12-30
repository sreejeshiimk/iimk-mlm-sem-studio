#!/bin/bash
# IIMK MLM & SEM Studio - macOS launcher (double-click). Needs Python 3.12+ and, for CFA/SEM/GLMM, R from CRAN.
cd "$(dirname "$0")"
command -v python3 >/dev/null || { echo "Install Python 3.12+ from https://www.python.org"; read -r; exit 1; }
if [ ! -d .venv ]; then
  echo "First start: creating the Python environment (a few minutes)..."
  python3 -m venv .venv && .venv/bin/python -m pip install --upgrade pip && .venv/bin/python -m pip install -r requirements.txt || { read -r; exit 1; }
fi
command -v Rscript >/dev/null || [ -x /usr/local/bin/Rscript ] || echo "NOTE: R not found. HLM works; CFA, multilevel SEM and GLMM need R (see README)."
.venv/bin/python -m streamlit run app.py --browser.gatherUsageStats false
