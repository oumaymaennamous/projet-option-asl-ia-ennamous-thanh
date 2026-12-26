# Image d'entraînement J4 : mêmes bibliothèques que requirements.txt (J3).
# Base : tag de patch, non épinglé par digest (limite connue, cf. R6/J5).
FROM docker.io/library/python:3.12.10-slim

ARG GIT_COMMIT=unknown

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    GIT_COMMIT=${GIT_COMMIT}

RUN useradd --create-home --uid 10001 trainer
WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY src/ ./src/
# train.py écrit dans data/ (cache du CSV, fichiers verify_*) relativement au répertoire courant
RUN mkdir -p /app/data && \
    python -c "import pandas as pd; \
        pd.read_csv('https://raw.githubusercontent.com/IBM/telco-customer-churn-on-icp4d/master/data/Telco-Customer-Churn.csv') \
        .to_csv('/app/data/telco_churn.csv', index=False)" && \
    chown -R trainer:trainer /app

USER trainer
ENTRYPOINT ["python"]
CMD ["src/train.py", "--help"]