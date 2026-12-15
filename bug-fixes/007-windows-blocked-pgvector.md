# 007. Windows blocked the local pgvector install

**Status:** Resolved (Docker) | **Found:** Dec 2026

## Symptom
pgvector had to be built from source for a native Windows Postgres. Windows **Smart App Control** blocked the locally built, unsigned files, so the extension couldn't load.

## Root cause
Smart App Control only allows signed or known-good binaries. A freshly compiled DLL is neither. Turning it off usually can't be undone without resetting Windows, so that wasn't a good option.

## Fix
Run the dev database in **Docker** with the official image, pinned to the same versions as the cloud free tiers:

```yaml
# docker-compose.dev.yml
services:
  db:
    image: pgvector/pgvector:0.8.7-pg17
    ports: ["127.0.0.1:5433:5432"]   # localhost only; 5433 avoids clashing with a native Postgres
```

## Result
The dev database starts with one command, matches production versions, and needs no system security changes.

## Concept
- **Containers for reproducible environments:** the same image on every machine.
- **Dev/prod parity:** pin the same versions locally as in the cloud.

## How I'd say it
"A Windows security feature blocked the locally compiled database extension. Instead of weakening system security, I containerised the database with pinned versions, which also made the setup reproducible."
