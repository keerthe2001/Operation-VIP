import os

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql+psycopg://examcell:examcell@localhost:5432/examcell"
)


# Hosts like Render and Heroku hand out postgres:// URLs; SQLAlchemy needs the driver named.
for _old in ("postgres://", "postgresql://"):
    if DATABASE_URL.startswith(_old):
        DATABASE_URL = "postgresql+psycopg://" + DATABASE_URL[len(_old):]
        break


class Base(DeclarativeBase):
    pass


def make_engine(url: str):
    kwargs = {}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    engine = create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        # SQLite only enforces ON DELETE CASCADE when foreign keys are switched on.
        @event.listens_for(engine, "connect")
        def _fk_on(dbapi_conn, _):
            dbapi_conn.execute("PRAGMA foreign_keys=ON")

    return engine


engine = make_engine(DATABASE_URL)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def add_missing_columns(engine) -> None:
    """Add columns introduced after a database was created (create_all only makes new tables)."""
    from sqlalchemy import inspect, text

    insp = inspect(engine)
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if not insp.has_table(table.name):
                continue
            have = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name in have:
                    continue
                ddl = col.type.compile(engine.dialect)
                sql = f"ALTER TABLE {table.name} ADD COLUMN {col.name} {ddl}"
                if col.server_default is not None:
                    arg = col.server_default.arg
                    lit = f"'{arg}'" if isinstance(arg, str) else str(arg.compile(dialect=engine.dialect))
                    sql += f" NOT NULL DEFAULT {lit}"
                conn.execute(text(sql))
