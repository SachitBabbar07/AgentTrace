from logging.config import fileConfig

from agenttrace_api.db import database_url, open_database
from agenttrace_api.intelligence import models as intelligence_models
from agenttrace_api.models import Base
from alembic import context

if context.config.config_file_name:
    fileConfig(context.config.config_file_name)

target_metadata = intelligence_models.Base.metadata
assert target_metadata is Base.metadata

if context.is_offline_mode():
    context.configure(url=database_url(), target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = open_database(database_url())
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()
