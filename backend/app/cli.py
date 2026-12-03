"""Operational CLI for initial setup and approved knowledge content."""
import argparse
import getpass
import os
import sys
from uuid import uuid4

from alembic import command
from alembic.config import Config
from qdrant_client import QdrantClient, models
from sqlalchemy import select, update

from app.auth.service import hash_password
from app.db.models import (
    Conversation,
    Document,
    DocumentGrant,
    DocumentVersion,
    Group,
    Membership,
    User,
)
from app.db.session import session_factory
from app.knowledge.indexer import COLLECTION, build_index
from app.models.gateway import LocalModelGateway


def seed_demo(tenant: str, username: str, password: str, *, include_bob: bool = True) -> None:
    """Optional local sample; production data is populated outside this phase."""
    with session_factory()() as db:
        if db.scalar(select(User).where(User.tenant_id == tenant, User.username == username)):
            print("demo tenant already seeded")
            return
        user = User(id=str(uuid4()), tenant_id=tenant, username=username,
                    password_hash=hash_password(password), active=True)
        second = (User(id=str(uuid4()), tenant_id=tenant, username="bob",
                       password_hash=hash_password(password), active=True) if include_bob else None)
        group = Group(id=str(uuid4()), tenant_id=tenant, name="Finance")
        second_group = Group(id=str(uuid4()), tenant_id=tenant, name="Engineering")
        document = Document(id=f"demo-{tenant}-travel", tenant_id=tenant, title="Travel policy")
        version = DocumentVersion(id=str(uuid4()), document_id=document.id, number=1,
                                  status="published", body="Domestic hotel reimbursement limit is 500 CNY per night. Submit an invoice within 30 days.")
        document.current_version_id = version.id
        restricted = Document(id=f"demo-{tenant}-finance", tenant_id=tenant, title="Finance approval limits")
        restricted_version = DocumentVersion(id=str(uuid4()), document_id=restricted.id, number=1,
                                             status="published", body="Only Finance may approve reimbursements above 2000 CNY.")
        restricted.current_version_id = restricted_version.id
        db.add_all([user, group, second_group, document, restricted] + ([second] if second else []))
        db.flush()
        db.add_all([version, restricted_version,
                    Membership(user_id=user.id, group_id=group.id),
                    DocumentGrant(document_id=document.id, group_id=group.id),
                    DocumentGrant(document_id=document.id, group_id=second_group.id),
                    DocumentGrant(document_id=restricted.id, group_id=group.id)]
                   + ([Membership(user_id=second.id, group_id=second_group.id)] if second else []))
        db.commit()
    print(f"seeded tenant={tenant} users={username}{',bob' if second else ''}")


def index_tenant(tenant: str) -> None:
    models = LocalModelGateway.from_env()
    with session_factory()() as db:
        count = build_index(db, QdrantClient(url=os.environ["QDRANT_URL"]), models,
                            tenant, os.environ["EMBEDDING_VERSION"])
    print(f"indexed {count} chunks")


def prompt_initial_credentials() -> tuple[str, str, str]:
    if not sys.stdin.isatty():
        raise SystemExit("Run init in an interactive terminal so the password can be entered securely.")
    tenant = input("Enterprise ID [acme]: ").strip() or "acme"
    username = input("Username [admin]: ").strip() or "admin"
    if len(tenant) > 64 or len(username) > 120:
        raise SystemExit("Enterprise ID or username is too long.")
    password = getpass.getpass("Password [123456]: ") or "123456"
    if len(password) < 6:
        raise SystemExit("Password must contain at least 6 characters.")
    if password != (getpass.getpass("Confirm password [123456]: ") or "123456"):
        raise SystemExit("Passwords do not match.")
    return tenant, username, password


def prompt_credential_reset() -> tuple[str, str, str, str, str]:
    if not sys.stdin.isatty():
        raise SystemExit("Run reset-credentials in an interactive terminal to enter the new password securely.")
    old_tenant = input("Current enterprise ID: ").strip()
    old_username = input("Current username: ").strip()
    new_tenant = input("New enterprise ID: ").strip()
    new_username = input("New username: ").strip()
    if not old_tenant or not new_tenant or len(old_tenant) > 64 or len(new_tenant) > 64:
        raise SystemExit("Enter valid current and new enterprise IDs.")
    if not old_username or not new_username or len(old_username) > 120 or len(new_username) > 120:
        raise SystemExit("Enter valid current and new usernames.")
    password = getpass.getpass("New password: ")
    if len(password) < 6:
        raise SystemExit("Password must contain at least 6 characters.")
    if password != getpass.getpass("Confirm new password: "):
        raise SystemExit("Passwords do not match.")
    return old_tenant, old_username, new_tenant, new_username, password


