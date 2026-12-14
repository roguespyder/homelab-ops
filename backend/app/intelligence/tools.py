"""Static provider-neutral tool definitions and durable operator decisions."""

import asyncio
from collections.abc import Awaitable
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from types import MappingProxyType
from typing import Literal
from uuid import UUID, uuid4

from pydantic import Field, model_validator

from app.discovery.models import DiscoveryMode
from app.discovery.service import Busy, Policy
from app.domain.base import DomainModel, utc_now
from app.intelligence.privacy import safe_text
from app.intelligence.retrieval import Reference, Topic, retrieve, runs
from app.inventory.display_names import DisplayName, save_display_name

OPERATOR = "operations-bearer"
MAX_PENDING = 10
MAX_PROVIDERS = 16


class Classification(StrEnum):
    READ = "R0"
    CONFIRM = "A1"
    DESTRUCTIVE = "A2"
    INFRASTRUCTURE = "I3"


class ActionError(Exception):
    """Carry safe operator-facing errors across transaction boundaries."""

    def __init__(self, message, code=409):
        super().__init__(message)
        self.code = code


class Search(DomainModel):
    query: str = Field(default="", max_length=128)
    asset_id: UUID | None = None
    run_id: UUID | None = None


class Rename(DomainModel):
    target: str = Field(min_length=1, max_length=128)
    alias: str = Field(min_length=1, max_length=80)


class Discover(DomainModel):
    selection: Literal["one", "all"]
    provider_id: str | None = Field(default=None, min_length=1, max_length=128)
    provider_instance_id: str | None = Field(default=None, min_length=1, max_length=128)

    @model_validator(mode="after")
    def check_selection(self):
        keys = (self.provider_id, self.provider_instance_id)
        if (self.selection == "one" and not all(keys)) or (self.selection == "all" and any(keys)):
            raise ValueError("Select one configured provider or all enabled providers")
        return self


class CheckIntegration(DomainModel):
    target: str = Field(min_length=1, max_length=80)


class Action(DomainModel):
    id: UUID
    conversation: UUID
    operator: Literal["operations-bearer"] = OPERATOR
    tool: str
    classification: Classification
    arguments: dict[str, str | int | None]
    targets: list[str] = Field(max_length=MAX_PROVIDERS)
    description: str
    effect: str
    created_at: datetime
    expires_at: datetime
    state: Literal[
        "proposed", "approved", "rejected", "expired", "running", "succeeded", "failed", "cancelled"
    ]
    decided_at: datetime | None = None
    decision: Literal["approve", "reject"] | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    summary: str | None = None
    current_name: str | None = None
    proposed_name: str | None = None
    scopes: list[str] = Field(default_factory=list, max_length=MAX_PROVIDERS)
    policy_ids: list[UUID] = Field(default_factory=list, max_length=MAX_PROVIDERS)
    run_ids: list[UUID] = Field(default_factory=list, max_length=MAX_PROVIDERS)
    evidence: list[Reference] = Field(default_factory=list, max_length=16)


class InferenceCandidate(DomainModel):
    tool: str = Field(min_length=1, max_length=64)
    arguments: dict


@dataclass(frozen=True)
class Tool:
    description: str
    arguments: type[DomainModel]
    result: type[Reference] | type[Action]
    authorization: str
    classification: Classification
    confirmation: bool
    timeout: float
    max_targets: int
    topic: Topic | None = None


TOOLS = MappingProxyType(
    {
        key: Tool(
            description, Search, Reference, OPERATOR, Classification.READ, False, 4, 12, topic
        )
        for key, description, topic in (
            ("search_assets", "Search inventory or inspect one asset_id.", "assets"),
            (
                "kubernetes_health",
                "Inspect recorded Kubernetes health and workloads.",
                "kubernetes",
            ),
            ("active_alerts", "Inspect recorded Alertmanager alerts.", "alerts"),
            ("discovery_results", "Inspect discovery outcomes, optionally by run_id.", "discovery"),
            ("infrastructure_evidence", "Retrieve bounded infrastructure evidence.", "evidence"),
        )
    }
    | {
        "rename_asset_alias": Tool(
            "Set application display metadata for one existing verified asset.",
            Rename,
            Action,
            OPERATOR,
            Classification.CONFIRM,
            True,
            5,
            1,
        ),
        "run_discovery": Tool(
            "Run one configured read-only provider or all enabled read-only providers.",
            Discover,
            Action,
            OPERATOR,
            Classification.CONFIRM,
            True,
            300,
            MAX_PROVIDERS,
        ),
        "check_application": Tool(
            "Check one explicitly configured application health endpoint.",
            CheckIntegration,
            Action,
            OPERATOR,
            Classification.CONFIRM,
            True,
            6,
            1,
        ),
        "refresh_network_integration": Tool(
            "Refresh one supported explicitly configured network management integration.",
            CheckIntegration,
            Action,
            OPERATOR,
            Classification.CONFIRM,
            True,
            6,
            1,
        ),
    }
)


