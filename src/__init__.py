"""
News Bot Package
"""

from src.__version__ import __version__, get_app_version
from src.exceptions import (
    ConfigurationError,
    FeedFetchError,
    NewsAggregatorError,
    NewsBotError,
    NotificationError,
    StorageConnectionError,
    StorageError,
    SummarizationError,
)
from src.models import Article
from src.storage import (
    SqliteStorage,
    StorageBackend,
    TursoStorage,
    get_storage,
)

__all__ = [
    "Article",
    "__version__",
    "get_app_version",
    "NewsBotError",
    "NewsAggregatorError",
    "ConfigurationError",
    "FeedFetchError",
    "NotificationError",
    "SummarizationError",
    "StorageError",
    "StorageConnectionError",
    "StorageBackend",
    "SqliteStorage",
    "TursoStorage",
    "get_storage",
]
