"""CI verification of migrations and encryption at rest on a real PostgreSQL DB.

Runs an upgrade -> encrypted-row seed -> encryption check -> downgrade -> upgrade
roundtrip. All seeded data is obviously synthetic.
"""

from __future__ import annotations

import argparse
import os
import tempfile
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from travelos.channels.models import Conversation, Message
from travelos.conversation.models import ConversationHandoff
from travelos.core.db import build_engine, build_session_factory
from travelos.core.models import HumanTask, User
from travelos.crm.models import Contact, Customer, Traveller
from travelos.inquiry.models import Inquiry, MessageDraft
from travelos.resources import in_source_checkout, resource_path
from travelos.security.encryption_check import check_encryption

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


def _alembic_config(url: str) -> Config:
    root = resource_path("migrations").parent if in_source_checkout() else None
    ini = root / "alembic.ini" if root is not None and (root / "alembic.ini").is_file() else None
    config = Config(str(ini)) if ini is not None else Config()
    config.set_main_option("script_location", str(resource_path("migrations")))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    config.attributes["configure_logger"] = False
    return config


def _seed_encrypted_rows(db: Session) -> None:
    suffix = uuid4().hex[:8]
    owner = User(
        email=f"dbcheck-{suffix}@example.test",
        password_hash="synthetic-hash",
        role="owner",
        mfa_secret="JBSWY3DPEHPK3PXP",
    )
    db.add(owner)
    db.flush()

    customer = Customer(customer_type="family", display_name="Synthetic DB Check Family")
    db.add(customer)
    db.flush()
    contact = Contact(
        customer_id=customer.id,
        channel="whatsapp",
        value="+919000000001",
        is_primary=True,
        language="en",
    )
    db.add(contact)
    db.add(
        Traveller(
            customer_id=customer.id,
            full_name_as_passport="SYNTHETIC DB CHECK",
            dob=datetime(1985, 1, 1).date(),
            gender="F",
            passport_no="F7000123",
            passport_expiry=datetime(2030, 1, 1).date(),
            nationality="IN",
            is_minor=False,
        )
    )
    db.flush()

    conversation = Conversation(
        customer_id=customer.id,
        contact_id=contact.id,
        channel="whatsapp",
        external_thread_id=f"synthetic-dbcheck-thread-{suffix}",
        last_inbound_at=NOW,
    )
    db.add(conversation)
    db.flush()
    db.add(
        Message(
            conversation_id=conversation.id,
            direction="inbound",
            channel="whatsapp",
            body="Synthetic DB check message body",
            external_id=f"synthetic-dbcheck-msg-{suffix}",
            occurred_at=NOW,
        )
    )
    inquiry = Inquiry(customer_id=customer.id, conversation_id=conversation.id)
    db.add(inquiry)
    db.flush()
    db.add(
        MessageDraft(
            inquiry_id=inquiry.id,
            conversation_id=conversation.id,
            contact_id=contact.id,
            channel="whatsapp",
            body="Synthetic DB check draft body",
            question_codes=["trip_type"],
        )
    )
    task = HumanTask(task_type="handoff.test", title="Synthetic DB check handoff")
    db.add(task)
    db.flush()
    db.add(
        ConversationHandoff(
            inquiry_id=inquiry.id,
            conversation_id=conversation.id,
            human_task_id=task.id,
            triggers=["complaint"],
            summary="Synthetic DB check handoff summary",
        )
    )
    db.flush()


def verify_database(url: str) -> dict[str, Any]:
    """Run the full migration and encrypted-column verification against ``url``."""

    config = _alembic_config(url)
    command.upgrade(config, "head")
    engine = build_engine(url)
    try:
        with build_session_factory(engine)() as db:
            _seed_encrypted_rows(db)
            db.commit()
        report = check_encryption(engine)
    finally:
        engine.dispose()

    command.downgrade(config, "base")
    command.upgrade(config, "head")
    engine = build_engine(url)
    try:
        tables = len(inspect(engine).get_table_names())
    finally:
        engine.dispose()

    return {
        "ok": report.ok and tables > 40,
        "columns_checked": report.columns_checked,
        "rows_checked": report.rows_checked,
        "findings": [str(finding) for finding in report.findings],
        "tables": tables,
        "migration_roundtrip": tables > 40,
    }


@contextmanager
def _target_database(database_url: str | None) -> Iterator[str]:
    if database_url:
        yield database_url
        return
    if os.environ.get("DATABASE_URL"):
        from travelos.core.config import get_settings

        yield get_settings().effective_database_url
        return
    try:
        import pgserver
    except ImportError as exc:
        print(
            "db-check requires --database-url or the dev extra (pgserver) "
            "for an embedded PostgreSQL server"
        )
        raise SystemExit(2) from exc

    with tempfile.TemporaryDirectory(prefix="travelos-dbcheck-") as directory:
        server = pgserver.get_server(str(Path(directory) / "data"))  # type: ignore[attr-defined]
        base = server.get_uri().replace("postgresql://", "postgresql+psycopg://", 1)
        name = f"travelos_dbcheck_{uuid4().hex[:12]}"
        admin = create_engine(base, isolation_level="AUTOCOMMIT")
        try:
            with admin.connect() as connection:
                connection.execute(text(f'CREATE DATABASE "{name}"'))
            yield make_url(base).set(database=name).render_as_string(hide_password=False)
        finally:
            with admin.connect() as connection:
                connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
            admin.dispose()
            server.cleanup()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", default=None)
    args = parser.parse_args(argv)

    with _target_database(args.database_url) as url:
        result = verify_database(url)
    for finding in result["findings"]:
        print(finding)
    print(
        f"checked {result['columns_checked']} encrypted column(s), "
        f"{result['rows_checked']} value(s), {result['tables']} tables after "
        f"upgrade/downgrade/upgrade; {len(result['findings'])} finding(s)"
    )
    return 0 if result["ok"] else 1


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
