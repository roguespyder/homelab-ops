"""Resolve persisted operator choices within the deployment's inference policy."""

import asyncio
from contextlib import suppress
from typing import Literal

from pydantic import Field, StrictBool, ValidationError

from app.domain.base import DomainModel
from app.intelligence.privacy import safe_text
from app.intelligence.providers import (
    MODEL_PATTERN,
    HTTPProvider,
    ollama_origin,
    openai_credentials,
    valid_model,
)
from app.intelligence.service import Intelligence

ProviderName = Literal["deterministic", "ollama", "openai"]
ProbeStatus = Literal["untested", "reachable", "failed", "model_missing"]


class ConfigurationError(Exception):
    """Operator-facing errors never include submitted values or transport details."""

    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code


class Configuration(DomainModel):
    provider: ProviderName
    enabled: StrictBool
    model: str = Field(max_length=128, pattern=rf"^(?:{MODEL_PATTERN})?$")
    endpoint: str | None = Field(None, max_length=512)


class DiscoveryInput(DomainModel):
    endpoint: str = Field(max_length=512)


class Probe(DomainModel):
    status: ProbeStatus
    models: list[str] = Field(default_factory=list)


class ConfigurationView(DomainModel):
    selection: Configuration
    effective_provider: ProviderName
    source: Literal["deployment", "runtime", "demo"]
    editable: bool
    inference_allowed: bool
    openai_allowed: bool
    ollama_origins: list[str]
    openai_credentials_configured: bool
    availability: Literal["disabled", "unverified", "available", "unavailable"]
    connectivity: ProbeStatus
    diagnostic: str | None


