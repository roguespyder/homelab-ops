from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.discovery.execution import IPNetwork

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Read backend configuration once at startup unless a caller supplies test settings."""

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
    local_host_enabled: bool = False
    interfaces_enabled: bool = False
    routes_enabled: bool = False
    neighbors_enabled: bool = False
    reverse_dns_networks: tuple[IPNetwork, ...] = ()
    reverse_dns_timeout_seconds: float = Field(1, gt=0, le=5)
    reverse_dns_concurrency: int = Field(3, ge=1, le=8)
    reverse_dns_ttl_seconds: int = Field(300, ge=1, le=86400)
    lan_discovery_enabled: bool = False
    lan_authorized_networks: tuple[IPNetwork, ...] = ()
    lan_excluded_networks: tuple[IPNetwork, ...] = ()
    passive_excluded_networks: tuple[IPNetwork, ...] = ()
    demo_database_path: Path | None = None
    api_token: SecretStr | None = None
    scheduling_enabled: bool = False
    # Invalid resource limits fail startup. Missing provider details only
    # disable inference so an operator can still inspect recorded evidence.
    intelligence_enabled: bool = False
    intelligence_provider: str = "disabled"
    intelligence_model: str = ""
    intelligence_timeout_seconds: float = Field(15, gt=0, le=300)
    intelligence_max_evidence_items: int = Field(100, ge=1, le=500)
    intelligence_max_context_size: int = Field(24000, ge=512, le=256000)
    intelligence_max_output_size: int = Field(4096, ge=256, le=16384)
    intelligence_max_question_length: int = Field(500, ge=1, le=1000)
    intelligence_concurrency: int = Field(2, ge=1, le=8)
    ollama_think: bool = False
    ollama_num_ctx: int = Field(8192, ge=512, le=131072)
    ollama_num_predict: int = Field(512, ge=1, le=16384)
    ollama_keep_alive: str = Field("5m", pattern=r"^[0-9]+(ns|us|ms|s|m|h)?$")
    intelligence_health_max_evidence_items: int = Field(500, ge=1, le=2000)
    ollama_base_url: str = Field("", repr=False, exclude=True)
    ollama_allowed_origins: list[str] = Field(default_factory=list, max_length=32)
    intelligence_allow_openai: bool = False
    openai_api_key: SecretStr | None = Field(None, repr=False, exclude=True)
    provider_slots: int = Field(default=4, ge=1)
    app_name: str = "RogueSpyder Ops"
    app_description: str = "Homelab Infrastructure Operations Center"
    app_version: str = "0.1.0-alpha.7"
    service_name: str = "homelab-ops-api"

    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ]
    )


@lru_cache
def get_settings() -> Settings:
    """Restart the backend to pick up configuration or rotated provider credentials."""
    return Settings()
