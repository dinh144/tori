FROM ghcr.io/astral-sh/uv:0.13.13@sha256:b22461f453ec935bce4a4c3f81f6a0b108868936a28d19ba268187a561bb27af AS uv
# The search model of the assistant. Its revision and checksums stand in tori/vectors.py, too.
# A stage of its own: another change here never downloads it again while the build cache lives.
# The mode also applies to the folder, which the API user must be able to open.
FROM scratch AS model
ADD --chmod=755 --checksum=sha256:dd476dd0c2514e9b9be83aeb3853fac0763e0bdf4a71645407587d77c48a2d88 https://huggingface.co/intfloat/multilingual-e5-small/resolve/614241f622f53c4eeff9890bdc4f31cfecc418b3/onnx/model_qint8_avx512_vnni.onnx /embeddings/model.onnx
ADD --chmod=755 --checksum=sha256:cfc8146abe2a0488e9e2a0c56de7952f7c11ab059eca145a0a727afce0db2865 https://huggingface.co/intfloat/multilingual-e5-small/resolve/614241f622f53c4eeff9890bdc4f31cfecc418b3/sentencepiece.bpe.model /embeddings/pieces.model

FROM python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2

WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 UV_PYTHON_DOWNLOADS=never
# ImageMagick decodes uploaded product photos. The volume mounted on the photo folder takes its owner.
RUN apt-get update && apt-get install -y --no-install-recommends imagemagick \
    && rm -rf /var/lib/apt/lists/* \
    && install -d -o 10001 -g 10001 /var/lib/tori/product-photos
# Debian caps ImageMagick at 256 MiB; a 4096 x 4096 palette or grayscale PNG needs more.
RUN sed -i 's/name="memory" value="256MiB"/name="memory" value="640MiB"/' /etc/ImageMagick-6/policy.xml \
    && grep -q 'name="memory" value="640MiB"' /etc/ImageMagick-6/policy.xml
COPY pyproject.toml uv.lock ./
RUN --mount=from=uv,source=/uv,target=/bin/uv uv sync --locked --no-dev --no-install-project --compile-bytecode
COPY --from=model /embeddings embeddings
COPY alembic.ini ./
COPY data data
COPY migrations migrations
COPY tori tori
# The base image ships no bytecode and nothing can write it at run time. Without this every
# health check and restart compiles the standard library again.
RUN python -m compileall -q /usr/local/lib/python3.12 tori

USER 10001:10001
CMD ["uvicorn", "tori.main:app", "--host", "0.0.0.0", "--forwarded-allow-ips", "*", "--no-access-log"]