def definitions():
    # Keep schemas out of the dialogue byte budget. They contain reviewed static data only.
    return [
        dict(id=key, description=tool.description, arguments=tool.arguments.model_json_schema())
        for key, tool in TOOLS.items()
    ]


def validate(state, raw):
    candidate = InferenceCandidate.model_validate(raw)
    tool = TOOLS.get(candidate.tool)
    if not tool or tool.classification not in (Classification.READ, Classification.CONFIRM):
        raise ActionError("Unknown or disabled tool", 422)
    arguments = tool.arguments.model_validate(candidate.arguments)
    for value in arguments.model_dump().values():
        if isinstance(value, str) and safe_text(value, state) != value:
            raise ActionError("Tool arguments contain sensitive or invalid text", 422)
    return candidate.tool, tool, arguments


def require_operator(state):
    if not state.api_token or not state.api_token.get_secret_value().strip():
        raise ActionError("Operations authorization is unavailable", 403)


def require_write(state):
    require_operator(state)
    if state.settings.demo_enabled:
        raise ActionError("Assistant actions are disabled in simulation", 403)


def policy_id(key, policy):
    from uuid import NAMESPACE_URL, uuid5

    return uuid5(NAMESPACE_URL, repr(key) + policy.model_dump_json())


def discovery_targets(state, args: Discover, max_targets=MAX_PROVIDERS):
    service = state.discovery
    if args.selection == "one":
        keys = [(args.provider_id, args.provider_instance_id)]
    else:
        keys = sorted(
            (p.metadata.provider_id, p.provider_instance_id)
            for p in service.registry.list_providers()
            if DiscoveryMode.ACTIVE not in p.metadata.discovery_modes
            and service.enabled((p.metadata.provider_id, p.provider_instance_id))
        )
    if not 0 < len(keys) <= max_targets:
        raise ActionError("Select a configured provider or a smaller group", 422)
    policies = {}
    for key in keys:
        try:
            provider = service.registry.get(*key)
            if DiscoveryMode.ACTIVE in provider.metadata.discovery_modes:
                raise PermissionError
            policies[key] = service.policy(key)
            if any(safe_text(part, state) != part for part in key):
                raise PermissionError
        except (KeyError, PermissionError, ValueError):
            raise ActionError("Discovery provider unavailable or unauthorized", 403) from None
    return policies


def asset_target(repo, state, raw):
    catalog = repo.cached(state.catalog)
    try:
        key = UUID(raw)
    except ValueError:
        matches = [
            e
            for e in catalog.values()
            if raw.casefold() in (e.asset.name.casefold(), e.preview["display_name"].casefold())
        ]
    else:
        entry = catalog.get(key)
        matches = [entry] if entry else []
    if len(matches) != 1 or matches[0].passive or not matches[0].preview["editable"]:
        raise ActionError("Select one existing verified asset", 422)
    return matches[0]


def prepare(repo, state, conversation, key, args):
    require_write(state)
    now = utc_now()
    fields = {}
    if isinstance(args, Rename):
        entry = asset_target(repo, state, args.target)
        asset = str(entry.asset.id)
        name = DisplayName(alias=args.alias, revision=entry.preview["revision"])
        fields.update(
            arguments=dict(asset_id=asset, **name.model_dump()),
            targets=[asset],
            current_name=safe_text(entry.preview["display_name"], state)[:160],
            proposed_name=name.alias,
            description="Set asset display name",
            effect="Updates the dashboard display name for this asset.",
        )
    else:
        if key in ("check_application", "refresh_network_integration"):
            if state.settings.demo_enabled:
                raise ActionError("Integration checks are disabled in simulation", 403)
            kind, target = args.target.split(":", 1) if ":" in args.target else ("", "")
            valid_kind = "application" if key == "check_application" else "network"
            if kind != valid_kind or not target or safe_text(target, state) != target:
                raise ActionError("Select one configured integration", 422)
            if kind == "application":
                manager = state.monitor
                if target not in manager.latest:
                    raise ActionError("Configured application endpoint unavailable", 404)
            else:
                manager = state.management
                device = manager.devices.get(target)
                if not device or device.adapter in ("pfsense", "omada"):
                    raise ActionError("Configured network integration is unsupported", 403)
            fields.update(
                arguments=args.model_dump(),
                targets=[args.target],
                description="Check configured integration",
                effect=(
                    "Performs one bounded read-only check against the deployment-configured target."
                ),
            )
            return Action(
                id=uuid4(),
                conversation=conversation,
                tool=key,
                classification=Classification.CONFIRM,
                created_at=now,
                expires_at=now + timedelta(minutes=10),
                state="proposed",
                **fields,
            )
        policies = discovery_targets(state, args)
        fields.update(
            arguments=args.model_dump(),
            targets=[f"{p} / {i}" for p, i in policies],
            policy_ids=[policy_id(k, p) for k, p in policies.items()],
            scopes=[scope_description(policy) for policy in policies.values()],
            description="Run configured discovery",
            effect="Collects observations with read-only providers and updates inventory.",
        )
    return Action(
        id=uuid4(),
        conversation=conversation,
        tool=key,
        classification=Classification.CONFIRM,
        created_at=now,
        expires_at=now + timedelta(minutes=10),
        state="proposed",
        **fields,
    )


