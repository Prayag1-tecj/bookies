# 008. Windows blocked two Python database packages

**Status:** Resolved (Phase 1) | **Found:** Dec 2026

## Symptom
In the new FastAPI environment, `import sqlalchemy` and `import psycopg` both failed:

```
ImportError: DLL load failed while importing _util_cy: An Application Control policy has blocked this file.
```

## Root cause
The same Smart App Control feature as in [007](007-windows-blocked-pgvector.md). Some Python packages ship compiled files, and Windows blocked the ones in these two releases.

## Fix
- **SQLAlchemy:** install its official pure-Python version on Windows. The compiled files are only an optional speed-up.
  ```powershell
  $env:DISABLE_SQLALCHEMY_CEXT = "1"
  venv/Scripts/python.exe -m pip install --no-binary sqlalchemy -r requirements-dev.txt
  ```
- **Postgres driver:** use `psycopg2-binary`, the driver the Django app already uses, instead of psycopg 3.

## Result
The app runs on Windows with system security left on. Linux servers still get the compiled SQLAlchemy from the same `requirements.txt`.

## Concept
- **Compiled extensions vs pure Python:** many packages include C code for speed, so they depend on the operating system.
- **Pinned dependencies:** exact versions make an environment repeatable.

## How I'd say it
"Windows security blocked compiled parts of two database packages. I kept the protection on, switched to the pure-Python build of one and a driver already proven on that machine for the other, and documented the setup."
