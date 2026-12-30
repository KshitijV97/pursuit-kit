"""Persistent state for the hosted service. Supabase Postgres in deployment."""
from pathlib import Path
from time import time
from urllib.parse import urlsplit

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
    host = urlsplit(url).hostname or ""
    ca = Path(__file__).with_name("prod-ca-2021.crt")
    root = str(ca) if host.endswith(".pooler.supabase.com") else "system"
    return {"sslmode": "verify-full", "sslrootcert": root}


def database(url):
    # The Supabase session pooler works on IPv4-only platforms.
    url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    options = {"pool_pre_ping": True, "pool_size": 3, "max_overflow": 2}
    if url in ("sqlite://", "sqlite:///:memory:"):
        from sqlalchemy.pool import StaticPool
        options = {"poolclass": StaticPool, "connect_args": {"check_same_thread": False}}
    if url.startswith("postgresql+psycopg://"):
        options["connect_args"] = postgres_tls(url)
    engine = create_engine(url, **options)
    if engine.dialect.name == "postgresql":
        with engine.begin() as conn:
            if not conn.scalar(text("SELECT to_regnamespace('pursuit_private') IS NOT NULL")):
                conn.execute(text("CREATE SCHEMA pursuit_private"))
            conn.execute(text("REVOKE ALL ON SCHEMA pursuit_private FROM PUBLIC"))
        engine = engine.execution_options(schema_translate_map={None: "pursuit_private"})
    Base.metadata.create_all(engine)
    return sessionmaker(engine, expire_on_commit=False)
