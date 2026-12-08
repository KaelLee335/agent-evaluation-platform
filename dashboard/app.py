"""Dependency-free local dashboard over saved evaluation JSONL runs."""
import html
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"


def load_runs():
    runs = []
    for path in sorted(REPORTS.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        except (OSError, json.JSONDecodeError):
            continue
        if rows and all(isinstance(row, dict) and ("task_id" in row or "case_id" in row) for row in rows):
            runs.append({"file": path.name, "rows": rows})
    return runs


def page():
    return (Path(__file__).parent / "index.html").read_text(encoding="utf-8")


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = (json.dumps(load_runs(), ensure_ascii=False) if self.path == "/api/runs" else page()).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8" if self.path == "/api/runs" else "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", 8501), Handler)
    print("Dashboard: http://127.0.0.1:8501")
    server.serve_forever()
