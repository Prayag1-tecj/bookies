"""Black-box HTTP benchmark for the Bookies API: works on any backend with the same API.

It measures what a user experiences: server start-up until the first response,
upload time per file format, and question → answer latency. It only uses the
public API (register/login/upload/sessions/ask/delete), so the same script runs
against Django now and FastAPI later.

Credentials come from BENCH_USERNAME / BENCH_PASSWORD (put them in the dev env
file and run through with_env.py). Use only against a dev database.

    python evaluation/with_env.py --env backend/.env.dev --guard-against backend/.env -- \
      backend/venv/Scripts/python.exe evaluation/benchmark_http.py --label django \
      --server-cmd "venv/Scripts/python.exe manage.py runserver 8010 --noreload" --server-cwd backend \
      --base-url http://127.0.0.1:8010 --files evaluation/fixtures/*.{pdf,txt,docx,epub} \
      --qa-file evaluation/fixtures/book.pdf --dataset evaluation/questions.json --questions 10
"""
import argparse
import json
import os
import platform
import shlex
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

FRONTEND_TIMEOUT_MS = 30000  # axios timeout in frontend/src/services/api.ts (ask requests)
DAILY_QUESTION_LIMIT = 50


def peak_memory_mb(pid):
    """Largest peak working set in the server's process tree (Windows only).

    A venv's python.exe on Windows is a small launcher that starts the real
    interpreter as a child, so the whole tree is checked, not just `pid`.
    """
    if sys.platform != "win32" or pid is None:
        return None
    query = ("Get-CimInstance Win32_Process | Select-Object ProcessId,ParentProcessId,PeakWorkingSetSize"
             " | ConvertTo-Json -Compress")
    try:
        output = subprocess.run(["powershell", "-NoProfile", "-Command", query],
                                capture_output=True, text=True, timeout=60).stdout
        processes = json.loads(output)
    except (subprocess.SubprocessError, json.JSONDecodeError):
        return None
    children = {}
    for proc in processes:
        children.setdefault(proc["ParentProcessId"], []).append(proc)
    peak_kb, stack = 0, [pid]
    by_id = {proc["ProcessId"]: proc for proc in processes}
    while stack:
        current = stack.pop()
        if current in by_id:
            peak_kb = max(peak_kb, by_id[current]["PeakWorkingSetSize"] or 0)
        stack.extend(child["ProcessId"] for child in children.get(current, []))
    return round(peak_kb / 1024, 1) if peak_kb else None


def percentile(values, p):
    values = sorted(values)
    if not values:
        return None
    index = (len(values) - 1) * p
    low, high = int(index), min(int(index) + 1, len(values) - 1)
    return round(values[low] + (values[high] - values[low]) * (index - low), 1)


def stats(values):
    if not values:
        return None
    return {"n": len(values), "median": round(statistics.median(values), 1), "p95": percentile(values, 0.95),
            "min": round(min(values), 1), "max": round(max(values), 1)}


class Client:
    def __init__(self, base_url):
        self.base_url = base_url.rstrip("/")
        self.session = requests.Session()

    def call(self, method, path, **kwargs):
        kwargs.setdefault("timeout", 900)
        start = time.perf_counter()
        response = self.session.request(method, self.base_url + path, **kwargs)
        elapsed = (time.perf_counter() - start) * 1000
        if response.status_code == 401 and getattr(self, "credentials", None) and "/auth/" not in path:
            self.login(*self.credentials)  # access token expired during a long run: log in and retry once
            for value in kwargs.get("files", {}).values():
                value[1].seek(0)
            start = time.perf_counter()
            response = self.session.request(method, self.base_url + path, **kwargs)
            elapsed = (time.perf_counter() - start) * 1000
        return response, elapsed

    def login(self, username, password):
        self.credentials = (username, password)
        self.call("POST", "/api/auth/register/",
                  json={"username": username, "email": f"{username}@example.invalid", "password": password})
        response, _ = self.call("POST", "/api/auth/login/", json={"username": username, "password": password})
        response.raise_for_status()
        self.session.headers["Authorization"] = f"Bearer {response.json()['access']}"

    def delete_all_books(self):
        response, _ = self.call("GET", "/api/books/")
        response.raise_for_status()
        for book in response.json():
            self.call("DELETE", f"/api/books/{book['id']}/delete/")

    def upload(self, path):
        with open(path, "rb") as handle:
            response, ms = self.call("POST", "/api/books/upload/", files={"file": (path.name, handle)},
                                     data={"title": f"bench-{path.stem}"})
        # FastAPI answers before the book is processed, Django after. Time both until it is ready.
        start, book = time.perf_counter(), response
        while book.ok and book.json()["status"] == "PROCESSING":
            time.sleep(0.1)
            book, _ = self.call("GET", f"/api/books/{response.json()['id']}/")
        if book.ok and book.json()["status"] == "FAILED":
            raise RuntimeError(f"{path.name}: {book.json()['error']}")
        return response, ms + (time.perf_counter() - start) * 1000


    def ask(self, session_id, question, stream):
        """Returns (problem or None, answer, ms to the first words, ms to the complete answer, restarts)."""
        body = {"session_id": session_id, "question": question}
        if not stream:
            response, ms = self.call("POST", "/api/chat/ask/", json=body)
            if response.status_code != 200:
                return f"{response.status_code}: {response.text[:300]}", "", None, ms, 0
            return None, response.json().get("answer", ""), None, ms, 0

        start = time.perf_counter()
        answer, first_ms, restarts, problem = "", None, 0, "the stream ended without a done event"
        with self.session.post(self.base_url + "/api/chat/ask/stream/", json=body, stream=True, timeout=900) as response:
            if response.status_code != 200:
                problem = f"{response.status_code}: {response.text[:300]}"
            else:
                # chunk_size=1: otherwise requests waits for 512 bytes before it passes anything on.
                for line in response.iter_lines(chunk_size=1):
                    if not line.startswith(b"data: "):
                        continue
                    event = json.loads(line[6:])
                    if event.get("text"):
                        first_ms = first_ms or (time.perf_counter() - start) * 1000
                        answer += event["text"]
                    elif event.get("restart"):
                        answer, restarts = "", restarts + 1
                    elif "error" in event:
                        problem = event["error"]
                    elif event.get("done"):
                        problem = None
        return problem, answer, first_ms, (time.perf_counter() - start) * 1000, restarts


