from fastapi import FastAPI

from claim_validator.api.app import create_app
from claim_validator.config import Settings
from claim_validator.logging_setup import configure_logging
from claim_validator.reasoning.factory import build_reasoner
from claim_validator.storage import SqliteRepository


def create_default_app() -> FastAPI:
    """The real service: SQLite and DSPy over Anthropic, configured from the environment."""
    settings = Settings.from_env()
    configure_logging()
    return create_app(SqliteRepository(settings.db_path), build_reasoner(settings), settings)
