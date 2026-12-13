from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.discovery.execution import IPNetwork

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="OPS_",
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_path: Path | None = None
    kubernetes_file: Path | None = None
    telemetry_file: Path | None = None
    utilization_thresholds: tuple[int, int, int] = (60, 80, 90)
    endpoints_file: Path | None = None
    network_management_file: Path | None = None
    monitoring_enabled: bool = False
    hosts_file: Path | None = None
    ieee_file: Path | None = None
    hostname_mappings: Path | None = None
    demo_enabled: bool = False
    interfaces_enabled: bool = False
    routes_enabled: bool = False
    neighbors_enabled: bool = False
    passive_excluded_networks: tuple[IPNetwork, ...] = ()
    demo_database_path: Path | None = None
    api_token: SecretStr | None = None
    scheduling_enabled: bool = False
    provider_slots: int = Field(default=4, ge=1)
    app_name: str = "RogueSpyder Ops"
    app_description: str = "Homelab Infrastructure Operations Center"
    app_version: str = "0.1.0"
    service_name: str = "homelab-ops-api"

    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ]
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
