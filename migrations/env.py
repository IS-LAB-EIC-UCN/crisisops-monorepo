from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from crisisops.core.config import get_settings
from crisisops.core.database import Base
from crisisops.modules.audit import models as audit_models  # noqa: F401

# Registrar metadatos de todos los módulos. Estas importaciones son intencionales.
from crisisops.modules.emergencies import models as emergencies_models  # noqa: F401
from crisisops.modules.evacuation import models as evacuation_models  # noqa: F401
from crisisops.modules.operations import models as operations_models  # noqa: F401
from crisisops.modules.personnel import models as personnel_models  # noqa: F401
from crisisops.modules.resources import models as resources_models  # noqa: F401

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

config.set_main_option("sqlalchemy.url", get_settings().database_url)
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
