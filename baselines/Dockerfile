FROM python:3.10-slim-bookworm AS base
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app
WORKDIR /app

FROM base AS wheels
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev
RUN pip wheel --no-cache-dir -w /wheels pylibinjection==0.2.4

FROM base AS tanner
COPY --from=wheels /wheels /wheels
RUN pip install --no-cache-dir /wheels/*.whl aioredis==2.0.1 aiomysql==0.2.0 \
    aiodocker==0.24.0 aiohttp==3.12.15 mimesis==2.1.0 geoip2==4.8.1 \
    pymongo==4.10.1 PyYAML==6.0.2
COPY --from=upstream /tanner /app/tanner
COPY --from=upstream /bin/tanner /app/start-tanner
RUN mkdir -p /opt/tanner && ln -s /app/tanner/data /opt/tanner/data && ln -s /app/tanner/data /opt/tanner/db
COPY baselines/tanner.yaml .
RUN install -d -o nobody /events
USER nobody
CMD ["python", "start-tanner", "--config", "tanner.yaml"]

FROM base AS frontend
COPY requirements.lock .
RUN pip install --no-cache-dir --no-deps -r requirements.lock && pip check
ENTRYPOINT ["python", "-m", "lab.supervisor"]

FROM frontend AS pages
COPY lab lab
COPY baselines/render.py .
RUN python render.py

FROM frontend AS control
RUN pip install --no-cache-dir aiohttp==3.12.15
COPY lab lab
CMD []

FROM frontend AS snare
RUN pip install --no-cache-dir aiohttp==3.12.15 aiohttp-jinja2==1.5.1 \
    beautifulsoup4==4.12.3 cssutils==2.11.1 GitPython==3.1.45
ENV GIT_PYTHON_REFRESH=quiet
COPY --from=upstream /snare /app/snare
COPY --from=upstream /bin/snare /app/start-snare
COPY --from=pages /pages /pages
COPY lab/supervisor.py lab/supervisor.py
USER nobody
CMD ["python", "start-snare", "--path", "/tmp", "--page-dir", "/pages", "--tanner", "tanner", "--port", "8000", "--host-ip", "0.0.0.0", "--no-dorks", "true", "--auto-update", "false"]

FROM snare AS extended-snare
COPY --from=pages /edition-2 /app/edition-2

FROM frontend AS opencanary
RUN pip install --no-cache-dir twisted==25.5.0 passlib==1.7.4 \
    requests==2.32.5 simplejson==3.20.1 hpfeeds==3.0.0
COPY --from=upstream /opencanary /app/opencanary
COPY --from=pages /pages /pages
COPY baselines/opencanary.conf baselines/canary.py ./
COPY lab/supervisor.py lab/supervisor.py
USER nobody
CMD ["python", "canary.py"]
