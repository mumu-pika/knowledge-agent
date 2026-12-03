import pytest
from qdrant_client import QdrantClient, models
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import cli
from app.auth.service import authenticate
from app.db.models import Base, Conversation, Document, Group, User
from app.knowledge.indexer import build_index
from app.knowledge.retriever import search


class FakeEmbedder:
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [[1.0, 0.0] for _ in texts]

    def embed_query(self, text: str) -> list[float]:
        return [1.0, 0.0]


def test_initialization_creates_only_the_chosen_account_and_sample_documents(monkeypatch) -> None:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(cli, "session_factory", lambda: factory)

    cli.seed_demo("example", "owner", "chosen-password", include_bob=False)
    cli.seed_demo("example", "owner", "chosen-password", include_bob=False)

    with factory() as db:
        users = db.scalars(select(User).where(User.tenant_id == "example")).all()
        assert [user.username for user in users] == ["owner"]
        assert authenticate(db, "example", "owner", "chosen-password") is not None
        assert len(db.scalars(select(Document).where(Document.tenant_id == "example")).all()) == 2


def test_initial_credentials_are_prompted_and_confirmed_without_echo(monkeypatch) -> None:
    entries = iter(["mycompany", "admin", "mycompany", "admin"])
    hidden = iter(["secret123", "secret123"])
    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _prompt: next(entries))
    monkeypatch.setattr(cli.getpass, "getpass", lambda _prompt: next(hidden))
    assert cli.prompt_initial_credentials() == ("mycompany", "admin", "secret123")

    hidden = iter(["secret123", "different"])
    with pytest.raises(SystemExit, match="Passwords do not match"):
        cli.prompt_initial_credentials()


def test_initial_credentials_have_local_demo_defaults(monkeypatch) -> None:
    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _prompt: "")
    monkeypatch.setattr(cli.getpass, "getpass", lambda _prompt: "")

    assert cli.prompt_initial_credentials() == ("acme", "admin", "123456")


def test_init_skips_prompt_and_index_when_account_exists(monkeypatch, capsys) -> None:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    factory = sessionmaker(engine, expire_on_commit=False)
    indexed: list[str] = []
    monkeypatch.setattr(cli, "session_factory", lambda: factory)
    monkeypatch.setattr(cli.command, "upgrade", lambda _config, _target: Base.metadata.create_all(engine))
    monkeypatch.setattr(cli, "prompt_initial_credentials", lambda: ("example", "owner", "secret123"))
    monkeypatch.setattr(cli, "index_tenant", indexed.append)
    monkeypatch.setattr(cli.sys, "argv", ["cli", "init"])

    cli.main()
    monkeypatch.setattr(cli, "prompt_initial_credentials", lambda: pytest.fail("init prompted again"))
    cli.main()

    with factory() as db:
        assert len(db.scalars(select(User).where(User.tenant_id == "example")).all()) == 1
        assert authenticate(db, "example", "owner", "secret123") is not None
    assert indexed == ["example"]
    output = capsys.readouterr().out
    assert "already exists" in output
    assert "reset-credentials" in output


def test_reset_credentials_prompts_securely_and_confirms(monkeypatch) -> None:
    entries = iter(["example", "owner", "new-example", "new-owner"])
    hidden = iter(["new-secret123", "new-secret123"])
    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _prompt: next(entries))
    monkeypatch.setattr(cli.getpass, "getpass", lambda _prompt: next(hidden))

    assert cli.prompt_credential_reset() == (
        "example", "owner", "new-example", "new-owner", "new-secret123"
    )

    entries = iter(["example", "owner", "new-example", "new-owner"])
    hidden = iter(["new-secret123", "different"])
    with pytest.raises(SystemExit, match="Passwords do not match"):
        cli.prompt_credential_reset()


