"""Persistent state for the hosted service. Supabase Postgres in deployment."""
from pathlib import Path
from time import time
from urllib.parse import parse_qs, urlsplit

from sqlalchemy import JSON, ForeignKey, String, create_engine, text
from sqlalchemy.orm import object_session, DeclarativeBase, Mapped, mapped_column, sessionmaker


class Base(DeclarativeBase):
    pass


def private_owner(session, configured):
    if configured != "signup":
        return configured
    # Installed by the operator. Only the database signup trigger writes this row.
    return session.scalar(text("SELECT owner_id FROM pursuit_private.pk_registration WHERE slot = 1"))


class Account(Base):
    __tablename__ = "pk_accounts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    profile: Mapped[dict] = mapped_column(JSON, default=dict)
    stripe_customer: Mapped[str | None] = mapped_column(String(100), unique=True)
    stripe_checkout: Mapped[str | None] = mapped_column(String(120))
    paid_until: Mapped[int] = mapped_column(default=0)

    @property
    def paid(self):
        session = object_session(self)
        if session and session.info.get("public_access"):
            return True
        owner = session.info.get("owner_id") if session else None
        return self.id == private_owner(session, owner) if owner else self.paid_until > time()


class Run(Base):
    __tablename__ = "pk_runs"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    owner: Mapped[str] = mapped_column(ForeignKey("pk_accounts.id"), index=True)
    document: Mapped[dict] = mapped_column(JSON)


class StripeEvent(Base):
    __tablename__ = "pk_stripe_events"
    id: Mapped[str] = mapped_column(String(100), primary_key=True)


class OAuthClient(Base):
    __tablename__ = "pk_oauth_clients"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    configuration: Mapped[dict] = mapped_column(JSON)


class Authorization(Base):
    __tablename__ = "pk_oauth_authorizations"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    data: Mapped[dict] = mapped_column(JSON)
    expires: Mapped[int] = mapped_column(index=True)


class Grant(Base):
    __tablename__ = "pk_oauth_grants"
    access: Mapped[str] = mapped_column(String(64), primary_key=True)
    refresh: Mapped[str] = mapped_column(String(64), unique=True)
    owner: Mapped[str] = mapped_column(ForeignKey("pk_accounts.id"), index=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("pk_oauth_clients.id"))
    access_until: Mapped[int]
    refresh_until: Mapped[int] = mapped_column(index=True)


def postgres_tls(url):
    # Supabase's session pooler uses its own CA. Limit that trust to pooler connections.
    parts = urlsplit(url)
    host = parts.hostname or ""
    if host in ("localhost", "127.0.0.1", "::1") and parse_qs(parts.query).get("sslmode") == ["disable"]:
        return {"sslmode": "disable"}
    ca = Path(__file__).with_name("prod-ca-2021.crt")
    root = str(ca) if host.endswith(".pooler.supabase.com") else "system"
    return {"sslmode": "verify-full", "sslrootcert": root}


def sqlalchemy_url(url):
    # The Supabase session pooler works on IPv4-only platforms.
    return url.replace("postgresql://", "postgresql+psycopg://", 1)


def build_engine(url, *, pool_size=3, max_overflow=2, pool_timeout=30.0, connect_timeout=0):
    """Create a configured engine without connecting or creating tables."""
    url = sqlalchemy_url(url)
    options = {"pool_pre_ping": True, "pool_size": pool_size, "max_overflow": max_overflow,
               "pool_timeout": pool_timeout}
    if url in ("sqlite://", "sqlite:///:memory:"):
        from sqlalchemy.pool import StaticPool
        options = {"poolclass": StaticPool, "connect_args": {"check_same_thread": False}}
    if url.startswith("postgresql+psycopg://"):
        connect_args = dict(postgres_tls(url))
        if connect_timeout:
            connect_args["connect_timeout"] = connect_timeout
        options["connect_args"] = connect_args
    return create_engine(url, **options)


def schema_engine(engine):
    if engine.dialect.name == "postgresql":
        return engine.execution_options(schema_translate_map={None: "pursuit_private"})
    return engine


def database(url, *, schema_mode="auto", pool_size=3, max_overflow=2,
             pool_timeout=30.0, connect_timeout=0):
    """Return a session factory. Auto mode keeps Render/test bootstrap behavior."""
    if schema_mode not in ("auto", "verify"):
        raise ValueError("schema_mode must be auto or verify")
    engine = build_engine(url, pool_size=pool_size, max_overflow=max_overflow,
                          pool_timeout=pool_timeout, connect_timeout=connect_timeout)
    if schema_mode == "auto":
        from hosted.bootstrap import prepare_schema
        engine = prepare_schema(engine)
    else:
        engine = schema_engine(engine)
    return sessionmaker(engine, expire_on_commit=False)
