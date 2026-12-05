"""Small local run store; each run is committed atomically per result row."""
import json
import sqlite3
from pathlib import Path


class RunStore:
    def __init__(self, path: str | Path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS runs (
                trace_id TEXT PRIMARY KEY, task_id TEXT NOT NULL, agent TEXT NOT NULL,
                agent_version TEXT NOT NULL, payload TEXT NOT NULL,
                task_success INTEGER NOT NULL, failure_taxonomy TEXT,
                human_failure_taxonomy TEXT, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )""")

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        return db

    def save(self, row: dict) -> None:
        with self._connect() as db:
            db.execute("""INSERT OR REPLACE INTO runs
                (trace_id,task_id,agent,agent_version,payload,task_success,failure_taxonomy)
                VALUES (?,?,?,?,?,?,?)""", (
                row["trace_id"], row["task_id"], row["agent"], row["agent_version"],
                json.dumps(row, ensure_ascii=False), int(row["scores"]["task_success"]),
                row["scores"].get("failure_taxonomy"),
            ))

    def get(self, trace_id: str) -> dict:
        with self._connect() as db:
            row = db.execute("SELECT payload FROM runs WHERE trace_id=?", (trace_id,)).fetchone()
        if row is None:
            raise KeyError(f"Unknown trace_id: {trace_id}")
        return json.loads(row["payload"])

    def list_runs(self, limit: int = 100) -> list[dict]:
        with self._connect() as db:
            rows = db.execute("SELECT payload FROM runs ORDER BY created_at DESC,rowid DESC LIMIT ?",
                              (max(1, min(limit, 1000)),)).fetchall()
        return [json.loads(row["payload"]) for row in rows]

    def annotate_failure(self, trace_id: str, taxonomy: str) -> None:
        allowed = {"planning", "tool_selection", "argument", "retrieval", "state",
                   "context", "execution", "recovery", "business_rule", "other"}
        if taxonomy not in allowed:
            raise ValueError(f"taxonomy must be one of: {', '.join(sorted(allowed))}")
        with self._connect() as db:
            record = db.execute("SELECT payload FROM runs WHERE trace_id=?", (trace_id,)).fetchone()
            if record is None:
                raise KeyError(f"Unknown trace_id: {trace_id}")
            payload = json.loads(record["payload"])
            payload["human_failure_taxonomy"] = taxonomy
            db.execute("UPDATE runs SET human_failure_taxonomy=?,payload=? WHERE trace_id=?",
                       (taxonomy, json.dumps(payload, ensure_ascii=False), trace_id))
