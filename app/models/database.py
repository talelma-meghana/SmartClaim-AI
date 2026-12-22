"""SQLite persistence helpers; connection scoped to one operation."""

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


def _database_path():
    path = Path(os.getenv("DATABASE_PATH", "data/smartclaim.db"))
    if not path.is_absolute():
        path = Path(__file__).resolve().parents[2] / path
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


@contextmanager
def connect():
    connection = sqlite3.connect(_database_path())
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        yield connection
        connection.commit()
    finally:
        connection.close()


def init_db():
    with connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS claims (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            claim_number TEXT NOT NULL UNIQUE,
            policy_number TEXT,
            claimant_name TEXT,
            incident_type TEXT,
            incident_date TEXT,
            description TEXT,
            requested_amount REAL,
            status TEXT NOT NULL DEFAULT 'pending_analysis',
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            claim_id INTEGER REFERENCES claims(id) ON DELETE CASCADE,
            filename TEXT NOT NULL,
            document_type TEXT NOT NULL,
            extracted_data TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS assessments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            claim_id INTEGER NOT NULL REFERENCES claims(id) ON DELETE CASCADE,
            result TEXT NOT NULL,
            duration_ms INTEGER,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS reviews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            claim_id INTEGER NOT NULL REFERENCES claims(id) ON DELETE CASCADE,
            decision TEXT NOT NULL CHECK(decision IN ('approved', 'rejected', 'documents_requested')),
            reviewer TEXT NOT NULL,
            note TEXT,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            claim_id INTEGER REFERENCES claims(id) ON DELETE CASCADE,
            event TEXT NOT NULL,
            details TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL
        );
        """)


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def log_event(db, claim_id, event, details=None):
    db.execute("INSERT INTO audit_logs(claim_id,event,details,created_at) VALUES(?,?,?,?)",
               (claim_id, event, json.dumps(details or {}), now()))


def create_claim(data):
    with connect() as db:
        cursor = db.execute("""INSERT INTO claims
            (claim_number,policy_number,claimant_name,incident_type,incident_date,description,requested_amount,created_at)
            VALUES(?,?,?,?,?,?,?,?)""",
            (data["claim_number"], data.get("policy_number"), data.get("claimant_name"),
             data.get("incident_type"), data.get("incident_date"), data.get("description"),
             data.get("requested_amount"), now()))
        claim_id = cursor.lastrowid
        log_event(db, claim_id, "claim_created", {"claim_number": data["claim_number"]})
        return claim_id


def get_claim(claim_id):
    with connect() as db:
        claim = db.execute("SELECT * FROM claims WHERE id=?", (claim_id,)).fetchone()
        if not claim:
            return None
        result = dict(claim)
        result["documents"] = [dict(row) | {"extracted_data": json.loads(row["extracted_data"])}
                               for row in db.execute("SELECT * FROM documents WHERE claim_id=?", (claim_id,))]
        assessment = db.execute("SELECT result, duration_ms, created_at FROM assessments WHERE claim_id=? ORDER BY id DESC LIMIT 1", (claim_id,)).fetchone()
        result["assessment"] = json.loads(assessment["result"]) if assessment else None
        result["reviews"] = [dict(row) for row in db.execute("SELECT * FROM reviews WHERE claim_id=? ORDER BY id DESC", (claim_id,))]
        result["audit"] = [dict(row) | {"details": json.loads(row["details"])}
                           for row in db.execute("SELECT * FROM audit_logs WHERE claim_id=? ORDER BY id DESC", (claim_id,))]
        return result


def list_claims():
    with connect() as db:
        return [dict(row) for row in db.execute("SELECT * FROM claims ORDER BY id DESC")]


def save_document(claim_id, filename, document_type, extracted_data):
    with connect() as db:
        cursor = db.execute("INSERT INTO documents(claim_id,filename,document_type,extracted_data,created_at) VALUES(?,?,?,?,?)",
                            (claim_id, filename, document_type, json.dumps(extracted_data), now()))
        log_event(db, claim_id, "document_uploaded", {"filename": filename, "document_type": document_type})
        return cursor.lastrowid


def save_assessment(claim_id, result, duration_ms):
    with connect() as db:
        db.execute("INSERT INTO assessments(claim_id,result,duration_ms,created_at) VALUES(?,?,?,?)",
                   (claim_id, json.dumps(result), duration_ms, now()))
        db.execute("UPDATE claims SET status='pending_review' WHERE id=?", (claim_id,))
        log_event(db, claim_id, "ai_assessment_completed", {"duration_ms": duration_ms})


def save_review(claim_id, decision, reviewer, note):
    with connect() as db:
        exists = db.execute("SELECT id FROM claims WHERE id=?", (claim_id,)).fetchone()
        if not exists:
            return False
        db.execute("INSERT INTO reviews(claim_id,decision,reviewer,note,created_at) VALUES(?,?,?,?,?)",
                   (claim_id, decision, reviewer, note, now()))
        status = "pending_documents" if decision == "documents_requested" else f"human_{decision}"
        db.execute("UPDATE claims SET status=? WHERE id=?", (status, claim_id))
        log_event(db, claim_id, "human_review", {"decision": decision, "reviewer": reviewer, "note": note})
        return True


def dashboard_metrics():
    with connect() as db:
        counts = {row["status"]: row["count"] for row in db.execute("SELECT status,COUNT(*) count FROM claims GROUP BY status")}
        total = sum(counts.values())
        return {"total_claims": total, "pending_reviews": counts.get("pending_review", 0),
                "approved": counts.get("human_approved", 0), "rejected": counts.get("human_rejected", 0),
                "documents_requested": counts.get("pending_documents", 0), "claims": list_claims()}
