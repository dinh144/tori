FROM debian:trixie-slim AS build
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates git g++ make libsqlite3-dev zlib1g-dev
RUN git clone --depth 1 --branch 2.79.0 https://github.com/felt/tippecanoe.git /src && cd /src && git rev-parse HEAD && make -j4 && make install
FROM debian:trixie-slim
RUN apt-get update && apt-get install -y --no-install-recommends libsqlite3-0 zlib1g libstdc++6 && rm -rf /var/lib/apt/lists/*
COPY --from=build /usr/local/bin/ /usr/local/bin/
