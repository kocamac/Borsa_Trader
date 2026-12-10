# Borsa MCP imaji: upstream Dockerfile'in surum sabitlemeli hali.
# Sabitlemeler upstream uv.lock'tan; sabitsiz kurulum uyumsuz yeni mcp SDK'si ceker
# ("UnionType has no attribute model_rebuild"). Baglam: ./borsa-mcp
FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y gcc g++ && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml README.md requirements.txt ./
COPY *.py ./
COPY providers/ ./providers/
COPY models/ ./models/
COPY --from=dockerdir vendor/tradingview_screener-3.2.1.tar /tmp/
COPY --from=dockerdir borsa-mcp.constraints.txt /tmp/constraints.txt
RUN tar -xf /tmp/tradingview_screener-3.2.1.tar -C /usr/local/lib/python3.12/site-packages && rm /tmp/tradingview_screener-3.2.1.tar
RUN pip install --no-cache-dir "fastmcp==2.14.4" "mcp==1.26.0" "pydantic==2.12.5" "starlette==0.52.1" -c /tmp/constraints.txt -r requirements.txt
RUN pip install --no-cache-dir "uvicorn[standard]==0.40.0"
RUN pip install --no-cache-dir --no-deps -e .
EXPOSE 8000
ENV PYTHONUNBUFFERED=1 CONTAINER_ENV=1 PYTHONPATH=/app
CMD uvicorn app:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'
