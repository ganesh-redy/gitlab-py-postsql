"""
Flask backend that receives username/age/email from the frontend
and inserts them into a PostgreSQL database on GCP Cloud SQL.

Two ways to connect (controlled by env vars, see .env.example):
  1. Cloud SQL Python Connector (recommended on GCP — Cloud Run, GCE, GKE,
     or even locally with a service account key). Uses INSTANCE_CONNECTION_NAME.
  2. Plain psycopg2 connection via host/port (e.g. when using the
     Cloud SQL Auth Proxy locally, or a public IP + authorized network).

Run locally:
    pip install -r requirements.txt
    export FLASK_DEBUG=1
    python app.py
"""

import os
import logging

from flask import Flask, request, jsonify
from flask_cors import CORS
import psycopg2
from psycopg2 import errors as pg_errors
from psycopg2.pool import SimpleConnectionPool

# NOTE on drivers:
# - Direct-host mode (DB_HOST/DB_PORT) uses psycopg2, raising psycopg2.errors.UniqueViolation
#   on duplicate emails.
# - Cloud SQL Connector mode uses the pg8000 driver under the hood, which raises a
#   different exception type for unique violations. We normalize both below in
#   `is_unique_violation()` so the rest of the code doesn't need to care which mode is active.


def is_unique_violation(exc: Exception) -> bool:
    """True if exc represents a UNIQUE constraint violation, for either driver."""
    if isinstance(exc, pg_errors.UniqueViolation):
        return True
    # pg8000 raises generic exceptions with the Postgres error info in args;
    # SQLSTATE 23505 = unique_violation.
    text = str(exc)
    return "23505" in text or "unique" in text.lower()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = Flask(__name__)
CORS(app)  # Allow the separately-hosted frontend to call this API.

# ---------------------------------------------------------------------------
# Configuration (all via environment variables — never hardcode secrets)
# ---------------------------------------------------------------------------
DB_USER = os.environ.get("DB_USER", "postgres")
DB_PASS = os.environ.get("DB_PASS")
DB_NAME = os.environ.get("DB_NAME", "appdb")

# Option 1: Cloud SQL Connector (set this to use it)
INSTANCE_CONNECTION_NAME = os.environ.get("INSTANCE_CONNECTION_NAME")  # e.g. "project:region:instance"

# Option 2: Direct host connection (Cloud SQL Auth Proxy or public IP)
DB_HOST = os.environ.get("DB_HOST", "127.0.0.1")
DB_PORT = os.environ.get("DB_PORT", "5432")

_pool = None  # psycopg2 pool, used only in the direct-host mode
_connector = None  # Cloud SQL Connector instance, used only in connector mode


def _get_direct_pool() -> SimpleConnectionPool:
    """Lazily create a psycopg2 connection pool for host/port connections."""
    global _pool
    if _pool is None:
        _pool = SimpleConnectionPool(
            minconn=1,
            maxconn=5,
            user=DB_USER,
            password=DB_PASS,
            dbname=DB_NAME,
            host=DB_HOST,
            port=DB_PORT,
        )
        logger.info("Created psycopg2 connection pool to %s:%s", DB_HOST, DB_PORT)
    return _pool


def _get_connector_conn():
    """Create a new connection using the Cloud SQL Python Connector."""
    global _connector
    from google.cloud.sql.connector import Connector

    if _connector is None:
        _connector = Connector()

    conn = _connector.connect(
        INSTANCE_CONNECTION_NAME,
        "pg8000",  # driver
        user=DB_USER,
        password=DB_PASS,
        db=DB_NAME,
    )
    return conn


def get_connection():
    """
    Returns a live DB connection using whichever mode is configured.
    - If INSTANCE_CONNECTION_NAME is set -> Cloud SQL Connector (pg8000 driver)
    - Otherwise -> plain psycopg2 over DB_HOST/DB_PORT
    """
    if INSTANCE_CONNECTION_NAME:
        return _get_connector_conn(), "connector"
    return _get_direct_pool().getconn(), "pool"


def release_connection(conn, mode):
    if mode == "pool":
        _get_direct_pool().putconn(conn)
    else:
        conn.close()


def init_db():
    """Create the users table if it doesn't exist. Call once at startup."""
    conn, mode = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id SERIAL PRIMARY KEY,
                username VARCHAR(50) NOT NULL,
                age INTEGER NOT NULL CHECK (age > 0 AND age <= 120),
                email VARCHAR(255) NOT NULL UNIQUE,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            """
        )
        conn.commit()
        cur.close()
        logger.info("Database initialized (users table ready).")
    finally:
        release_connection(conn, mode)


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@app.route("/api/health", methods=["GET"])
def health():
    return jsonify({"status": "ok"}), 200


@app.route("/api/users", methods=["POST"])
def create_user():
    data = request.get_json(silent=True)
    if not data:
        return jsonify({"error": "Invalid or missing JSON body."}), 400

    username = (data.get("username") or "").strip()
    email = (data.get("email") or "").strip().lower()
    age = data.get("age")

    # --- Server-side validation (never trust the frontend alone) ---
    if not username or len(username) < 3 or len(username) > 50:
        return jsonify({"error": "Username must be 3-50 characters."}), 400

    if not isinstance(age, int) or isinstance(age, bool) or age < 1 or age > 120:
        return jsonify({"error": "Age must be an integer between 1 and 120."}), 400

    if not email or "@" not in email or "." not in email.split("@")[-1]:
        return jsonify({"error": "A valid email is required."}), 400

    conn, mode = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO users (username, age, email)
            VALUES (%s, %s, %s)
            RETURNING id, created_at;
            """,
            (username, age, email),
        )
        new_id, created_at = cur.fetchone()
        conn.commit()
        cur.close()

        return (
            jsonify(
                {
                    "id": new_id,
                    "username": username,
                    "age": age,
                    "email": email,
                    "created_at": created_at.isoformat(),
                }
            ),
            201,
        )

    except Exception as exc:
        conn.rollback()
        if is_unique_violation(exc):
            return jsonify({"error": "This email is already registered."}), 409
        logger.exception("Failed to insert user")
        return jsonify({"error": "Internal server error."}), 500

    finally:
        release_connection(conn, mode)


@app.route("/api/users", methods=["GET"])
def list_users():
    """Optional helper endpoint to verify data landed in the DB."""
    conn, mode = get_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT id, username, age, email, created_at FROM users ORDER BY id DESC;")
        rows = cur.fetchall()
        cur.close()
        users = [
            {
                "id": r[0],
                "username": r[1],
                "age": r[2],
                "email": r[3],
                "created_at": r[4].isoformat(),
            }
            for r in rows
        ]
        return jsonify(users), 200
    finally:
        release_connection(conn, mode)


if __name__ == "__main__":
    init_db()
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=bool(os.environ.get("FLASK_DEBUG")))
