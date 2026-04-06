from enum import Enum


class Platform(str, Enum):
    TIKTOK = "tiktok"
    YOUTUBE = "youtube"
    INSTAGRAM = "instagram"
    FACEBOOK = "facebook"


class VideoGenProvider(str, Enum):
    FLOW = "flow"
    KLING = "kling"
    SORA = "sora"
    VEO = "veo"
    PIKA = "pika"
    RUNWAY = "runway"
    LUMA = "luma"
    SEEDANCE = "seedance"
    WAN = "wan"
    HAILUO = "hailuo"


class AccessLayer(str, Enum):
    API = "api"
    OAUTH = "oauth"
    PLAYWRIGHT = "playwright"


class AccountType(str, Enum):
    API_KEY = "api_key"
    API_PPU = "api_ppu"
    API_BYOA = "api_byoa"
    OAUTH_SUB = "oauth_sub"
    PLAYWRIGHT_FREE = "playwright_free"
    PLAYWRIGHT_PAID = "playwright_paid"


class QualityTier(str, Enum):
    PREMIUM = "premium"
    STANDARD = "standard"
    BUDGET = "budget"


class JobType(str, Enum):
    CLIP = "clip"
    GENERATE = "generate"
    PUBLISH = "publish"
    ANALYZE = "analyze"


class JobStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
