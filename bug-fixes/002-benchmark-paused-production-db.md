# 002. A benchmark paused the production database

**Status:** Resolved (process change) | **Found:** Dec 2026

## Symptom
Halfway through a benchmark, every connection to the database failed with "Your account or project has exceeded the quota". That included the **live site**.

## Root cause
- The benchmark ran on a Neon *branch*, meant to keep production safe.
- Each question downloaded ~75 MB (bug [001](001-retrieval-over-fetch.md)). About 130 questions came to **9–10 GB** of data transfer, against a free limit of 5 GB a month.
- A branch isolates the **data** but shares the project's **quota**, so production was paused as well.

## Fix
- **Process:** estimate the data transfer, compute and API calls of every test against the free-tier limits *before* running it.
- **Setup:** all development and benchmarks now run on a local Postgres + pgvector in Docker, which costs no quota.
- **Safety:** `evaluation/with_env.py` refuses to run if the env file points at the production database host.

## Result
The full baseline was rerun locally: 40 Gemini calls and **0 bytes** of cloud database traffic.

## Concept
- **Blast radius / shared limits:** isolation of data ≠ isolation of resources.
- **Guard rails:** make the dangerous action impossible by default (the env guard), rather than relying on being careful.

## How I'd say it
"A benchmark I ran on a cloud test branch used up the project's free data quota and paused production, because branches share the quota. I moved all heavy testing to a local Docker database, added a script that refuses to run against production, and now estimate the cloud cost of every test first."
