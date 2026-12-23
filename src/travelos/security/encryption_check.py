"""Verify that every field declared as encrypted is encrypted at rest.

The ORM decrypts transparently on read, so a normal query cannot tell an
encrypted value from plaintext. This checker bypasses the type decorators with
raw SQL and inspects the stored text directly: every non-null value in an
``EncryptedString``/``EncryptedDate`` column must carry the ``enc:v1:`` prefix
and decrypt with the active key. Dates must decode to ISO dates.

Findings name the table, column, row id and reason only; values and
ciphertext are never printed.
"""

from __future__ import annotations

import argparse
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

# Import every module that registers tables so Base.metadata is complete.
import travelos.accounting.models
import travelos.ads.models
import travelos.analytics.models
import travelos.approval.models
import travelos.billing.models
import travelos.booking.models
import travelos.channels.models
import travelos.conversation.models
import travelos.core.models
import travelos.crm.models
import travelos.documents.models
import travelos.inquiry.models
import travelos.leads.models
import travelos.llm.models
import travelos.manager.models
import travelos.market.models
import travelos.market.records
import travelos.marketing.models
import travelos.observability.models
import travelos.outreach.models
import travelos.packages.models
import travelos.packages.records
import travelos.payments.models
import travelos.postsales.models
import travelos.pricing.models
import travelos.pricing.records
import travelos.privacy.models
import travelos.quotes.models
import travelos.quotes.records
import travelos.seo.models
import travelos.shadow.models
import travelos.social.models
import travelos.suppliers.models
import travelos.suppliers.records
import travelos.support.models
import travelos.workflow.models  # noqa: F401
from travelos.core.config import get_settings
from travelos.core.db import Base, build_engine
from travelos.core.errors import EncryptionError
from travelos.security.encryption import (
    ENCRYPTED_PREFIX,
    EncryptedDate,
    EncryptedString,
    EncryptionService,
    default_key_provider,
)


@dataclass(frozen=True, slots=True)
class EncryptionFinding:
    table: str
    column: str
    row_id: str
    reason: str

    def __str__(self) -> str:
        return f"{self.table}.{self.column} row={self.row_id}: {self.reason}"


@dataclass(frozen=True, slots=True)
class EncryptionCheckReport:
    columns_checked: int
    rows_checked: int
    findings: tuple[EncryptionFinding, ...]

    @property
    def ok(self) -> bool:
        return not self.findings


def encrypted_columns() -> list[tuple[str, str, type[EncryptedString] | type[EncryptedDate]]]:
    columns: list[tuple[str, str, type[EncryptedString] | type[EncryptedDate]]] = []
    for table in Base.metadata.sorted_tables:
        for column in table.columns:
            if isinstance(column.type, EncryptedString):
                columns.append((table.name, column.name, EncryptedString))
            elif isinstance(column.type, EncryptedDate):
                columns.append((table.name, column.name, EncryptedDate))
    return columns


@contextmanager
def _connection(source: Engine | Connection) -> Iterator[Connection]:
    if isinstance(source, Engine):
        connection = source.connect()
        try:
            yield connection
        finally:
            connection.close()
    else:
        yield source


def check_encryption(source: Engine | Connection) -> EncryptionCheckReport:
    service = EncryptionService(default_key_provider())
    findings: list[EncryptionFinding] = []
    columns = encrypted_columns()
    rows_checked = 0
    with _connection(source) as connection:
        for table_name, column_name, column_type in columns:
            table_ident = table_name.replace('"', '""')
            column_ident = column_name.replace('"', '""')
            statement = text(
                f'SELECT id::text AS row_id, "{column_ident}" AS value '
                f'FROM "{table_ident}" WHERE "{column_ident}" IS NOT NULL'
            )
            for row in connection.execute(statement).mappings():
                rows_checked += 1
                row_id = str(row["row_id"])
                value = row["value"]
                if not isinstance(value, str):
                    findings.append(
                        EncryptionFinding(table_name, column_name, row_id, "not_ciphertext_text")
                    )
                    continue
                if not value.startswith(ENCRYPTED_PREFIX):
                    findings.append(
                        EncryptionFinding(table_name, column_name, row_id, "missing_prefix")
                    )
                    continue
                try:
                    plaintext = service.decrypt(value)
                except EncryptionError:
                    findings.append(
                        EncryptionFinding(table_name, column_name, row_id, "decrypt_failed")
                    )
                    continue
                if column_type is EncryptedDate:
                    try:
                        date.fromisoformat(plaintext)
                    except ValueError:
                        findings.append(
                            EncryptionFinding(table_name, column_name, row_id, "invalid_date")
                        )
    return EncryptionCheckReport(
        columns_checked=len(columns),
        rows_checked=rows_checked,
        findings=tuple(findings),
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify encrypted fields are ciphertext at rest.")
    parser.add_argument("--database-url", default=None)
    args = parser.parse_args(argv)
    settings = get_settings()
    engine = build_engine(args.database_url or settings.effective_database_url)
    try:
        report = check_encryption(engine)
    finally:
        engine.dispose()
    for finding in report.findings:
        print(str(finding))
    print(
        f"checked {report.columns_checked} encrypted column(s), "
        f"{report.rows_checked} value(s); {len(report.findings)} finding(s)"
    )
    return 0 if report.ok else 1


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())


__all__ = [
    "EncryptionCheckReport",
    "EncryptionFinding",
    "check_encryption",
    "encrypted_columns",
    "main",
]
