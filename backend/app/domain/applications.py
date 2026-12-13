"""Application projections are evidence only. No address here grants access."""

from typing import Annotated, Literal

from pydantic import AwareDatetime, Field

from .base import DomainModel

Alias = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_-]{0,39}$")]
Product = Literal[
    "http",
    "grafana",
    "n8n",
    "ollama",
    "prometheus",
    "alertmanager",
    "postgresql",
    "database",
    "kubernetes",
    "other",
]


class Application(DomainModel):
    instance: Alias
    application: Alias
    environment: Alias = "unspecified"
    product: Product = "http"
    owner: Alias | None = None
    generation: Alias = "initial"
    dependencies: list[Alias] = Field(default_factory=list, max_length=32)


class Dependency(DomainModel):
    target: str
    source: str
    confidence: Literal["configured", "observed", "unresolved", "conflict"]


class ServiceEvidence(DomainModel):
    provider: str
    source: str
    identity: str
    observed_at: AwareDatetime
    protocol: str | None = None
    endpoint: str | None = None
    cluster: str | None = None
    node: str | None = None
    workload: str | None = None
    availability: bool | None = None
    health: Literal["healthy", "degraded", "unhealthy", "unknown"] = "unknown"
    dependencies: list[Dependency] = Field(default_factory=list)
