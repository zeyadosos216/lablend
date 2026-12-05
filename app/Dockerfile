# syntax=docker/dockerfile:1

# ---------- Stage 1: build — install Python dependencies into a virtualenv ----------
FROM python:3.12-slim AS build

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Copy only the dependency list first: this layer is cached and re-used
# until requirements.txt changes, so code edits rebuild in seconds.
COPY requirements.txt .
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install -r requirements.txt


# ---------- Stage 2: runtime — only the virtualenv and the app code ----------
FROM python:3.12-slim AS runtime

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Run as an unprivileged user, not root.
RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin lablend \
    && mkdir -p /data/uploads \
    && chown lablend:lablend /data/uploads

COPY --from=build /opt/venv /opt/venv
WORKDIR /srv
COPY --chown=lablend:lablend lablend ./lablend

USER lablend
EXPOSE 8000

# Healthy only when the app answers AND can reach the database.
HEALTHCHECK --interval=15s --timeout=3s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2).status == 200 else 1)"

# --no-access-log: the app logs each request itself (without query strings or tokens).
CMD ["uvicorn", "lablend.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*", "--no-access-log"]
