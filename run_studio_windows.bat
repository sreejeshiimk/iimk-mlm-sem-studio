@echo off
REM IIMK MLM & SEM Studio - Windows launcher. Needs Python 3.12 or 3.13 (python.org) and, for CFA/SEM/GLMM, R (cran.r-project.org).
cd /d "%~dp0"
where python >nul 2>nul || (echo Python was not found. Install Python 3.12+ from https://www.python.org and tick "Add to PATH". & pause & exit /b 1)
if not exist .venv (
  echo First start: creating the Python environment ^(a few minutes^)...
  python -m venv .venv || (pause & exit /b 1)
  .venv\Scripts\python -m pip install --upgrade pip
  .venv\Scripts\python -m pip install -r requirements.txt || (pause & exit /b 1)
)
where Rscript >nul 2>nul
if errorlevel 1 (
  if exist "%ProgramFiles%\R" (echo R found in Program Files.) else (echo NOTE: R was not found. HLM works; CFA, multilevel SEM and GLMM need R. See README.)
)
.venv\Scripts\python -m streamlit run app.py --browser.gatherUsageStats false
pause
