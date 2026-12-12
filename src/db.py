"""Neo4j database connection helper."""

from functools import lru_cache
import os

from dotenv import load_dotenv
from neo4j import GraphDatabase
from neo4j.exceptions import AuthError, Neo4jError, ServiceUnavailable


class DatabaseConnectionError(RuntimeError):
    """Raised when connecting to or querying Neo4j fails."""


def get_driver():
    """Create and verify a Neo4j driver from .env settings."""
    load_dotenv()

    uri = os.getenv("NEO4J_URI")
    user = os.getenv("NEO4J_USER")
    password = os.getenv("NEO4J_PASSWORD")

    if not uri or not user or not password:
        raise DatabaseConnectionError(
            "Missing Neo4j credentials. Ensure NEO4J_URI, NEO4J_USER, and "
            "NEO4J_PASSWORD are set in the .env file."
        )

    try:
        driver = GraphDatabase.driver(uri, auth=(user, password))
        driver.verify_connectivity()
        return driver
    except AuthError as exc:
        raise DatabaseConnectionError(
            f"Neo4j authentication failed for user '{user}' at '{uri}'."
        ) from exc
    except (ServiceUnavailable, Neo4jError, OSError) as exc:
        raise DatabaseConnectionError(
            f"Could not connect to Neo4j at '{uri}'. Is the database running? "
            f"Details: {exc}"
        ) from exc


@lru_cache(maxsize=1)
def get_cached_driver():
    """Return a cached Neo4j driver instance reused across calls."""
    return get_driver()


def get_database_name() -> str | None:
    """Return optional NEO4J_DATABASE from environment, or None for default."""
    load_dotenv()
    db_name = os.getenv("NEO4J_DATABASE")
    return db_name.strip() if db_name and db_name.strip() else None
