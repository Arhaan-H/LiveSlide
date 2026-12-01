FROM python:3.12-slim

ENV DEBIAN_FRONTEND=noninteractive \
    JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends openjdk-21-jre-headless \
    && groupadd --gid 1000 liveslide \
    && useradd --uid 1000 --gid liveslide --create-home liveslide \
    && mkdir -p /workspace/data /workspace/services/model/results \
    && chown -R liveslide:liveslide /workspace /home/liveslide \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /workspace/services/model
COPY services/model/pyproject.toml ./pyproject.toml
COPY services/model/src ./src
RUN pip install --no-cache-dir '.[spark]'
COPY services/model/configs ./configs
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONPATH=/workspace/services/model/src
USER 1000:1000
CMD ["python", "-m", "liveslide_model", "--help"]