def start_server(command, cwd, base_url, timeout_s, log_path):
    parts = shlex.split(command, posix=False)
    if (Path(cwd) / parts[0]).exists():  # Windows resolves relative executables from our cwd, not `cwd`
        parts[0] = str((Path(cwd) / parts[0]).resolve())
    start = time.perf_counter()
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with open(log_path, "wb") as log:  # the only place that says why a question failed
        process = subprocess.Popen(parts, cwd=cwd, stdout=log, stderr=subprocess.STDOUT)
    deadline = start + timeout_s
    while time.perf_counter() < deadline:
        if process.poll() is not None:
            sys.exit(f"server exited early with code {process.returncode}")
        try:
            if requests.get(base_url.rstrip("/") + "/api/health/", timeout=5).ok:
                return process, (time.perf_counter() - start) * 1000
        except requests.RequestException:
            pass
        time.sleep(0.25)
    process.terminate()
    sys.exit("server did not become healthy in time")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", required=True, help="e.g. django or fastapi")
    parser.add_argument("--base-url", default="http://127.0.0.1:8010")
    parser.add_argument("--server-cmd", help="start this server and measure start-up + memory")
    parser.add_argument("--server-cwd", default=".")
    parser.add_argument("--files", nargs="*", default=[], help="files for the upload benchmark")
    parser.add_argument("--upload-runs", type=int, default=3)
    parser.add_argument("--qa-file", help="book to upload once and ask questions about")
    parser.add_argument("--dataset", default="evaluation/questions.json")
    parser.add_argument("--questions", type=int, default=10, help="first N questions of the dataset")
    parser.add_argument("--runs", type=int, default=3, help="measured question rounds")
    parser.add_argument("--warmup", type=int, default=1, help="warm-up rounds (also used for upload)")
    parser.add_argument("--stream", action="store_true",
                        help="ask through /ask/stream/ and also time the first words (FastAPI only)")
    parser.add_argument("--delay", type=float, default=6.0, help="pause between asks (Gemini free-tier RPM)")
    parser.add_argument("--output", help="defaults to evaluation/results/http-<label>.json")
    args = parser.parse_args()

    username, password = os.environ.get("BENCH_USERNAME"), os.environ.get("BENCH_PASSWORD")
    if not username or not password:
        sys.exit("Set BENCH_USERNAME and BENCH_PASSWORD (run through with_env.py with the dev env file).")

    questions = []
    if args.qa_file:
        dataset = json.loads(Path(args.dataset).read_text(encoding="utf-8"))
        questions = [item for item in dataset if item.get("question")][: args.questions]
        total_asks = len(questions) * (args.warmup + args.runs)
        if total_asks > DAILY_QUESTION_LIMIT:
            sys.exit(f"{total_asks} asks would exceed the {DAILY_QUESTION_LIMIT}/day limit; lower --questions or --runs")

    output = Path(args.output or f"evaluation/results/http-{args.label}.json")
    process, startup_ms = None, None
    if args.server_cmd:
        process, startup_ms = start_server(args.server_cmd, args.server_cwd, args.base_url, 600,
                                           output.with_suffix(".server.log"))
        print(f"server healthy after {startup_ms:.0f} ms (start-up incl. first request)", flush=True)

    client = Client(args.base_url)
    uploads, asks, errors = [], [], []
    try:
        client.login(username, password)
        client.delete_all_books()

        for name in args.files:
            path = Path(name)
            for run in range(args.warmup + args.upload_runs):
                kind = "warmup" if run < args.warmup else "measured"
                response, ms = client.upload(path)
                ok = response.status_code == 201
                uploads.append({"file": path.name, "file_type": path.suffix[1:].upper(), "run": run + 1,
                                "kind": kind, "status_code": response.status_code, "ms": round(ms, 1)})
                print(f"upload {path.name} run {run + 1} ({kind}): {ms:.0f} ms [{response.status_code}]", flush=True)
                if ok:
                    client.call("DELETE", f"/api/books/{response.json()['id']}/delete/")
                else:
                    errors.append({"step": "upload", "file": path.name, "status": response.status_code,
                                   "body": response.text[:300]})

        if args.qa_file:
            response, qa_upload_ms = client.upload(Path(args.qa_file))
            response.raise_for_status()
            book_id = response.json()["id"]
            response, _ = client.call("POST", "/api/chat/sessions/create/", json={"book_id": book_id})
            response.raise_for_status()
            session_id = response.json()["id"]

            for run in range(args.warmup + args.runs):
                kind = "warmup" if run < args.warmup else "measured"
                for index, item in enumerate(questions):
                    problem, answer, first_ms, ms, restarts = client.ask(session_id, item["question"], args.stream)
                    ok = problem is None
                    asks.append({"case_id": item.get("id"), "run": run + 1, "kind": kind,
                                 "first_ask_of_server": run == 0 and index == 0,
                                 "ok": ok, "ms": round(ms, 1),
                                 "first_words_ms": round(first_ms, 1) if first_ms else None,
                                 "restarts": restarts, "answer_chars": len(answer)})
                    first = f", first words {first_ms:.0f} ms" if first_ms else ""
                    print(f"ask {item.get('id')} run {run + 1} ({kind}): {ms:.0f} ms{first} "
                          f"[{'ok' if ok else problem}]", flush=True)
                    if not ok:
                        errors.append({"step": "ask", "case_id": item.get("id"), "problem": problem})
                    time.sleep(args.delay)

            client.call("DELETE", f"/api/books/{book_id}/delete/")
    finally:
        memory = peak_memory_mb(process.pid) if process else None
        if process:
            process.terminate()
            process.wait(timeout=30)

    measured_uploads = {}
    for row in uploads:
        if row["kind"] == "measured" and row["status_code"] == 201:
            measured_uploads.setdefault(row["file"], []).append(row["ms"])
    measured_asks = [r["ms"] for r in asks if r["kind"] == "measured" and r["ok"]]
    first_words = [r["first_words_ms"] for r in asks if r["kind"] == "measured" and r["ok"] and r["first_words_ms"]]
    all_ok_asks = [r for r in asks if r["ok"]]

    summary = {
        "server_startup_to_first_response_ms": round(startup_ms, 1) if startup_ms else None,
        "server_peak_memory_mb": memory,
        "upload_ms_by_file": {name: stats(values) for name, values in measured_uploads.items()},
        "ask_ms": stats(measured_asks),
        "first_words_ms": stats(first_words),
        "first_ask_ms": next((r["ms"] for r in asks if r["first_ask_of_server"]), None),
        "ask_success_rate": round(len(all_ok_asks) / len(asks), 3) if asks else None,
        "asks_over_frontend_timeout": (sum(1 for r in all_ok_asks if r["ms"] > FRONTEND_TIMEOUT_MS)
                                       if asks else None),
        "answers_restarted": sum(1 for r in asks if r["restarts"]) if args.stream else None,
        "asks_total": len(asks),
        "errors": len(errors),
    }
    result = {
        "benchmark": "bookies-http",
        "label": args.label,
        "run_date": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git_commit": subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True,
                                     text=True).stdout.strip() or None,
        "python": platform.python_version(),
        "machine": platform.platform(),
        "settings": {k: v for k, v in vars(args).items() if k not in ("output",)},
        "notes": [
            "Times are wall-clock per HTTP request, measured by the client on the same machine as the server.",
            f"asks_over_frontend_timeout counts answers slower than the frontend's {FRONTEND_TIMEOUT_MS} ms "
            "axios timeout: in the real UI those would show an error.",
            "Peak memory is the Windows peak working set of the server process.",
        ],
        "summary": summary,
        "uploads": uploads,
        "asks": asks,
        "errors": errors,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"\nSaved {output}")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
