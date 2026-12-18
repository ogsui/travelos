"""Ops service: idempotent alert records and mock rehearsals."""

from __future__ import annotations

from collections.abc import Mapping
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from travelos.core.audit import Actor, AuditWriter
from travelos.core.db import DEFAULT_TENANT_ID
from travelos.observability.adapters import (
    BackupPort,
    DeployPort,
    backup,
    deployer,
)
from travelos.observability.alerts import evaluate_alerts as evaluate_rules
from travelos.observability.models import OpsAlert, OpsDrill


class OpsService:
    def __init__(
        self,
        db: Session,
        *,
        tenant_id: UUID = DEFAULT_TENANT_ID,
        audit: AuditWriter | None = None,
        backup_adapter: BackupPort | None = None,
        deploy_adapter: DeployPort | None = None,
    ) -> None:
        self._db = db
        self._tenant_id = tenant_id
        self._audit = audit or AuditWriter()
        # Only rehearsals need adapters; other jobs must not fail because
        # hosting/backup config is absent.
        self._backup = backup_adapter
        self._deploy = deploy_adapter

    def evaluate_alerts(self, thresholds: Mapping[str, int], metrics: Mapping[str, int]) -> int:
        created = 0
        for alert in evaluate_rules(thresholds, metrics):
            existing = self._db.execute(
                select(OpsAlert.id).where(
                    OpsAlert.tenant_id == self._tenant_id,
                    OpsAlert.kind == alert.kind,
                    OpsAlert.status == "open",
                )
            ).scalar_one_or_none()
            if existing is not None:
                continue
            row = OpsAlert(
                tenant_id=self._tenant_id,
                kind=alert.kind,
                severity=alert.severity,
                status="open",
                reason_codes=list(alert.reason_codes),
                metric_snapshot={
                    "value": alert.metric_value,
                    "threshold": alert.threshold,
                },
            )
            self._db.add(row)
            self._db.flush()
            self._audit.record(
                self._db,
                action="ops.alert_raised",
                actor=Actor.system(),
                subject_type="ops_alert",
                subject_id=row.id,
                after={"kind": row.kind, "reason_codes": list(row.reason_codes)},
            )
            created += 1
        self._db.flush()
        return created

    def restore_drill(self, snapshot_name: str) -> OpsDrill:
        adapter = self._backup if self._backup is not None else backup(False)
        snapshot = adapter.create(snapshot_name)
        if not adapter.verify(snapshot):
            raise ValueError("backup verification failed")
        adapter.restore(snapshot)
        return self._record_drill(
            kind="backup_restore",
            digest=snapshot,
            external_ref=f"restored:{snapshot}",
            role="system",
        )

    def rollback_rehearsal(self, plan_key: str, *, role: str) -> OpsDrill:
        adapter = self._deploy if self._deploy is not None else deployer(False)
        external_ref = adapter.rollback(plan_key, role=role)
        return self._record_drill(
            kind="rollback",
            digest=f"rollback:{plan_key}",
            external_ref=external_ref,
            role=role,
        )

    def _record_drill(self, *, kind: str, digest: str, external_ref: str, role: str) -> OpsDrill:
        existing = self._db.execute(
            select(OpsDrill).where(
                OpsDrill.tenant_id == self._tenant_id,
                OpsDrill.kind == kind,
                OpsDrill.digest == digest,
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing
        row = OpsDrill(
            tenant_id=self._tenant_id,
            kind=kind,
            digest=digest,
            status="passed",
            external_ref=external_ref,
            performed_by_role=role,
        )
        self._db.add(row)
        self._db.flush()
        self._audit.record(
            self._db,
            action="ops.drill_recorded",
            actor=Actor.system(),
            subject_type="ops_drill",
            subject_id=row.id,
            after={"kind": kind, "status": row.status, "role": role},
        )
        self._db.flush()
        return row


__all__ = ["OpsService"]