class ProviderConfiguration:
    """Publish complete snapshots after commit and share one inference budget across them."""

    def __init__(self, state):
        self.state = state
        self.deployment = state.settings
        self.store = state.discovery.store
        self.lock = asyncio.Lock()
        self.slots = asyncio.Semaphore(self.deployment.intelligence_concurrency)
        self.probing = False
        self.connectivity: ProbeStatus = "untested"
        s = self.deployment
        self.openai_allowed = s.intelligence_enabled and (
            s.intelligence_allow_openai or s.intelligence_provider == "openai"
        )
        self.origins = sorted(
            {
                origin
                for value in [s.ollama_base_url, *s.ollama_allowed_origins]
                if (origin := ollama_origin(value)) and self.public(value)
            }
        )

    def public(self, value: str) -> bool:
        """Reject known secrets and recognizable credential forms in public identifiers."""
        key = self.deployment.openai_api_key
        if key and (raw := key.get_secret_value()) and raw in value:
            return False
        token = self.state.api_token
        if token and (raw := token.get_secret_value()):
            if value == raw or (len(raw) >= 8 and raw in value):
                return False
        return safe_text(value) == value

    def validate(self, config: Configuration) -> Configuration:
        if not self.public(config.model):
            raise ValueError
        if config.provider == "deterministic":
            if config.enabled or config.model or config.endpoint is not None:
                raise ValueError
            return config
        if config.enabled and (not self.deployment.intelligence_enabled or not config.model):
            raise ValueError
        if config.provider == "openai":
            if config.endpoint is not None or (config.enabled and not self.openai_allowed):
                raise ValueError
            return config
        endpoint = ollama_origin(config.endpoint or "")
        if (config.enabled or config.endpoint is not None) and endpoint not in self.origins:
            raise ValueError
        return config.model_copy(update={"endpoint": endpoint})

    async def load(self):
        data = None
        if not self.deployment.demo_enabled:
            data = await self.store.transact(lambda repo: repo.ai_configuration())
        config = None
        if data is not None:
            try:
                config = self.validate(Configuration.model_validate_json(data))
            except (ValidationError, ValueError):
                self.install(None, blocked=True)
                return
        self.install(config)

    def install(self, config: Configuration | None, *, blocked=False):
        s = self.deployment
        self.source = "runtime" if config or blocked else "deployment"
        self.diagnostic = None
        if s.demo_enabled or blocked:
            config = Configuration(provider="deterministic", enabled=False, model="")
            if s.demo_enabled:
                self.source = "demo"
                self.diagnostic = "Inference is disabled in demo mode."
            else:
                self.diagnostic = "Saved configuration is invalid under current deployment policy."
        invalid_default = False
        if config is None:
            name = s.intelligence_provider
            invalid_default = name not in ("disabled", "ollama", "openai")
            model = s.intelligence_model
            endpoint = ollama_origin(s.ollama_base_url)
            config = Configuration(
                provider=name if name in ("ollama", "openai") else "deterministic",
                enabled=s.intelligence_enabled and name in ("ollama", "openai"),
                model=model
                if name in ("ollama", "openai") and valid_model(model) and self.public(model)
                else "",
                endpoint=endpoint if name == "ollama" and endpoint in self.origins else None,
            )
        self.selection = config
        provider = config.provider if config.provider != "deterministic" else "disabled"
        effective = s.model_copy(
            update=dict(
                intelligence_provider="invalid" if invalid_default else provider,
                intelligence_enabled=s.intelligence_enabled if invalid_default else config.enabled,
                intelligence_model=config.model,
                ollama_base_url=config.endpoint or "",
            )
        )
        self.state.intelligence = Intelligence(self.state, settings=effective, slots=self.slots)
        self.connectivity = "untested"

    def view(self) -> ConfigurationView:
        active = self.state.intelligence
        s = self.deployment
        diagnostic = self.diagnostic
        if active.status.availability == "unavailable" and diagnostic is None:
            diagnostic = (
                "Check the configured model, endpoint and deployment credential."
                if not active.ready
                else "The provider could not complete the last inference or connectivity check."
            )
        return ConfigurationView(
            selection=self.selection,
            effective_provider=self.selection.provider if active.ready else "deterministic",
            source=self.source,
            editable=not s.demo_enabled,
            inference_allowed=not s.demo_enabled and s.intelligence_enabled,
            openai_allowed=not s.demo_enabled and self.openai_allowed,
            ollama_origins=[] if s.demo_enabled else self.origins,
            openai_credentials_configured=not s.demo_enabled and openai_credentials(s),
            availability=active.status.availability,
            connectivity=self.connectivity,
            diagnostic=diagnostic,
        )

    async def update(self, config: Configuration | None) -> ConfigurationView:
        if self.deployment.demo_enabled:
            raise ConfigurationError(403, "Provider settings are disabled in demo mode")
        if config is not None:
            try:
                config = self.validate(config)
            except ValueError:
                raise ConfigurationError(
                    422, "Configuration is invalid or outside deployment policy"
                ) from None

        async def commit():
            async with self.lock:
                data = config.model_dump_json() if config else None
                await self.store.transact(lambda repo: repo.set_ai_configuration(data))
                self.install(config)
                return self.view()

        # A cancelled HTTP request must not split the database commit and publication.
        task = asyncio.create_task(commit())
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            with suppress(Exception):
                await task
            raise

    async def probe(self, disconnected, endpoint: str | None = None) -> Probe:
        if self.deployment.demo_enabled or not self.deployment.intelligence_enabled:
            raise ConfigurationError(403, "Provider connectivity is disabled")
        active = self.state.intelligence
        settings = active.settings
        if endpoint is not None:
            origin = ollama_origin(endpoint)
            if origin not in self.origins:
                raise ConfigurationError(422, "Endpoint is outside deployment policy")
            settings = settings.model_copy(
                update={"intelligence_provider": "ollama", "ollama_base_url": origin}
            )
        elif not active.ready:
            raise ConfigurationError(
                409, "Save an enabled provider with complete configuration first"
            )
        if self.probing:
            raise ConfigurationError(409, "A provider check is in progress")
        self.probing = True

        async def check():
            provider = HTTPProvider(settings)
            async with asyncio.timeout(min(5, settings.intelligence_timeout_seconds)):
                async with self.slots:
                    if settings.intelligence_provider == "openai":
                        await provider.verify_openai_model()
                        return Probe(status="reachable")
                    rows = await provider.installed_models()
                    models = {
                        name
                        for row in rows
                        if isinstance(row, dict)
                        and isinstance(name := row.get("name"), str)
                        and valid_model(name)
                        and self.public(name)
                    }
                    model = settings.intelligence_model
                    installed = model in models or model + ":latest" in models
                    status = "model_missing" if endpoint is None and not installed else "reachable"
                    return Probe(status=status, models=sorted(models)[:128] if endpoint else [])

        task = asyncio.create_task(check())

        async def watch():
            while not await disconnected():
                await asyncio.sleep(0.1)
            task.cancel()

        watcher = asyncio.create_task(watch())
        try:
            try:
                result = await task
            except Exception:
                result = Probe(status="failed")
            if endpoint is None and active is self.state.intelligence:
                self.connectivity = result.status
            return result
        finally:
            watcher.cancel()
            self.probing = False
            with suppress(asyncio.CancelledError):
                await watcher
