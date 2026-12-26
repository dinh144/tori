FROM debian:trixie-slim
RUN apt-get update && apt-get install -y --no-install-recommends osmium-tool python3-shapely && rm -rf /var/lib/apt/lists/*
