FROM python:3.11-slim

WORKDIR /work
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir -e .

ENTRYPOINT ["rageval"]
CMD ["--help"]
