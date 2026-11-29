"""Database bootstrap, snapshot import, and local maintainer provisioning."""
import argparse
import getpass
import os
from pathlib import Path

import psycopg
from psycopg import sql
from werkzeug.security import generate_password_hash

from .atlas import import_atlas
from .ingest import import_snapshot

ROOT = Path(__file__).resolve().parents[2]


def migrate(conn):
    conn.execute("SELECT pg_advisory_xact_lock(3514, 1)")
    conn.execute("""CREATE TABLE IF NOT EXISTS schema_migration (
        version text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now()
    )""")
    paths = [ROOT / "database/001_schema.sql", *sorted((ROOT / "database/migrations").glob("*.sql"))]
    for path in paths:
        if conn.execute("SELECT 1 FROM schema_migration WHERE version = %s", (path.name,)).fetchone() is None:
            conn.execute(path.read_text())
            conn.execute("INSERT INTO schema_migration(version) VALUES (%s)", (path.name,))


def grant_app(conn, username, password):
    if not password:
        raise ValueError("APP_DB_PASSWORD is required for bootstrap")
    role = sql.Identifier(username)
    if conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (username,)).fetchone():
        conn.execute(sql.SQL("ALTER ROLE {} PASSWORD {}").format(role, sql.Literal(password)))
    else:
        conn.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(role, sql.Literal(password)))
    conn.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(role))
    conn.execute(sql.SQL("GRANT SELECT ON ALL TABLES IN SCHEMA public TO {}").format(role))
    conn.execute(sql.SQL("GRANT INSERT, UPDATE, DELETE ON gene_set, gene_set_member TO {}").format(role))
    conn.execute(sql.SQL("GRANT USAGE ON SEQUENCE gene_set_id_seq TO {}").format(role))


def put_user(conn, username, password, replace):
    if len(password) < 10:
        raise ValueError("Use a password of at least 10 characters")
    conflict = "DO UPDATE SET password_hash = excluded.password_hash" if replace else "DO NOTHING"
    conn.execute(
        f"INSERT INTO app_user(username, password_hash) VALUES (%s, %s) ON CONFLICT (username) {conflict}",
        (username, generate_password_hash(password)),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    command = parser.add_subparsers(dest="command", required=True)
    bootstrap = command.add_parser("bootstrap")
    bootstrap.add_argument("directory", type=Path, nargs="?", default=ROOT / "data")
    load = command.add_parser("import")
    load.add_argument("directory", type=Path)
    visual = command.add_parser("visual")
    visual.add_argument("directory", type=Path)
    visual.add_argument("batch_id", type=int)
    user = command.add_parser("user")
    user.add_argument("username")
    args = parser.parse_args()
    with psycopg.connect(os.environ["ADMIN_DATABASE_URL"]) as conn:
        if args.command == "bootstrap":
            migrate(conn)
            result = import_snapshot(conn, args.directory)
            print(result)
            visual = args.directory / "visual"
            if (visual / "manifest.json").is_file():
                print(import_atlas(conn, visual, result["batch_id"]))
            grant_app(conn, os.environ.get("APP_DB_USER", "kinase_web"), os.environ["APP_DB_PASSWORD"])
            if os.getenv("MAINTAINER_PASSWORD"):
                put_user(conn, os.environ.get("MAINTAINER_USER", "maintainer"), os.environ["MAINTAINER_PASSWORD"], False)
        elif args.command == "import":
            print(import_snapshot(conn, args.directory))
        elif args.command == "visual":
            print(import_atlas(conn, args.directory, args.batch_id))
        else:
            put_user(conn, args.username, getpass.getpass("维护者密码："), True)


if __name__ == "__main__":
    main()
