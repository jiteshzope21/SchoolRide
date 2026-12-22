from functools import lru_cache
from pathlib import Path
from typing import List
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[3]
ENV_FILE = ROOT_DIR / ".env"
BACKEND_ENV_FILE = ROOT_DIR / "backend" / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=[str(ENV_FILE), str(BACKEND_ENV_FILE)],
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Application
    APP_NAME: str = "SchoolRide"
    APP_ENV: str = "development"
    APP_SECRET_KEY: str = Field(..., min_length=16)
    JWT_SECRET_KEY: str = Field(..., min_length=16)
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    FRONTEND_URL: str = "http://localhost:5173"
    BACKEND_URL: str = "http://localhost:8000"
    COOKIE_SECURE: bool = False

    # Database
    MONGODB_URI: str = Field(..., min_length=5)
    MONGODB_DATABASE: str = "schoolride"

    # Redis / Valkey
    REDIS_URL: str = "redis://localhost:6379/0"
    REDIS_ENABLED: bool = True

    # Initial Admin / School Bootstrap (used by bootstrap script)
    SCHOOL_NAME: str = "Greenwood International School"
    SCHOOL_ADDRESS: str = "100 Education Way"
    SCHOOL_CONTACT: str = "+1-555-0100"
    SCHOOL_TRANSPORT_CONTACT: str = "+1-555-0199"
    SCHOOL_LAT: float = 28.6139
    SCHOOL_LNG: float = 77.2090
    ADMIN_NAME: str = ""
    ADMIN_EMAIL: str = ""
    ADMIN_PASSWORD: str = ""

    # Maps, Geocoding & Routing
    MAP_TILE_URL: str = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
    GEOCODING_PROVIDER: str = "nominatim"
    NOMINATIM_BASE_URL: str = "https://nominatim.openstreetmap.org"
    NOMINATIM_USER_AGENT: str = "SchoolRide/1.0"
    ROUTING_PROVIDER: str = "osrm"
    OSRM_BASE_URL: str = "https://router.project-osrm.org"
    VALHALLA_BASE_URL: str = "https://valhalla1.openstreetmap.de"
    ROUTING_TIMEOUT_SECONDS: float = 3.5
    ROUTING_CACHE_TTL_SECONDS: int = 1800

    # Driving Safety & GPS Health Thresholds
    SAFETY_SPEEDING_THRESHOLD_KMH: float = 65.0
    SAFETY_SPEEDING_CONSECUTIVE_READINGS: int = 3
    SAFETY_IDLING_THRESHOLD_SECONDS: int = 420
    SAFETY_OPERATING_START_HOUR: int = 5
    SAFETY_OPERATING_END_HOUR: int = 20
    GPS_DEGRADED_ACCURACY_METERS: float = 80.0
    GPS_OFFLINE_THRESHOLD_SECONDS: int = 300

    # FCM (Optional in Phase 1/2)
    FIREBASE_CREDENTIALS_PATH: str = ""

    # Phase 2: Real-Time GPS, Geofencing, Deviation & ETA
    GPS_MAX_AGE_SECONDS: int = 300
    GPS_STALE_LIVE_SECONDS: int = 60
    GPS_MIN_ACCURACY_METERS: float = 150.0
    GPS_HISTORY_RETENTION_DAYS: int = 30
    GPS_HISTORY_SAMPLE_SECONDS: int = 15
    GPS_MOVING_INTERVAL_SECONDS: int = 7
    GPS_STATIONARY_INTERVAL_SECONDS: int = 25
    GEOFENCE_DEFAULT_RADIUS_METERS: int = 100
    GEOFENCE_EXIT_HYSTERESIS_METERS: int = 35
    ROUTE_DEVIATION_THRESHOLD_METERS: float = 250.0
    ROUTE_DEVIATION_CONSECUTIVE_READINGS: int = 3
    SIMULATED_GPS_ENABLED: bool = True

    # Phase 4: Autonomous Background Scheduler
    SCHEDULER_ENABLED: bool = True
    SCHEDULER_INTERVAL_SECONDS: int = 60
    EMERGENCY_ESCALATION_MINUTES: int = 5
    RECURRING_TRIP_LOOKAHEAD_DAYS: int = 1

    @field_validator("APP_SECRET_KEY", "JWT_SECRET_KEY", "MONGODB_URI")
    @classmethod
    def reject_placeholder_values(cls, v: str, info) -> str:
        if not v or not v.strip():
            raise ValueError(f"{info.field_name} must not be empty")
        return v

    @property
    def cors_origins(self) -> List[str]:
        origins = [o.strip() for o in self.FRONTEND_URL.split(",") if o.strip()]
        return origins or ["http://localhost:5173"]


@lru_cache
def get_settings() -> Settings:
    return Settings()
