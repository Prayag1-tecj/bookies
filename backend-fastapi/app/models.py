"""Imports every slice's models, so Base.metadata knows all the tables.

Used by Alembic, main.py and the tests. A new slice with tables adds its line here.
"""
from app.features.auth import models as auth  # noqa: F401
from app.features.books import models as books  # noqa: F401
from app.features.chat import models as chat  # noqa: F401
from app.features.ingestion import models as ingestion  # noqa: F401
