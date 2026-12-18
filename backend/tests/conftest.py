import os
import sys
from pathlib import Path
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from mongomock_motor import AsyncMongoMockClient

# Set test env vars before importing app
os.environ.setdefault("APP_NAME", "SchoolRide-Test")
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("APP_SECRET_KEY", "test-app-secret-key-at-least-32-chars-long")
os.environ.setdefault("JWT_SECRET_KEY", "test-jwt-secret-key-at-least-32-chars-long")
os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DATABASE", "schoolride_test")
os.environ.setdefault("REDIS_ENABLED", "false")
os.environ.setdefault("SCHEDULER_ENABLED", "false")

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from app.database.indexes import ensure_indexes
from app.database.mongodb import mongo_manager
from app.integrations.cache.redis_client import cache_service
from app.main import create_app


@pytest_asyncio.fixture
async def test_db():
    client = AsyncMongoMockClient()
    db = client["schoolride_test"]
    mongo_manager.client = client
    mongo_manager.db = db
    cache_service.available = False
    cache_service._memory_rate_limits.clear()
    await ensure_indexes(db)
    yield db
    mongo_manager.client = None
    mongo_manager.db = None


@pytest_asyncio.fixture
async def client(test_db):
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
