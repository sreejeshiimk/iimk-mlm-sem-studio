# IIMK MLM & SEM Studio — container image (Python + R in one image).
# The recipe mirrors the environment in which the test suite passed: Ubuntu 24.04, R 4.3.3 and R packages from the
# Ubuntu repositories, Python 3.12 with requirements.txt.
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive PYTHONUNBUFFERED=1 IIMK_R_TIMEOUT=300 IIMK_R_MEMORY_MB=3072
RUN apt-get update && apt-get install -y --no-install-recommends \
        python3 python3-venv python3-pip curl ca-certificates \
        r-base-core r-cran-jsonlite r-cran-lme4 r-cran-lmertest r-cran-pbkrtest r-cran-glmmtmb \
        r-cran-lavaan r-cran-semtools r-cran-mice r-cran-performance r-cran-openmx \
    && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home --uid 10001 studio
WORKDIR /app
COPY requirements.txt .
RUN python3 -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir -r requirements.txt
ENV PATH="/opt/venv/bin:$PATH"
COPY --chown=studio:studio . .
USER studio
EXPOSE 8501
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s CMD curl -fs http://localhost:8501/_stcore/health || exit 1
CMD ["streamlit", "run", "app.py", "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true"]
