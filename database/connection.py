"""
Conexión a la base de datos SQLite de la plataforma web.
La ruta puede sobreescribirse con la variable de entorno ALIMENTOS_WEB_DB.
"""
import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from .models import Base

DB_DIR  = os.environ.get(
    "ALIMENTOS_WEB_DIR",
    os.path.join(os.path.expanduser("~"), "SistemaAlimentosWeb"),
)
DB_PATH = os.environ.get("ALIMENTOS_WEB_DB", os.path.join(DB_DIR, "alimentos_web.db"))

os.makedirs(DB_DIR, exist_ok=True)

engine = create_engine(
    f"sqlite:///{DB_PATH}",
    connect_args={"check_same_thread": False},
    echo=False,
)

SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def init_db():
    """Crea todas las tablas si no existen."""
    Base.metadata.create_all(engine)


def get_db():
    """Dependencia FastAPI: una sesión por request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
