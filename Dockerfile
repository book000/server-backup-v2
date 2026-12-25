FROM python:3-slim AS base

# hadolint ignore=DL3008
RUN apt-get update && \
  apt-get upgrade -y && \
  apt-get install --no-install-recommends -y default-mysql-client expect bash rsync ssh && \
  apt-get clean && \
  rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY src src
COPY entrypoint.sh .
RUN chmod +x /app/entrypoint.sh

ENTRYPOINT [ "/app/entrypoint.sh" ]

# Runs the test suite; the final stage copies the marker so that every build executes it.
FROM base AS test
COPY requirements-dev.txt .
RUN pip install --no-cache-dir -r requirements-dev.txt
COPY tests tests
RUN REQUIRE_ALL_TOOLS=1 coverage run --source=src -m unittest discover -s tests -v \
  && coverage report -m \
  && touch /tmp/tests-passed

FROM base
COPY --from=test /tmp/tests-passed /tmp/tests-passed
