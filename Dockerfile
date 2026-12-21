# syntax=docker/dockerfile:1

# --- rtldavis receiver (Go), built from the amaroq74 fork at a pinned commit ---
# The fork has no go.mod; rtldavis/go.mod + go.sum (in this repo) make the build
# use the fork's own protocol/crc/dsp packages and pin gortlsdr by checksum.
FROM golang:1.27-trixie AS build-go
ARG RTLDAVIS_REF=4d94c69f53d8abf33d51df4a1c11de8f77d39c12
RUN apt-get update \
 && apt-get install -y --no-install-recommends librtlsdr-dev \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /src
RUN git clone https://github.com/amaroq74/rtldavis.git . \
 && git checkout "${RTLDAVIS_REF}" \
 && rm -rf vendor .gitmodules
COPY rtldavis/go.mod rtldavis/go.sum ./
RUN go build -mod=readonly -trimpath -o /out/rtldavis . \
 && go list -m all

# --- Python wheel ---
FROM python:3.14-slim-trixie AS build-py
WORKDIR /src
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip wheel --no-cache-dir --no-deps -w /wheels .

# --- runtime ---
FROM python:3.14-slim-trixie
LABEL org.opencontainers.image.source="https://github.com/amaroq74/rtldavis-mqtt" \
      org.opencontainers.image.description="Davis weather station (ISS) SDR receiver -> MQTT" \
      org.opencontainers.image.licenses="GPL-3.0-only"
RUN apt-get update \
 && apt-get install -y --no-install-recommends librtlsdr0 \
 && rm -rf /var/lib/apt/lists/*
COPY --from=build-go /out/rtldavis /usr/local/bin/rtldavis
COPY --from=build-py /wheels /wheels
RUN pip install --no-cache-dir /wheels/*.whl && rm -rf /wheels \
 && useradd --system --uid 1000 --no-create-home rtldavis
USER rtldavis
WORKDIR /tmp
ENV PYTHONUNBUFFERED=1
ENTRYPOINT ["rtldavis-mqtt"]