def test_reset_credentials_preserves_knowledge_and_conversations(monkeypatch, capsys) -> None:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    qdrant = QdrantClient(":memory:")
    monkeypatch.setattr(cli, "session_factory", lambda: factory)
    monkeypatch.setattr(cli, "QdrantClient", lambda **_kwargs: qdrant)
    monkeypatch.setenv("QDRANT_URL", "http://unused")
    cli.seed_demo("example", "owner", "old-secret", include_bob=False)
    with factory() as db:
        user = db.scalar(select(User).where(User.tenant_id == "example"))
        db.add(Conversation(id="chat", user_id=user.id, tenant_id="example", title="Saved"))
        db.commit()
        build_index(db, qdrant, FakeEmbedder(), "example", "fake-v1")
    monkeypatch.setattr(cli, "prompt_credential_reset", lambda: (
        "example", "owner", "new-example", "new-owner", "new-secret"
    ))
    monkeypatch.setattr(cli.sys, "argv", ["cli", "reset-credentials"])

    cli.main()

    with factory() as db:
        assert authenticate(db, "example", "owner", "old-secret") is None
        assert authenticate(db, "new-example", "new-owner", "new-secret") is not None
        assert len(db.scalars(select(Document).where(Document.tenant_id == "new-example")).all()) == 2
        assert len(db.scalars(select(Group).where(Group.tenant_id == "new-example")).all()) == 2
        assert db.get(Conversation, "chat").tenant_id == "new-example"
    old_filter = models.Filter(must=[models.FieldCondition(
        key="tenant_id", match=models.MatchValue(value="example")
    )])
    new_filter = models.Filter(must=[models.FieldCondition(
        key="tenant_id", match=models.MatchValue(value="new-example")
    )])
    assert qdrant.count("knowledge", count_filter=old_filter).count == 0
    assert qdrant.count("knowledge", count_filter=new_filter).count == 2
    with factory() as db:
        user = authenticate(db, "new-example", "new-owner", "new-secret")
        titles = {item.title for item in search(db, qdrant, FakeEmbedder(),
                                                user.id, "new-example", "hotel")}
        assert titles == {"Travel policy", "Finance approval limits"}
        assert build_index(db, qdrant, FakeEmbedder(), "new-example", "fake-v1") == 2
        assert qdrant.count("knowledge", count_filter=new_filter).count == 2
    assert "new-secret" not in capsys.readouterr().out

    monkeypatch.setattr(cli, "prompt_credential_reset", lambda: (
        "example", "missing", "new-example", "new-owner", "new-secret"
    ))
    with pytest.raises(SystemExit, match="Account not found"):
        cli.main()


def test_reset_credentials_rejects_target_tenant_collision(monkeypatch) -> None:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(cli, "session_factory", lambda: factory)
    cli.seed_demo("example", "owner", "old-secret", include_bob=False)
    cli.seed_demo("other", "owner", "other-secret", include_bob=False)
    monkeypatch.setattr(cli, "prompt_credential_reset", lambda: (
        "example", "owner", "other", "new-owner", "new-secret"
    ))
    monkeypatch.setattr(cli.sys, "argv", ["cli", "reset-credentials"])

    with pytest.raises(SystemExit, match="already in use"):
        cli.main()
    with factory() as db:
        assert authenticate(db, "example", "owner", "old-secret") is not None
        assert authenticate(db, "other", "owner", "other-secret") is not None


def test_reset_credentials_rejects_multi_account_tenant(monkeypatch) -> None:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(cli, "session_factory", lambda: factory)
    cli.seed_demo("example", "owner", "old-secret", include_bob=True)
    monkeypatch.setattr(cli, "prompt_credential_reset", lambda: (
        "example", "owner", "new-example", "new-owner", "new-secret"
    ))
    monkeypatch.setattr(cli.sys, "argv", ["cli", "reset-credentials"])

    with pytest.raises(SystemExit, match="multiple accounts"):
        cli.main()
    with factory() as db:
        assert authenticate(db, "example", "owner", "old-secret") is not None
        assert authenticate(db, "example", "bob", "old-secret") is not None
