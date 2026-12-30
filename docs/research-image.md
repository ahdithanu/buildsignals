# Offline research image

`Dockerfile.research` packages the existing cutoff-safe replay CLI independently
of the API server. Its default command is help; it has no HTTP healthcheck.
The image contains the application imports and migrations needed by replay,
14 replay modules, two synthetic public-records fixtures, three versioned
threshold/protocol files, and two import helpers. Historical NYC/Mecklenburg
samples, local corpora, credentials, tests and qualification receipts are not
copied into the runtime. The helpers' capture and preflight entrypoints are not
invoked by the image build or default command.

Build and run from the repository root:

```sh
docker build --platform linux/amd64 -f Dockerfile.research -t buildsignals-research .
docker run --rm --network none --read-only buildsignals-research
# Replay writes JSON outputs only to the explicitly mounted output directory.
mkdir -p research-output
chmod 0777 research-output
docker run --rm --network none --read-only \
  --mount type=bind,src="$PWD/research-output",dst=/output \
  buildsignals-research --out /output
```

The output directory must be writable by UID 10001. Use a dedicated empty local
directory; outputs may contain the records supplied as input. The checked-in
default fixture is synthetic and replay uses in-memory SQLite. No production
connection, source capture, database migration or ingestion is part of these
commands. The CLI is the existing generic replay entrypoint; packaging the
version-two outcome library does not make this CLI a complete version-two
research workflow or establish predictive validity.

`requirements-research.txt` defines direct runtime dependencies and
`requirements-research-constraints.txt` pins the complete 52-distribution closure.
Relative to the API profile, the two explicit changes are managed
`psycopg2==2.9.13` in place of `psycopg2-binary==2.9.13` and
`cryptography==51.0.1` in place of `cryptography==50.0.2`. SQLAlchemy stays at
2.1.2. The psycopg2 source archive is checksummed before a local wheel is built;
all other dependencies require binary wheels. libpq is distribution-managed.
Build tools stay in a separate stage; runtime pip, setuptools, wheel and
ensurepip are removed. The runtime keeps package metadata for inventory checks.
The image runs as UID 10001.

The product-owned runtime verifier can be invoked without changing the default
entrypoint:

```sh
docker run --rm --network none --read-only --entrypoint python \
  buildsignals-research scripts/verify_research_image.py
```

The original `Dockerfile` and `requirements.txt` remain unchanged. This dedicated
recipe does not clear the prior default API image release hold, frontend
advisories, production identity, registry provenance, native vendor provenance,
source rights/completeness, real-property accuracy or customer acceptance.
A build alone is not evidence of a clean scan: retain exact image/source hashes,
scanner database dates, scan results and executed tests for each qualification.
No release, publication, merge or deployment authority follows from this recipe.
