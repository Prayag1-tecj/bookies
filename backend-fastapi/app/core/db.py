"""Database engine, session factory and the Base class every model inherits from."""
from sqlalchemy import MetaData, create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.core.config import get_settings

settings = get_settings()

# Creating the engine does not connect; the first query does.
engine = create_engine(
    settings.database_url,
    connect_args={"sslmode": "require"} if settings.db_ssl_require else {},
    pool_pre_ping=True,  # free cloud databases drop idle connections
    pool_recycle=600,
)

SessionLocal = sessionmaker(bind=engine)


class Base(DeclarativeBase):
    # Predictable constraint names, so migrations can refer to them later.
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(column_0_label)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
