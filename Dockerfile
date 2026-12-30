FROM python:3.12-slim AS builder
WORKDIR /app
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/
COPY pyproject.toml README.md ./
COPY src ./src
RUN uv pip install --system --no-cache .

FROM python:3.12-slim
RUN useradd -r -u 10001 mcpuser
WORKDIR /app
COPY --from=builder /usr/local/lib/python3.12/site-packages /usr/local/lib/python3.12/site-packages
COPY --from=builder /usr/local/bin/k8s-mcp-sre /usr/local/bin/k8s-mcp-sre
USER mcpuser
ENV K8S_MCP_READ_ONLY=true
ENV K8S_MCP_TRANSPORT=http
ENV K8S_MCP_HOST=0.0.0.0
ENV K8S_MCP_PORT=8000
EXPOSE 8000
ENTRYPOINT ["k8s-mcp-sre"]
