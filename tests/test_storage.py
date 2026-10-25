from __future__ import annotations

import os
import sqlite3
import stat
import sys
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

import pytest

import aido.storage.database as database_module
from aido.storage import (
    DuplicateProjectError,
    ProjectStore,
    StorageError,
    initialize_database,
)
from aido.storage.database import (
    APPLICATION_ID,
    DB_FILE_NAME,
    SCHEMA_VERSION,
    migrate,
    schema_version,
    verify_schema,
)

POSIX_ONLY = pytest.mark.skipif(not database_module._POSIX, reason="POSIX permission bits")
PROJECTS_V1 = (
    "CREATE TABLE projects (id TEXT PRIMARY KEY, name TEXT NOT NULL, "
    "local_path TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL)"
)

# Codex reproduction: an extra trigger that silently blocks every registration.
BLOCKING_TRIGGER = (
    "CREATE TRIGGER block_inserts BEFORE INSERT ON projects "
    "BEGIN SELECT RAISE(ABORT, 'blocked by trigger'); END"
)
# A test-only migration that defines a view and a trigger of its own.
VIEW_V2 = "CREATE VIEW project_names AS SELECT name FROM projects"
TRIGGER_V2 = (
    "CREATE TRIGGER projects_name_not_blank BEFORE INSERT ON projects "
    "WHEN NEW.name = '' BEGIN SELECT RAISE(ABORT, 'blank name'); END"
)


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    """Not yet existing data directory; ``initialize_database`` creates it privately."""
    return tmp_path / "data"


def private_dir(path: Path) -> Path:
    path.mkdir(mode=0o700)
    path.chmod(0o700)
    return path


@contextmanager
def raw_sqlite(db_path: Path) -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(db_path, isolation_level=None)
    try:
        yield conn
    finally:
        conn.close()
    db_path.chmod(0o600)


def make_database(data_dir: Path, statements: list[str], *, version: int = 1) -> Path:
    """Create a private database file with AIDO markers but a hand-written schema."""
    private_dir(data_dir)
    db_path = data_dir / DB_FILE_NAME
    with raw_sqlite(db_path) as conn:
        for statement in statements:
            conn.execute(statement)
        conn.execute(f"PRAGMA application_id = {APPLICATION_ID}")
        conn.execute(f"PRAGMA user_version = {version}")
    return db_path


def read_version(db_path: Path) -> tuple[int, int]:
    with raw_sqlite(db_path) as conn:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        app_id = conn.execute("PRAGMA application_id").fetchone()[0]
    return version, app_id


def table_names(db_path: Path) -> set[str]:
    with raw_sqlite(db_path) as conn:
        return {row[0] for row in conn.execute("SELECT name FROM sqlite_master")}


def mode(path: Path) -> int:
    return stat.S_IMODE(os.lstat(path).st_mode)


# --- creation and migrations ---------------------------------------------------


def test_initialize_creates_directory_and_schema(tmp_path: Path) -> None:
    data_dir = tmp_path / "nested" / "data"
    database = initialize_database(data_dir)
    assert database.path == data_dir / DB_FILE_NAME
    assert database.path.is_file()
    assert read_version(database.path) == (SCHEMA_VERSION, APPLICATION_ID)
    with database.connect() as conn:
        assert schema_version(conn) == SCHEMA_VERSION
        verify_schema(conn)
    assert "projects" in table_names(database.path)


def test_migrations_are_repeatable(data_dir: Path) -> None:
    database = initialize_database(data_dir)
    with database.connect() as conn:
        assert migrate(conn) == SCHEMA_VERSION
        assert migrate(conn) == SCHEMA_VERSION
    initialize_database(data_dir)
    assert read_version(database.path) == (SCHEMA_VERSION, APPLICATION_ID)


def test_restart_preserves_existing_data(data_dir: Path) -> None:
    store = ProjectStore(initialize_database(data_dir))
    project = store.add("demo", data_dir / "repo")
    reopened = ProjectStore(initialize_database(data_dir))
    assert reopened.list() == [project]


