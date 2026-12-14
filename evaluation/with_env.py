"""Run a command with variables from an env file, refusing to touch production.

Example (from the repo root):
    python evaluation/with_env.py --env backend/.env.dev --guard-against backend/.env -- \
        backend/venv/Scripts/python.exe evaluation/benchmark_http.py ...

Values from --env override the current environment, so a backend that later
calls load_dotenv(".env") (which never overrides) still uses the dev database.
With --guard-against, the command is refused if both files point DATABASE_URL
at the same database host. Values are never printed.
"""
import argparse
import os
import subprocess
import sys
from urllib.parse import urlparse


def read_env_file(path):
    values = {}
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--env", required=True, help="env file whose values are applied")
    parser.add_argument("--guard-against", help="env file of the database that must NOT be used (production)")
    parser.add_argument("command", nargs=argparse.REMAINDER, help="command to run, after --")
    args = parser.parse_args()

    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        parser.error("no command given (put it after --)")

    values = read_env_file(args.env)
    database_url = values.get("DATABASE_URL", "")
    if not database_url:
        sys.exit(f"with_env: {args.env} has no DATABASE_URL")

    if args.guard_against:
        protected = read_env_file(args.guard_against).get("DATABASE_URL", "")
        if protected and urlparse(protected).hostname == urlparse(database_url).hostname:
            sys.exit("with_env: refusing to run, --env points at the protected database host")

    # Windows CreateProcess does not resolve relative paths like "backend/venv/...".
    if os.path.exists(command[0]):
        command[0] = os.path.abspath(command[0])

    env = os.environ.copy()
    env.update(values)
    print(f"with_env: using {args.env} (database host differs from guard: {bool(args.guard_against)})", flush=True)
    sys.exit(subprocess.run(command, env=env).returncode)


if __name__ == "__main__":
    main()
