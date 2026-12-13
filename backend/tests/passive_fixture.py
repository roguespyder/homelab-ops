"""Documentation ranges and fictional links only. Never invoke a live collector."""

from unittest.mock import AsyncMock, patch

from app.discovery.execution import DiscoveryContext
from app.discovery.providers import interfaces, neighbors, routes

LINKS = [
    {
        "ifname": "alpha",
        "ifindex": 1,
        "address": "02:00:00:00:00:01",
        "addr_info": [
            {"family": "inet", "local": "192.0.2.5", "prefixlen": 24},
            {"family": "inet6", "local": "fe80::5", "prefixlen": 64},
        ],
    },
    {
        "ifname": "beta",
        "ifindex": 2,
        "addr_info": [{"family": "inet", "local": "198.51.100.5", "prefixlen": 30}],
    },
    {
        "ifname": "loop",
        "ifindex": 3,
        "flags": ["LOOPBACK"],
        "addr_info": [{"family": "inet", "local": "127.0.0.1", "prefixlen": 8}],
    },
]
ROUTES4 = [
    {"dst": "default", "dev": "alpha", "gateway": "192.0.2.1", "metric": 10},
    {"dst": "192.0.2.0/24", "dev": "alpha", "scope": "link"},
    {"dst": "203.0.113.0/24", "type": "blackhole"},
]
ROUTES6 = [{"dst": "default", "dev": "alpha", "gateway": "fe80::1"}]


def cache(last):
    return [
        {"dev": "alpha", "dst": "192.0.2.9", "lladdr": f"00:11:22:00:00:0{last}", "state": "STALE"},
        {"dev": "alpha", "dst": "fe80::1", "state": "REACHABLE"},
        {"dev": "beta", "dst": "fe80::1", "state": "STALE"},
        {"dev": "alpha", "dst": "192.0.2.255"},
        {"dev": "beta", "dst": "198.51.100.7"},
        {"dev": "alpha", "dst": "ff02::1"},
        {"dev": "alpha", "dst": "0.0.0.0"},
    ]


async def seed(store):
    for module, provider, snapshots in [
        (interfaces, interfaces.Interfaces(), [LINKS]),
        (routes, routes.Routes(), [ROUTES4, ROUTES6]),
        (neighbors, neighbors.Neighbors(), [cache(1)]),
        (neighbors, neighbors.Neighbors(), [cache(2)]),
        (neighbors, neighbors.Neighbors(), [cache(2)]),
    ]:
        context = DiscoveryContext(
            provider_id=provider.metadata.provider_id, provider_instance_id="local"
        )
        with (
            patch.object(module, "collect", AsyncMock(side_effect=snapshots)),
            patch.object(interfaces, "kind", return_value="fixture"),
        ):
            result = await provider.discover(context)
        assert not result.errors

        def persist(repo, result=result):
            repo.record(result)
            for event in result.observations:
                repo.append(event)

        await store.transact(persist)
