"""Disposable Compose acceptance. No operator files or external discovery."""

import base64
import hashlib
import json
import os
import secrets
import socket
import subprocess
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

project = "opscheck" + secrets.token_hex(8)
docker = ["docker", "--host", "unix:///var/run/docker.sock"]
compose = [
    *docker,
    "compose",
    "--env-file",
    "/dev/null",
    "-p",
    project,
    "-f",
    "compose.yaml",
]


def run(*args):
    return subprocess.check_output(args, env=env, text=True).strip()


with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    sandbox = root / "config"
    sandbox.mkdir()
    (sandbox / "telemetry.json").write_text(
        '[{"id":"mock","name":"Synthetic","endpoint":"http://127.0.0.1:18999"}]'
    )
    password = secrets.token_hex(32)
    token = secrets.token_hex(32)
    for key, value in [("api_token", token), ("browser_password", password)]:
        file = root / key
        file.write_text(value)
        file.chmod(0o444)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    env = dict(
        os.environ,
        OPS_PACKAGE_CONFIG=str(sandbox),
        OPS_PACKAGE_SECRETS=folder,
        OPS_PACKAGE_PORT=str(port),
        OPS_PACKAGE_DEMO="true",
    )
    base = f"http://127.0.0.1:{port}"
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    restore_compose = None

    def api(path, body=None):
        headers = {
            "Authorization": "Basic "
            + base64.b64encode(("operator:" + password).encode()).decode(),
            "X-Ops": "1",
            "Origin": base,
            "Content-Type": "application/json",
        }
        request = urllib.request.Request(
            base + "/api/v1/" + path,
            headers=headers,
            data=json.dumps(body).encode() if body else None,
        )
        with client.open(request, timeout=5) as response:
            data = response.read()
            assert token.encode() not in data and password.encode() not in data
            return json.loads(data)

    try:
        run(*compose, "config", "--quiet")
        subprocess.run([*compose, "build"], env=env, check=True)
        start = time.monotonic()
        run(*compose, "up", "-d", "--wait", "--wait-timeout", "90")
        print("startup seconds", round(time.monotonic() - start, 2), flush=True)
        ids = []
        for name in ("frontend", "backend"):
            cid = run(*compose, "ps", "-q", name)
            ids.append(cid)
            meta = json.loads(run(*docker, "inspect", cid))[0]
            assert meta["Config"]["User"].split(":")[0] not in ("0", "root", "")
            assert (
                meta["HostConfig"]["ReadonlyRootfs"]
                and meta["State"]["Health"]["Status"] == "healthy"
            )
            if name == "backend":
                assert any(
                    m["Destination"] == "/config" and not m["RW"]
                    for m in meta["Mounts"]
                )
                assert not meta["HostConfig"]["PortBindings"]
            image = meta["Image"]
            history = run(*docker, "history", "--no-trunc", image)
            assert token not in history and password not in history
            print(
                name,
                "bytes",
                run(*docker, "image", "inspect", "--format", "{{.Size}}", image),
            )
        print(
            run(
                *docker,
                "stats",
                "--no-stream",
                "--format",
                "{{.Name}} {{.MemUsage}} {{.CPUPerc}}",
                *ids,
            )
        )
        try:
            client.open(base + "/api/v1/inventory/assets", timeout=3)
            raise AssertionError
        except urllib.error.HTTPError as error:
            assert error.code == 401
        assert api("health")["simulated"]
        assert not api("telemetry/status")["sources"]
        run_id = api(
            "discovery/runs",
            {"provider_id": "simulated", "provider_instance_id": "example"},
        )["discovery_run_id"]
        for _ in range(30):
            if api("discovery/runs/" + run_id + "/status")["status"] == "success":
                break
            time.sleep(0.25)
        assert api("inventory/summary")["total"] == 6
        run(*compose, "stop")
        assert all(
            run(*docker, "inspect", "--format", "{{.State.ExitCode}}", cid)
            in ("0", "143")
            for cid in ids
        )
        backup = root / "backup"
        backup.mkdir(mode=0o700)
        run(*docker, "cp", ids[1] + ":/data/.", str(backup))
        config_digest = hashlib.sha256(
            (sandbox / "telemetry.json").read_bytes()
        ).digest()
        restore_compose = compose.copy()
        restore_compose[restore_compose.index("-p") + 1] = project + "restore"
        archive = root / "backup.tar"
        with tarfile.open(archive, "w") as bundle:
            for file in backup.iterdir():
                bundle.add(file, arcname=file.name)
        restore = (
            "import sys,tarfile; "
            "tarfile.open(fileobj=sys.stdin.buffer,mode='r|')"
            ".extractall('/data',filter='data')"
        )
        subprocess.run(
            [
                *restore_compose,
                "run",
                "--rm",
                "--no-deps",
                "-T",
                "backend",
                "python",
                "-c",
                restore,
            ],
            env=env,
            input=archive.read_bytes(),
            check=True,
        )
        run(*restore_compose, "up", "-d", "--wait", "--wait-timeout", "90")
        restored_backend = run(*restore_compose, "ps", "-q", "backend")
        run(
            *docker,
            "exec",
            restored_backend,
            "python",
            "-c",
            "import sqlite3; "
            "paths=('/data/demo.sqlite','/data/inventory.sqlite'); "
            "results=[sqlite3.connect(p).execute('PRAGMA integrity_check').fetchone()[0] "
            "for p in paths]; "
            "assert results == ['ok','ok'], results",
        )
        assert api("inventory/summary")["total"] == 6
        assert (
            hashlib.sha256((sandbox / "telemetry.json").read_bytes()).digest()
            == config_digest
        )
        run(*restore_compose, "down", "-v", "--rmi", "local")
        run(*compose, "up", "-d", "--wait", "--wait-timeout", "90")
        assert api("inventory/summary")["total"] == 6
        print(
            "demo restart, isolated restore, SQLite integrity and configuration recovery passed"
        )
        override = root / "fixture.json"
        override.write_text(
            json.dumps(
                {
                    "services": {
                        "backend": {
                            "environment": {
                                "OPS_DEMO_ENABLED": "false",
                                "OPS_TELEMETRY_FILE": "/config/telemetry.json",
                            }
                        }
                    }
                }
            )
        )
        run(*compose, "-f", str(override), "up", "-d", "--wait", "--wait-timeout", "90")
        assert not api("health")["simulated"]
        assert api("inventory/summary")["total"] == 0
        fixture = """
import json
from http.server import BaseHTTPRequestHandler,HTTPServer
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps({"status":"success","data":{"version":"3.0.0","result":[]}}).encode())
HTTPServer(("127.0.0.1",18999),Handler).serve_forever()
"""
        run(*compose, "exec", "-d", "backend", "python", "-c", fixture)
        time.sleep(1)
        source = api("telemetry/status")["sources"][0]
        assert source["connected"] and source["version"] == "3.0.0"
        print("synthetic telemetry passed")
    finally:
        if restore_compose:
            subprocess.run(
                [*restore_compose, "down", "-v", "--rmi", "local"],
                env=env,
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        run(*compose, "down", "-v", "--rmi", "local")
