from typing import Optional
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from app.core.config import get_settings
from app.core.logging import logger


class MongoDBManager:
    client: Optional[AsyncIOMotorClient] = None
    db: Optional[AsyncIOMotorDatabase] = None


mongo_manager = MongoDBManager()


async def connect_to_mongo() -> None:
    settings = get_settings()
    logger.info("Connecting to MongoDB database '%s'...", settings.MONGODB_DATABASE)
    mongo_manager.client = AsyncIOMotorClient(
        settings.MONGODB_URI,
        serverSelectionTimeoutMS=5000,
    )
    mongo_manager.db = mongo_manager.client[settings.MONGODB_DATABASE]
    # Verify connection
    await mongo_manager.client.admin.command("ping")
    logger.info("Connected to MongoDB successfully.")


async def close_mongo_connection() -> None:
    if mongo_manager.client is not None:
        mongo_manager.client.close()
        mongo_manager.client = None
        mongo_manager.db = None
        logger.info("MongoDB connection closed.")


def get_database() -> AsyncIOMotorDatabase:
    if mongo_manager.db is None:
        raise RuntimeError("Database is not initialized. Call connect_to_mongo() first.")
    return mongo_manager.db
