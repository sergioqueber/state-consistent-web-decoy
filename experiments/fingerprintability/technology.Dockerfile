FROM debian:bookworm-slim@sha256:8fc23199a66929a35c183c2592c022cd5a99f07fd512fc0e1b9cee4b7329fe2c
RUN apt-get update \
    && apt-get install -y --no-install-recommends nmap=7.93+dfsg1-1 whatweb=0.5.5-1 \
    && rm -rf /var/lib/apt/lists/*
ENV LC_ALL=C
