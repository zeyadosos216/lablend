# LabLend MCP server: Streamable HTTP at /mcp, behind Caddy on EC2.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN useradd --uid 10002 --create-home lablend
WORKDIR /srv
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY --chown=lablend:lablend server.py .
USER lablend
EXPOSE 8001
HEALTHCHECK --interval=15s --timeout=3s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8001/healthz', timeout=2).status == 200 else 1)"
CMD ["python", "server.py"]
