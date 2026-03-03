import redis.asyncio as redis
from shared.config import settings

redis_client = redis.from_url(settings.REDIS_URL, decode_responses=True)
