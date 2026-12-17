from pathlib import Path

from sqlalchemy import create_engine

from .config import settings

SCHEMA = Path(__file__).parent / "schema.sql"
engine = create_engine(settings.database_url, pool_pre_ping=True, pool_size=10)


def create_schema() -> None:
    with engine.begin() as cx:
        cx.exec_driver_sql(SCHEMA.read_text("utf-8"))