def scope_description(policy: Policy):
    return (
        "Configured read-only scope"
        + (
            f" · authorized: {', '.join(map(str, policy.scope.authorized_networks[:8]))}"
            if policy.scope.authorized_networks
            else ""
        )
        + (
            f" · excluded: {', '.join(map(str, policy.scope.excluded_networks[:8]))}"
            if policy.scope.excluded_networks
            else ""
        )
    )


def save(repo, action):
    repo.save_action(
        action.conversation,
        action.id,
        action.state,
        action.created_at.isoformat(),
        action.model_dump_json(),
    )
    return action


def expire(repo, actions):
    now = utc_now()
    for action in actions:
        if action.state == "proposed" and action.expires_at <= now:
            action.state = "expired"
            action.finished_at = now
            action.summary = "Confirmation window expired."
            save(repo, action)
    return actions


def history(repo, conversation):
    return expire(repo, [Action.model_validate(row) for row in repo.actions(conversation)])


async def read_tool(state, tool, args):
    require_operator(state)
    if args.run_id and tool.topic != "discovery":
        raise ActionError("Run ID is only supported by discovery results", 422)
    if args.asset_id and tool.topic not in ("assets", "kubernetes", "evidence"):
        raise ActionError("Asset ID is unsupported by this tool", 422)
    async with asyncio.timeout(tool.timeout):
        rows, gaps = await retrieve(
            state,
            args.query,
            topic=tool.topic,
            asset_id=args.asset_id,
            run=args.run_id,
        )
    return rows[: tool.max_targets], gaps


