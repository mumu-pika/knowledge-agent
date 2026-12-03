from importlib import import_module

import sqlalchemy as sa
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from alembic.operations import Operations

from app.db.models import Base


def test_initial_migration_matches_current_models(monkeypatch) -> None:
    migration = import_module("migrations.versions.0001_initial")
    future = sa.Table("future_table", Base.metadata, sa.Column("id", sa.Integer, primary_key=True))
    try:
        engine = sa.create_engine("sqlite://")
        with engine.begin() as connection:
            monkeypatch.setattr(migration, "op", Operations(MigrationContext.configure(connection)))
            migration.upgrade()
            assert "future_table" not in sa.inspect(connection).get_table_names()

            Base.metadata.remove(future)
            assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []

            future.create(connection)
            migration.downgrade()
            assert sa.inspect(connection).get_table_names() == ["future_table"]
    finally:
        if future in Base.metadata.tables.values():
            Base.metadata.remove(future)