def reset_credentials(
    old_tenant: str, old_username: str, new_tenant: str, new_username: str, password: str,
) -> None:
    with session_factory()() as db:
        user = db.scalar(select(User).where(
            User.tenant_id == old_tenant, User.username == old_username
        ))
        if user is None:
            raise SystemExit("Account not found; check the current enterprise ID and username.")
        if len(db.scalars(select(User.id).where(User.tenant_id == old_tenant).limit(2)).all()) != 1:
            raise SystemExit("This enterprise has multiple accounts; reset-credentials supports "
                             "only the single-account initial enterprise.")
        if new_tenant != old_tenant:
            for table in (User, Group, Document, Conversation):
                if db.scalar(select(table).where(table.tenant_id == new_tenant).limit(1)):
                    raise SystemExit("Target enterprise ID is already in use.")

        user.tenant_id = new_tenant
        user.username = new_username
        user.password_hash = hash_password(password)
        if new_tenant != old_tenant:
            for table in (Group, Document, Conversation):
                db.execute(update(table).where(table.tenant_id == old_tenant)
                           .values(tenant_id=new_tenant))
        db.flush()

        moved_vectors = False
        client = None
        if new_tenant != old_tenant:
            client = QdrantClient(url=os.environ["QDRANT_URL"])
            if client.collection_exists(COLLECTION):
                old_filter = models.Filter(must=[models.FieldCondition(
                    key="tenant_id", match=models.MatchValue(value=old_tenant)
                )])
                new_filter = models.Filter(must=[models.FieldCondition(
                    key="tenant_id", match=models.MatchValue(value=new_tenant)
                )])
                try:
                    client.set_payload(COLLECTION, {"tenant_id": new_tenant}, points=old_filter,
                                       wait=True)
                    moved_vectors = True
                except Exception:
                    client.set_payload(COLLECTION, {"tenant_id": old_tenant}, points=new_filter,
                                       wait=True)
                    raise
        try:
            db.commit()
        except Exception:
            db.rollback()
            if moved_vectors and client is not None:
                client.set_payload(COLLECTION, {"tenant_id": old_tenant}, points=new_filter,
                                   wait=True)
            raise

    print(f"Credentials reset. Log in with enterprise {new_tenant!r} and username {new_username!r}.")


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    seed = sub.add_parser("seed-demo")
    seed.add_argument("--tenant", default="acme")
    seed.add_argument("--username", default="admin")
    seed.add_argument("--password", required=True)
    index = sub.add_parser("index")
    index.add_argument("--tenant", required=True)
    sub.add_parser("seed-evaluation", help="migrate and index the fixed evaluation corpus")
    sub.add_parser("init", help="migrate and create the first account with sample documents")
    sub.add_parser("reset-credentials", help="reset the initial enterprise ID, username, and password")
    args = parser.parse_args()
    if args.command == "seed-demo":
        seed_demo(args.tenant, args.username, args.password)
    elif args.command == "seed-evaluation":
        from app.evaluation.fixture import TENANT, seed_fixture
        command.upgrade(Config("alembic.ini"), "head")
        with session_factory()() as db:
            seed_fixture(db)
        index_tenant(TENANT)
    elif args.command == "init":
        command.upgrade(Config("alembic.ini"), "head")
        with session_factory()() as db:
            if db.scalar(select(User.id).limit(1)) is not None:
                print("An account already exists; init skipped account setup and indexing.")
                print("To reset login credentials, run:")
                print("docker compose exec api python -m app.cli reset-credentials")
                print("Use the index command to rebuild knowledge if needed.")
                return
        tenant, username, password = prompt_initial_credentials()
        seed_demo(tenant, username, password, include_bob=False)
        index_tenant(tenant)
        print(f"Initialization complete. Log in with enterprise {tenant!r} and username {username!r}.")
    elif args.command == "reset-credentials":
        reset_credentials(*prompt_credential_reset())
    else:
        index_tenant(args.tenant)


if __name__ == "__main__":
    main()