def test_failed_migration_is_rolled_back(data_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    broken = (*database_module.MIGRATIONS, ("CREATE TABLE extra (id INTEGER)", "INVALID SQL"))
    monkeypatch.setattr(database_module, "MIGRATIONS", broken)
    monkeypatch.setattr(database_module, "SCHEMA_VERSION", len(broken))
    with pytest.raises(StorageError, match="left unchanged"):
        initialize_database(data_dir)
    assert "extra" not in table_names(data_dir / DB_FILE_NAME)
    assert read_version(data_dir / DB_FILE_NAME)[0] == len(broken) - 1


def test_schema_check_follows_new_migrations(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    initialize_database(data_dir)
    extended = (*database_module.MIGRATIONS, ("CREATE INDEX projects_name ON projects (name)",))
    monkeypatch.setattr(database_module, "MIGRATIONS", extended)
    monkeypatch.setattr(database_module, "SCHEMA_VERSION", len(extended))
    database = initialize_database(data_dir)
    with database.connect() as conn:
        assert schema_version(conn) == len(extended)


# --- rejected or damaged databases (never modified) ----------------------------


def test_non_database_file_is_rejected_and_left_unchanged(data_dir: Path) -> None:
    db_path = private_dir(data_dir) / DB_FILE_NAME
    content = b"not a database, do not overwrite" * 10
    db_path.write_bytes(content)
    db_path.chmod(0o600)
    with pytest.raises(StorageError, match="left unchanged"):
        initialize_database(data_dir)
    assert db_path.read_bytes() == content


def test_foreign_sqlite_database_is_rejected(data_dir: Path) -> None:
    private_dir(data_dir)
    db_path = data_dir / DB_FILE_NAME
    with raw_sqlite(db_path) as conn:
        conn.execute("CREATE TABLE other_app (x TEXT)")
    with pytest.raises(StorageError, match="not created by AIDO"):
        initialize_database(data_dir)
    assert table_names(db_path) == {"other_app"}


def test_newer_schema_version_is_rejected(data_dir: Path) -> None:
    db_path = initialize_database(data_dir).path
    with raw_sqlite(db_path) as conn:
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
    with pytest.raises(StorageError, match="newer"):
        initialize_database(data_dir)


@pytest.mark.parametrize(
    ("statements", "message"),
    [
        ([], "missing table 'projects'"),
        (
            [
                "CREATE TABLE projects (id TEXT PRIMARY KEY, name TEXT NOT NULL, "
                "local_path TEXT NOT NULL UNIQUE)"
            ],
            "missing column projects.created_at",
        ),
        (
            [
                "CREATE TABLE projects (id TEXT PRIMARY KEY, name TEXT NOT NULL, "
                "local_path TEXT NOT NULL, created_at TEXT NOT NULL)"
            ],
            "missing index on projects(local_path)",
        ),
        (
            [
                "CREATE TABLE projects (id TEXT PRIMARY KEY, name TEXT, "
                "local_path TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL)"
            ],
            "column projects.name has an unexpected definition",
        ),
        ([PROJECTS_V1, "CREATE TABLE extra (x TEXT)"], "unexpected table 'extra'"),
        (
            [PROJECTS_V1, "CREATE INDEX projects_name ON projects (name)"],
            "unexpected index on projects(name)",
        ),
        ([PROJECTS_V1, BLOCKING_TRIGGER], "unexpected trigger 'block_inserts'"),
        (
            [PROJECTS_V1, "CREATE VIEW project_paths AS SELECT local_path FROM projects"],
            "unexpected view 'project_paths'",
        ),
    ],
    ids=[
        "missing-table",
        "missing-column",
        "missing-index",
        "changed-column",
        "extra-table",
        "extra-index",
        "extra-trigger",
        "extra-view",
    ],
)
def test_inconsistent_schema_is_rejected_and_left_unchanged(
    data_dir: Path, statements: list[str], message: str
) -> None:
    db_path = make_database(data_dir, statements)
    before = db_path.read_bytes()
    with pytest.raises(StorageError, match=r"inconsistent") as excinfo:
        initialize_database(data_dir)
    assert message in str(excinfo.value)
    assert "left unchanged" in str(excinfo.value)
    assert db_path.read_bytes() == before


def test_matching_hand_written_schema_is_accepted(data_dir: Path) -> None:
    make_database(data_dir, [PROJECTS_V1])
    assert ProjectStore(initialize_database(data_dir)).list() == []


# --- paths, symlinks and replaced files ----------------------------------------


def test_data_dir_that_is_a_file_is_rejected(data_dir: Path) -> None:
    data_dir.write_text("x", encoding="utf-8")
    with pytest.raises(StorageError, match="not a directory"):
        initialize_database(data_dir)


def test_database_path_that_is_a_directory_is_rejected(data_dir: Path) -> None:
    (private_dir(data_dir) / DB_FILE_NAME).mkdir()
    with pytest.raises(StorageError, match="not a regular file"):
        initialize_database(data_dir)


def symlink_or_skip(link: Path, target: Path) -> None:
    try:
        link.symlink_to(target, target_is_directory=target.is_dir())
    except OSError:
        pytest.skip("symbolic links are not permitted here")


def test_symlinked_database_is_rejected(data_dir: Path, tmp_path: Path) -> None:
    target = tmp_path / "elsewhere.db"
    private_dir(data_dir)
    symlink_or_skip(data_dir / DB_FILE_NAME, target)
    with pytest.raises(StorageError, match="symbolic link"):
        initialize_database(data_dir)
    assert not target.exists()


def test_symlinked_data_dir_is_rejected(tmp_path: Path) -> None:
    target = private_dir(tmp_path / "real")
    link = tmp_path / "data"
    symlink_or_skip(link, target)
    with pytest.raises(StorageError, match="symbolic link"):
        initialize_database(link)
    assert list(target.iterdir()) == []


def test_dangling_symlink_as_data_dir_is_rejected(tmp_path: Path) -> None:
    target = tmp_path / "missing-target"
    link = tmp_path / "data"
    symlink_or_skip(link, target)
    with pytest.raises(StorageError, match="symbolic link"):
        initialize_database(link)
    assert not target.exists()


@pytest.mark.parametrize("suffix", ["-journal", "-wal", "-shm"])
def test_symlinked_companion_file_is_rejected(data_dir: Path, tmp_path: Path, suffix: str) -> None:
    initialize_database(data_dir)
    target = tmp_path / "elsewhere"
    symlink_or_skip(data_dir / f"{DB_FILE_NAME}{suffix}", target)
    with pytest.raises(StorageError, match="companion file .* symbolic link"):
        initialize_database(data_dir)
    assert not target.exists()


def test_swap_between_check_and_open_is_detected(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    initialize_database(data_dir)
    real_open = database_module._open

    def swapping_open(path: Path) -> sqlite3.Connection:
        # Simulate another process replacing the file after the checks ran.
        replacement = path.with_name("replacement.db")
        replacement.write_bytes(path.read_bytes())
        replacement.chmod(0o600)
        replacement.replace(path)
        return real_open(path)

    monkeypatch.setattr(database_module, "_open", swapping_open)
    with pytest.raises(StorageError, match="changed while it was being opened"):
        initialize_database(data_dir)


def test_connect_detects_replaced_database(data_dir: Path) -> None:
    database = initialize_database(data_dir)
    copy = data_dir / "copy.db"
    copy.write_bytes(database.path.read_bytes())
    copy.replace(database.path)
    with pytest.raises(StorageError, match="was replaced"), database.connect():
        pass


def test_connect_detects_symlink_swap(data_dir: Path, tmp_path: Path) -> None:
    database = initialize_database(data_dir)
    moved = tmp_path / "moved.db"
    database.path.rename(moved)
    symlink_or_skip(database.path, moved)
    with pytest.raises(StorageError, match="was replaced"), database.connect():
        pass


def test_connect_does_not_recreate_a_deleted_database(data_dir: Path) -> None:
    database = initialize_database(data_dir)
    database.path.unlink()
    with pytest.raises(StorageError, match="missing"), database.connect():
        pass
    assert not database.path.exists()


def test_uncreatable_data_dir_is_reported(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    with pytest.raises(StorageError, match="cannot create data directory"):
        initialize_database(blocker / "data")


# --- POSIX permissions ---------------------------------------------------------


@POSIX_ONLY
def test_new_data_directory_and_database_are_private(data_dir: Path) -> None:
    old_umask = os.umask(0)  # most permissive umask: modes must still be private
    try:
        database = initialize_database(data_dir)
        with database.connect() as conn:
            conn.execute("INSERT INTO projects VALUES ('i', 'n', '/p', 't')")
    finally:
        os.umask(old_umask)
    assert mode(data_dir) == 0o700
    assert mode(database.path) == 0o600


@POSIX_ONLY
def test_new_database_in_existing_private_dir_is_private(data_dir: Path) -> None:
    private_dir(data_dir)
    old_umask = os.umask(0o022)
    try:
        database = initialize_database(data_dir)
    finally:
        os.umask(old_umask)
    assert mode(database.path) == 0o600


@POSIX_ONLY
@pytest.mark.parametrize("bits", [0o755, 0o750, 0o705, 0o770, 0o701])
def test_shared_data_dir_is_rejected_and_not_changed(data_dir: Path, bits: int) -> None:
    data_dir.mkdir()
    data_dir.chmod(bits)
    with pytest.raises(StorageError, match=r"permissions .* allow access by other users"):
        initialize_database(data_dir)
    assert mode(data_dir) == bits
    assert not (data_dir / DB_FILE_NAME).exists()


@POSIX_ONLY
@pytest.mark.parametrize("bits", [0o644, 0o640, 0o604, 0o660, 0o666])
def test_shared_database_is_rejected_and_not_changed(data_dir: Path, bits: int) -> None:
    db_path = initialize_database(data_dir).path
    db_path.chmod(bits)
    before = db_path.read_bytes()
    with pytest.raises(StorageError, match=r"chmod 600"):
        initialize_database(data_dir)
    assert mode(db_path) == bits
    assert db_path.read_bytes() == before


@POSIX_ONLY
@pytest.mark.parametrize("suffix", ["-journal", "-wal", "-shm"])
def test_shared_companion_file_is_rejected(data_dir: Path, suffix: str) -> None:
    initialize_database(data_dir)
    companion = data_dir / f"{DB_FILE_NAME}{suffix}"
    companion.write_bytes(b"")
    companion.chmod(0o644)
    with pytest.raises(StorageError, match="SQLite companion file"):
        initialize_database(data_dir)
    assert mode(companion) == 0o644


@POSIX_ONLY
def test_private_companion_file_is_accepted(data_dir: Path) -> None:
    initialize_database(data_dir)
    companion = data_dir / f"{DB_FILE_NAME}-wal"
    companion.write_bytes(b"")
    companion.chmod(0o600)
    initialize_database(data_dir)


@POSIX_ONLY
def test_foreign_owner_is_rejected(data_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    private_dir(data_dir)
    other_uid = os.getuid() + 1
    monkeypatch.setattr(database_module.os, "getuid", lambda: other_uid)
    with pytest.raises(StorageError, match="owned by another user"):
        initialize_database(data_dir)


def test_posix_mode_checks_are_skipped_on_windows(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data_dir.mkdir()
    data_dir.chmod(0o755)
    monkeypatch.setattr(database_module, "_POSIX", False)
    database = initialize_database(data_dir)
    assert database.path.is_file()


@pytest.mark.skipif(
    sys.platform.startswith("win") or (hasattr(os, "geteuid") and os.geteuid() == 0),
    reason="needs POSIX permissions and a non-root user",
)
def test_read_only_data_dir_is_rejected(data_dir: Path) -> None:
    data_dir.mkdir()
    data_dir.chmod(0o500)
    try:
        with pytest.raises(StorageError, match="not writable"):
            initialize_database(data_dir)
    finally:
        data_dir.chmod(0o700)


# --- project store -------------------------------------------------------------


def test_project_store_add_and_list(data_dir: Path) -> None:
    store = ProjectStore(initialize_database(data_dir))
    assert store.list() == []
    created = datetime(2026, 1, 2, 3, 4, 5, 678, tzinfo=UTC)
    beta = store.add("beta", data_dir / "b", now=created)
    alpha = store.add("Alpha", data_dir / "a", now=created)
    assert beta.created_at == created.replace(microsecond=0)
    assert len(beta.id) == 32
    assert beta.id != alpha.id
    assert store.list() == [alpha, beta]


def test_project_store_rejects_duplicate_paths(data_dir: Path) -> None:
    store = ProjectStore(initialize_database(data_dir))
    store.add("one", data_dir / "repo")
    with pytest.raises(DuplicateProjectError, match="already registered") as excinfo:
        store.add("two", data_dir / "repo")
    assert str(data_dir) not in str(excinfo.value)
    assert [p.name for p in store.list()] == ["one"]


def test_companion_symlink_blocks_creation_of_new_database(data_dir: Path, tmp_path: Path) -> None:
    private_dir(data_dir)
    symlink_or_skip(data_dir / f"{DB_FILE_NAME}-journal", tmp_path / "elsewhere")
    with pytest.raises(StorageError, match="symbolic link"):
        initialize_database(data_dir)
    assert not (data_dir / DB_FILE_NAME).exists()


# --- triggers and views --------------------------------------------------------


@pytest.fixture
def with_view_and_trigger_migration(monkeypatch: pytest.MonkeyPatch) -> None:
    extended = (*database_module.MIGRATIONS, (VIEW_V2, TRIGGER_V2))
    monkeypatch.setattr(database_module, "MIGRATIONS", extended)
    monkeypatch.setattr(database_module, "SCHEMA_VERSION", len(extended))


@pytest.mark.usefixtures("with_view_and_trigger_migration")
def test_migration_defined_view_and_trigger_are_accepted(data_dir: Path) -> None:
    store = ProjectStore(initialize_database(data_dir))
    store.add("demo", data_dir / "repo")
    reopened = ProjectStore(initialize_database(data_dir))  # restart: schema still valid
    assert [p.name for p in reopened.list()] == ["demo"]


@pytest.mark.usefixtures("with_view_and_trigger_migration")
@pytest.mark.parametrize(
    ("statements", "message"),
    [
        (["DROP TRIGGER projects_name_not_blank"], "missing trigger 'projects_name_not_blank'"),
        (
            [
                "DROP TRIGGER projects_name_not_blank",
                TRIGGER_V2.replace("NEW.name = ''", "NEW.name IS NULL"),
            ],
            "trigger 'projects_name_not_blank' has an unexpected definition",
        ),
        (["DROP VIEW project_names"], "missing view 'project_names'"),
        (
            [
                "DROP VIEW project_names",
                "CREATE VIEW project_names AS SELECT name, local_path FROM projects",
            ],
            "view 'project_names' has an unexpected definition",
        ),
        ([BLOCKING_TRIGGER], "unexpected trigger 'block_inserts'"),
        (
            ["CREATE VIEW extra_view AS SELECT id FROM projects"],
            "unexpected view 'extra_view'",
        ),
    ],
    ids=[
        "missing-trigger",
        "changed-trigger",
        "missing-view",
        "changed-view",
        "extra-trigger",
        "extra-view",
    ],
)
def test_changed_triggers_and_views_are_rejected_and_left_unchanged(
    data_dir: Path, statements: list[str], message: str
) -> None:
    store = ProjectStore(initialize_database(data_dir))
    store.add("demo", data_dir / "repo")
    db_path = data_dir / DB_FILE_NAME
    with raw_sqlite(db_path) as conn:
        for statement in statements:
            conn.execute(statement)
    before = db_path.read_bytes()
    with pytest.raises(StorageError, match="inconsistent") as excinfo:
        initialize_database(data_dir)
    assert message in str(excinfo.value)
    assert "left unchanged" in str(excinfo.value)
    assert db_path.read_bytes() == before


# --- integrity errors that are not duplicates ----------------------------------


def test_trigger_integrity_error_is_not_reported_as_duplicate(data_dir: Path) -> None:
    database = initialize_database(data_dir)
    with raw_sqlite(database.path) as conn:
        conn.execute(BLOCKING_TRIGGER)  # added after the startup schema check
    store = ProjectStore(database)
    with pytest.raises(StorageError, match="cannot save project") as excinfo:
        store.add("demo", data_dir / "repo")
    assert not isinstance(excinfo.value, DuplicateProjectError)
    assert store.list() == []


def test_primary_key_collision_is_not_reported_as_duplicate(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = ProjectStore(initialize_database(data_dir))
    fixed = uuid.UUID(int=1)
    monkeypatch.setattr("aido.storage.projects.uuid.uuid4", lambda: fixed)
    store.add("one", data_dir / "a")
    with pytest.raises(StorageError) as excinfo:
        store.add("two", data_dir / "b")
    assert not isinstance(excinfo.value, DuplicateProjectError)
    assert "projects.id" in str(excinfo.value)


# --- verification before, during and after migrations --------------------------

# The real current schema version; tests stack a test-only migration on top.
CURRENT = SCHEMA_VERSION

# Test-only next-version migration that changes existing user data (Codex scenario).
V2_VIEW = "CREATE VIEW project_names AS SELECT name FROM projects"
V2_DATA = "UPDATE projects SET name = 'migrated'"
HARMLESS_TRIGGER = "CREATE TRIGGER audit_delete AFTER DELETE ON projects BEGIN SELECT 1; END"


def apply_v2(monkeypatch: pytest.MonkeyPatch, *statements: str) -> None:
    migrations = (*database_module.MIGRATIONS, statements or (V2_VIEW, V2_DATA))
    monkeypatch.setattr(database_module, "MIGRATIONS", migrations)
    monkeypatch.setattr(database_module, "SCHEMA_VERSION", len(migrations))


def trace_statements(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Record every SQL statement executed on connections opened by AIDO."""
    statements: list[str] = []
    real_open = database_module._open

    def tracing_open(path: Path) -> sqlite3.Connection:
        conn = real_open(path)
        conn.set_trace_callback(statements.append)
        return conn

    monkeypatch.setattr(database_module, "_open", tracing_open)
    return statements


def v1_database_with_project(data_dir: Path) -> Path:
    database = initialize_database(data_dir)
    ProjectStore(database).add("original", data_dir / "repo")
    return database.path


def project_names(db_path: Path) -> list[str]:
    with raw_sqlite(db_path) as conn:
        return [row[0] for row in conn.execute("SELECT name FROM projects")]


def test_new_empty_database_file_is_initialized(data_dir: Path) -> None:
    db_path = private_dir(data_dir) / DB_FILE_NAME
    db_path.write_bytes(b"")
    db_path.chmod(0o600)
    database = initialize_database(data_dir)
    assert read_version(database.path) == (SCHEMA_VERSION, APPLICATION_ID)
    assert ProjectStore(database).list() == []


def test_version_zero_database_with_objects_is_not_treated_as_new(data_dir: Path) -> None:
    make_database(data_dir, ["CREATE VIEW leftover AS SELECT 1 AS x"], version=0)
    db_path = data_dir / DB_FILE_NAME
    before = db_path.read_bytes()
    with pytest.raises(StorageError, match="not created by AIDO"):
        initialize_database(data_dir)
    assert db_path.read_bytes() == before


def test_valid_existing_database_without_migration_is_not_modified(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = v1_database_with_project(data_dir)
    before = db_path.read_bytes()
    statements = trace_statements(monkeypatch)
    initialize_database(data_dir)
    assert db_path.read_bytes() == before
    assert not any(s.startswith(("BEGIN", "CREATE", "UPDATE", "INSERT")) for s in statements)


def test_valid_older_database_is_migrated(data_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_path = v1_database_with_project(data_dir)
    apply_v2(monkeypatch)
    database = initialize_database(data_dir)
    assert read_version(db_path) == (CURRENT + 1, APPLICATION_ID)
    assert "project_names" in table_names(db_path)
    assert project_names(db_path) == ["migrated"]
    with database.connect() as conn:
        verify_schema(conn)


def test_codex_case_unexpected_trigger_is_rejected_before_migration(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Current-version database with an unexpected trigger and a data-changing v2 migration."""
    db_path = v1_database_with_project(data_dir)
    with raw_sqlite(db_path) as conn:
        conn.execute(HARMLESS_TRIGGER)
    before = db_path.read_bytes()
    apply_v2(monkeypatch)
    statements = trace_statements(monkeypatch)
    with pytest.raises(StorageError, match="unexpected trigger 'audit_delete'") as excinfo:
        initialize_database(data_dir)
    assert f"schema version {CURRENT} is inconsistent" in str(excinfo.value)
    # Rejected before the migration: none of its statements ever ran.
    assert not any(V2_VIEW in s or V2_DATA in s for s in statements)
    assert not any(s.startswith("BEGIN") for s in statements)
    assert db_path.read_bytes() == before
    assert read_version(db_path) == (CURRENT, APPLICATION_ID)
    assert "project_names" not in table_names(db_path)
    assert project_names(db_path) == ["original"]


@pytest.mark.parametrize(
    ("damage", "message"),
    [
        (["CREATE VIEW extra_view AS SELECT id FROM projects"], "unexpected view 'extra_view'"),
        ([HARMLESS_TRIGGER], "unexpected trigger 'audit_delete'"),
        (["CREATE INDEX projects_name ON projects (name)"], "unexpected index on projects(name)"),
    ],
    ids=["unexpected-view", "unexpected-trigger", "unexpected-index"],
)
def test_older_database_with_extra_objects_is_rejected_before_migration(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, damage: list[str], message: str
) -> None:
    db_path = v1_database_with_project(data_dir)
    with raw_sqlite(db_path) as conn:
        for statement in damage:
            conn.execute(statement)
    before = db_path.read_bytes()
    apply_v2(monkeypatch)
    statements = trace_statements(monkeypatch)
    with pytest.raises(StorageError, match=f"schema version {CURRENT} is inconsistent") as excinfo:
        initialize_database(data_dir)
    assert message in str(excinfo.value)
    assert not any(V2_DATA in s for s in statements)
    assert db_path.read_bytes() == before
    assert read_version(db_path) == (CURRENT, APPLICATION_ID)
    assert project_names(db_path) == ["original"]


@pytest.mark.parametrize(
    ("statements", "message"),
    [
        (["CREATE TABLE unrelated (x TEXT)"], "missing table 'projects'"),
        (
            [
                "CREATE TABLE projects (id TEXT PRIMARY KEY, name TEXT NOT NULL, "
                "local_path TEXT NOT NULL, created_at TEXT NOT NULL)",
                "INSERT INTO projects VALUES ('i', 'original', '/p', 't')",
            ],
            "missing index on projects(local_path)",
        ),
    ],
    ids=["missing-table", "missing-index"],
)
def test_older_database_with_missing_objects_is_rejected_before_migration(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, statements: list[str], message: str
) -> None:
    db_path = make_database(data_dir, statements, version=1)
    before = db_path.read_bytes()
    apply_v2(monkeypatch, "CREATE TABLE added_in_v2 (x TEXT)")
    with pytest.raises(StorageError, match="schema version 1 is inconsistent") as excinfo:
        initialize_database(data_dir)
    assert message in str(excinfo.value)
    assert db_path.read_bytes() == before
    assert read_version(db_path) == (1, APPLICATION_ID)
    assert "added_in_v2" not in table_names(db_path)


def test_failed_migration_keeps_version_and_data(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = v1_database_with_project(data_dir)
    before = db_path.read_bytes()
    apply_v2(monkeypatch, V2_VIEW, V2_DATA, "INVALID SQL")
    with pytest.raises(StorageError, match="left unchanged"):
        initialize_database(data_dir)
    assert db_path.read_bytes() == before
    assert read_version(db_path) == (CURRENT, APPLICATION_ID)
    assert "project_names" not in table_names(db_path)
    assert project_names(db_path) == ["original"]


def test_failed_verification_after_migration_is_rolled_back(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = v1_database_with_project(data_dir)
    before = db_path.read_bytes()
    apply_v2(monkeypatch)
    real_verify = database_module.verify_schema

    def failing_after_v2(conn: sqlite3.Connection) -> None:
        real_verify(conn)
        if schema_version(conn) == CURRENT + 1:
            raise StorageError("simulated post-migration verification failure")

    monkeypatch.setattr(database_module, "verify_schema", failing_after_v2)
    with pytest.raises(StorageError, match="simulated post-migration") as excinfo:
        initialize_database(data_dir)
    assert "left unchanged" in str(excinfo.value)
    assert db_path.read_bytes() == before
    assert read_version(db_path) == (CURRENT, APPLICATION_ID)
    assert "project_names" not in table_names(db_path)
    assert project_names(db_path) == ["original"]


def test_real_version_1_database_is_upgraded_without_losing_projects(data_dir: Path) -> None:
    """A database written by AIDO 0.1.0 (schema 1) keeps its projects after the upgrade."""
    first = database_module.MIGRATIONS[0]
    make_database(data_dir, list(first), version=1)
    db_path = data_dir / DB_FILE_NAME
    with raw_sqlite(db_path) as conn:
        conn.execute(
            "INSERT INTO projects VALUES ('p1', 'legacy', '/legacy', '2026-01-01T00:00:00')"
        )
    database = initialize_database(data_dir)
    assert read_version(db_path) == (SCHEMA_VERSION, APPLICATION_ID)
    assert [p.name for p in ProjectStore(database).list()] == ["legacy"]
    assert {"tasks", "runs", "reviews", "events"} <= set(table_names(db_path))
