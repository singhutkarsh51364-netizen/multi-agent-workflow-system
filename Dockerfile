FROM python:3.13-slim

WORKDIR /app
# The cache folder must exist with the right owner before Docker mounts a volume over it.
RUN useradd --create-home agentflow \
    && mkdir -p data /home/agentflow/.cache \
    && chown agentflow data /home/agentflow/.cache

COPY pyproject.toml README.md ./
COPY agentflow ./agentflow
RUN pip install --no-cache-dir -e .

USER agentflow
EXPOSE 8000
CMD ["agentflow", "serve", "--host", "0.0.0.0"]
