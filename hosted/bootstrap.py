"""Explicit schema provisioning and bounded shape verification.

Provisioners run: python -m hosted.bootstrap
Runtime containers use SCHEMA_MODE=verify and never create or alter tables.
"""
import argparse
import os
import re

from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError

from hosted.store import Base, build_engine, schema_engine

VERIFY_TIMEOUT_MS = 2000


def required_shape():
    return {name: {column.name for column in table.columns}
            for name, table in Base.metadata.tables.items()}


def prepare_schema(engine):
    """Create the private schema, revoke public access and create missing tables."""
    if engine.dialect.name == "postgresql":
        with engine.begin() as conn:
            if not conn.scalar(text("SELECT to_regnamespace('pursuit_private') IS NOT NULL")):
                conn.execute(text("CREATE SCHEMA pursuit_private"))
            conn.execute(text("REVOKE ALL ON SCHEMA pursuit_private FROM PUBLIC"))
        engine = schema_engine(engine)
    Base.metadata.create_all(engine)
    return engine


def grant_runtime_role(engine, role):
    """Grant a validated runtime role only the privileges the app needs."""
    if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", role):
        raise ValueError("Use a lowercase database role name.")
    if engine.dialect.name != "postgresql":
        raise ValueError("Runtime role grants apply to PostgreSQL only.")
    quoted = f'"{role}"'
    with engine.begin() as conn:
        conn.execute(text(f'GRANT USAGE ON SCHEMA pursuit_private TO {quoted}'))
        conn.execute(text(f'GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA pursuit_private TO {quoted}'))
        conn.execute(text(f'GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA pursuit_private TO {quoted}'))
        conn.execute(text(f'ALTER DEFAULT PRIVILEGES IN SCHEMA pursuit_private '
                          f'GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {quoted}'))


def verify_shape(connection):
    """Check required relations and columns without any DDL."""
    required = required_shape()
    if connection.dialect.name == "postgresql":
        rows = connection.execute(text(
            "SELECT table_name, column_name FROM information_schema.columns "
            "WHERE table_schema = :schema"), {"schema": "pursuit_private"}).all()
        present = {}
        for table, column in rows:
            present.setdefault(table, set()).add(column)
    else:
        inspector = inspect(connection)
        names = set(inspector.get_table_names())
        present = {name: {column["name"] for column in inspector.get_columns(name)}
                   for name in required if name in names}
    return all(name in present and columns <= present[name] for name, columns in required.items())


def verify_schema(engine):
    """Bounded read used by the readiness probe and the bootstrap command."""
    with engine.connect() as conn:
        if conn.dialect.name == "postgresql":
            conn.execute(text(f"SET LOCAL statement_timeout = '{VERIFY_TIMEOUT_MS}ms'"))
        result = verify_shape(conn)
        if conn.dialect.name == "postgresql":
            conn.commit()
        return result


def schema_ready(engine):
    try:
        return verify_schema(engine)
    except (SQLAlchemyError, OSError):
        return False


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime-role", default="",
                        help="Optional lowercase PostgreSQL role to grant app privileges")
    parser.add_argument("--verify-only", action="store_true", help="Check the shape without creating anything")
    args = parser.parse_args(argv)
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        print("Set DATABASE_URL to the provisioner connection string.")
        return 2
    try:
        engine = build_engine(url, pool_size=1, max_overflow=0, pool_timeout=5, connect_timeout=10)
        if not args.verify_only:
            engine = prepare_schema(engine)
            if args.runtime_role:
                grant_runtime_role(engine, args.runtime_role)
        ready = verify_schema(engine)
        engine.dispose()
    except (SQLAlchemyError, OSError, ValueError):
        print("Schema bootstrap or verification failed.")
        return 1
    if not ready:
        print("Schema verification failed.")
        return 1
    print("Schema ready.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
