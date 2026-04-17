"""Database configuration and session management for High-Altitude Renewable Energy Drone System."""

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.pool import StaticPool
from models import Base

# Configuration options
DATABASE_URL = "sqlite:///./drone_system.db"
# For PostgreSQL deployment: DATABASE_URL = "postgresql://user:password@localhost/high_alt_drone"

# SQLite configuration for development/testing
engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
    echo=False  # Set to True for SQL query logging
)

# PostgreSQL configuration (uncomment for production)
# engine = create_engine(
#     DATABASE_URL,
#     echo=False,
#     pool_size=10,
#     max_overflow=20
# )

# Session factory
SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)


def init_db():
    """Initialize database by creating all tables."""
    Base.metadata.create_all(bind=engine)
    print("Database initialized successfully")


def get_session() -> Session:
    """Get a database session."""
    return SessionLocal()


def close_session(session: Session):
    """Close a database session."""
    if session:
        session.close()


def drop_all():
    """Drop all tables (for testing purposes only)."""
    Base.metadata.drop_all(bind=engine)
    print("All tables dropped")


if __name__ == "__main__":
    # Initialize database when run directly
    init_db()