class Actions:
    """Only a confirmed database transition can schedule a bounded operation."""

    def __init__(self, state):
        self.state = state
        self.store = state.discovery.store
        self.tasks: set[asyncio.Task] = set()

    async def recover(self):
        def interrupt(repo):
            for row in repo.active_actions():
                action = Action.model_validate(row)
                self.finish(
                    repo,
                    action,
                    "failed",
                    "Execution interrupted. Inspect the target before retrying.",
                )

        await self.store.transact(interrupt)

    async def close(self):
        tasks = tuple(self.tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def decide(self, conversation, key, decision):
        require_write(self.state)
        token = self.state.api_token

        def transition(repo):
            row = repo.action(conversation, key)
            if row is None or repo.conversation(conversation) is None:
                return None
            [action] = expire(repo, [Action.model_validate(row)])
            if action.state != "proposed":
                return action
            tool = TOOLS.get(action.tool)
            if (
                not tool
                or action.classification != Classification.CONFIRM
                or tool.classification != action.classification
                or not tool.confirmation
                or tool.authorization != action.operator
            ):
                raise ActionError("Action execution disabled", 403)
            if decision == "approve" and len(repo.active_actions()) >= 8:
                raise ActionError("Assistant operations are busy. Retry shortly.", 503)
            action.state = "approved" if decision == "approve" else "rejected"
            action.decision, action.decided_at = decision, utc_now()
            if decision == "reject":
                action.finished_at = action.decided_at
            save(repo, action)
            return action, decision == "approve"

        # Keep the transition and scheduling paired even if the caller disconnects.
        async def decide_and_schedule():
            result = await self.store.transact(transition)
            if not isinstance(result, tuple):
                raise ActionError(
                    "Action missing or no longer proposed", 404 if result is None else 409
                )
            action, approved = result
            if approved:
                self.start(self.execute(action, token))
            return action

        return await asyncio.shield(self.start(decide_and_schedule()))

    def start(self, operation: Awaitable):
        task = asyncio.ensure_future(operation)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        task.add_done_callback(self.observe)
        return task

    @staticmethod
    def observe(task):
        if not task.cancelled():
            task.exception()

    @staticmethod
    def finish(repo, action, status, summary):
        action.state, action.finished_at, action.summary = status, utc_now(), summary
        save(repo, action)

    async def execute(self, action, token):
        try:
            require_write(self.state)
            if self.state.api_token != token:
                raise ActionError("Operations authorization changed", 403)
            tool = TOOLS[action.tool]
            action.state, action.started_at = "running", utc_now()
            await self.store.transact(lambda repo: save(repo, action))
            async with asyncio.timeout(tool.timeout):
                if action.tool == "rename_asset_alias":
                    await self.store.transact(lambda repo: self.rename(repo, action, token))
                elif action.tool == "run_discovery":
                    await self.discover(action, token)
                elif action.tool in ("check_application", "refresh_network_integration"):
                    await self.check_integration(action, token)
                else:
                    raise ActionError("Action execution disabled", 403)
        except asyncio.CancelledError:
            await self.fail(action, "Execution interrupted. Inspect the target before retrying.")
            raise
        except (ActionError, Busy, PermissionError, TimeoutError) as exc:
            summary = (
                str(exc)
                if isinstance(exc, ActionError)
                else "A discovery provider is busy."
                if isinstance(exc, Busy)
                else "Action timed out. Check the target and any recorded runs."
                if isinstance(exc, TimeoutError)
                else "Discovery authorization changed."
            )
            await self.fail(action, summary)
        except Exception:
            await self.fail(action, "Application service could not verify a successful result.")

    async def fail(self, action, summary):
        def apply(repo):
            row = repo.action(action.conversation, action.id)
            if row and row["state"] in ("approved", "running"):
                self.finish(repo, Action.model_validate(row), "failed", summary)

        await self.store.transact(apply)

    def rename(self, repo, action, token):
        require_write(self.state)
        if self.state.api_token != token:
            raise ActionError("Operations authorization changed", 403)
        asset = UUID(action.arguments["asset_id"])
        entry = asset_target(repo, self.state, str(asset))
        if safe_text(entry.preview["display_name"], self.state)[:160] != action.current_name:
            raise ActionError("Display name changed. Request a fresh proposal.")
        update = DisplayName(alias=action.arguments["alias"], revision=action.arguments["revision"])
        result = save_display_name(repo, self.state.catalog, asset, update)
        if not result:
            raise ActionError("Asset identity or alias revision changed. Request a fresh proposal.")
        self.finish(repo, action, "succeeded", f"Display name saved at revision {result.revision}.")

    async def discover(self, action, token):
        require_write(self.state)
        if self.state.api_token != token:
            raise ActionError("Operations authorization changed", 403)
        service = self.state.discovery
        policies = discovery_targets(self.state, Discover.model_validate(action.arguments))
        if [policy_id(k, p) for k, p in policies.items()] != action.policy_ids:
            raise ActionError("Discovery configuration changed. Request a fresh proposal.")
        action.run_ids = service.request_batch(policies)
        await self.store.transact(lambda repo: save(repo, action))
        await asyncio.gather(*(service.wait(run) for run in action.run_ids))

        def finish(repo):
            now = utc_now()
            action.evidence = [
                evidence
                for run in action.run_ids
                for evidence in runs(repo, self.state, now, run=run)
            ]
            outcomes = [e.facts[0].removeprefix("Run status: ") for e in action.evidence]
            success = len(outcomes) == len(action.run_ids) and all(o == "success" for o in outcomes)
            counts = ", ".join(f"{outcomes.count(o)} {o}" for o in sorted(set(outcomes)))
            if len(outcomes) < len(action.run_ids):
                counts = (counts + ", ").lstrip(
                    ", "
                ) + f"{len(action.run_ids) - len(outcomes)} unavailable"
            self.finish(
                repo, action, "succeeded" if success else "failed", f"Discovery runs: {counts}."
            )

        await self.store.transact(finish)

    async def check_integration(self, action, token):
        require_write(self.state)
        if self.state.api_token != token:
            raise ActionError("Operations authorization changed", 403)
        kind, target = action.arguments["target"].split(":", 1)
        if action.tool == "check_application" and kind == "application":
            report = await self.state.monitor.check(target)
            if not report.available:
                raise ActionError("Configured application check was unavailable.")
            summary = "Configured application check completed."
        elif action.tool == "refresh_network_integration" and kind == "network":
            device = self.state.management.devices.get(target)
            if not device or device.adapter in ("pfsense", "omada"):
                raise ActionError("Configured network integration is unsupported", 403)
            report = await self.state.management.refresh(target)
            if report["state"] != "observed":
                raise ActionError("Configured network integration is unavailable.")
            summary = "Configured network refresh completed."
        else:
            raise ActionError("Integration target changed. Request a fresh proposal.", 409)
        await self.store.transact(lambda repo: self.finish(repo, action, "succeeded", summary))
