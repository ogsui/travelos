"""Mock backup and deploy ports with fail-closed configuration.

No host, cloud account, backup bucket, credential store or budget was supplied.
`TODO(owner)`: hosting choice and budget, backup destination/retention, who may
approve a production deploy and who performs rollback. No real file, host or
cloud API is touched.
"""

from __future__ import annotations

import hashlib
from typing import Protocol


class BackupConfigError(RuntimeError):
    """Backup destination is not configured; fail closed."""


class DeployConfigError(RuntimeError):
    """Hosting is not configured; fail closed."""


class BackupPort(Protocol):
    restores: dict[str, str]

    def create(self, name: str) -> str: ...

    def verify(self, snapshot: str) -> bool: ...

    def restore(self, snapshot: str) -> str: ...


class MockBackup:
    name = "mock"

    def __init__(self) -> None:
        self.restores: dict[str, str] = {}

    def create(self, name: str) -> str:
        if not name.strip():
            raise ValueError("snapshot name is required")
        digest = hashlib.sha256(name.encode("utf-8")).hexdigest()[:16]
        return f"mock-backup:{digest}"

    def verify(self, snapshot: str) -> bool:
        return snapshot.startswith("mock-backup:") and len(snapshot) == 28

    def restore(self, snapshot: str) -> str:
        if not self.verify(snapshot):
            raise ValueError("snapshot did not verify")
        if snapshot not in self.restores:
            self.restores[snapshot] = snapshot
        return self.restores[snapshot]


class DeployPort(Protocol):
    def deploy(self, plan_key: str, *, role: str) -> str: ...

    def rollback(self, plan_key: str, *, role: str) -> str: ...


class MockDeploy:
    name = "mock"

    def deploy(self, plan_key: str, *, role: str) -> str:
        _require_owner(role)
        if len(plan_key) < 8:
            raise ValueError("plan key is required")
        return f"deploy:mock:{plan_key}"

    def rollback(self, plan_key: str, *, role: str) -> str:
        _require_owner(role)
        if len(plan_key) < 8:
            raise ValueError("plan key is required")
        return f"rollback:mock:{plan_key}"


def _require_owner(role: str) -> None:
    if role not in {"owner", "admin"}:
        raise ValueError("owner or admin role required")


def backup(enabled: bool) -> BackupPort:
    if not enabled:
        raise BackupConfigError(
            "NEEDS_CONFIG: a backup destination, retention policy and restore "
            "authorization are required before a real backup can run"
        )
    return MockBackup()


def deployer(enabled: bool) -> DeployPort:
    if not enabled:
        raise DeployConfigError(
            "NEEDS_CONFIG: a hosting choice, budget and deploy credentials are "
            "required before a real deployment can run"
        )
    return MockDeploy()
