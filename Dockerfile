# WorkflowTrim command line in a container.
#   docker build -t workflowtrim .
#   docker run --rm -v "$PWD:/work" workflowtrim --dir .github/workflows
# The web UI (app.py) and the study scripts are not part of the image.

FROM python:3.12-slim AS build
WORKDIR /src
COPY pyproject.toml README.md LICENSE ./
COPY workflowtrim ./workflowtrim
RUN pip wheel --no-cache-dir --no-deps --wheel-dir /dist .

FROM python:3.12-slim
LABEL org.opencontainers.image.title="WorkflowTrim" \
      org.opencontainers.image.description="Detect and repair resource-waste smells in GitHub Actions workflows" \
      org.opencontainers.image.source="https://github.com/Ujjwalraj1808/workflowtrim" \
      org.opencontainers.image.licenses="MIT"
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY --from=build /dist /dist
RUN pip install --no-cache-dir /dist/*.whl && rm -rf /dist \
    && useradd --create-home --uid 10001 workflowtrim
# run as an ordinary user; mount the repository on /work
USER workflowtrim
WORKDIR /work
ENTRYPOINT ["workflowtrim"]
CMD ["--help"]
