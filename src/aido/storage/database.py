"""SQLite storage for local AIDO runtime data with versioned schema migrations.

The database lives only in the AIDO data directory (never inside a managed
project) and is created by ``aido serve``, not by configuration loading or
``aido doctor``. Existing databases are opened and migrated, never replaced.

The schema version is stored in ``PRAGMA user_version``. The actual schema is
compared with a reference built from the migrations up to the stored version
(tables, columns, indexes, triggers, views, plus ``PRAGMA quick_check``):

1. Before any migration, the existing database is verified at its stored
   version. Version 0 means a new database and is accepted only if it contains
   no schema objects at all; anything else is rejected before it is changed.
2. Each migration runs in one ``BEGIN IMMEDIATE`` transaction: re-verify the
   current version under the write lock, apply the statements, bump the
   version, verify the new version, then ``COMMIT``. Any failure, including a
   failed verification after the migration, rolls the whole step back, so the
   version only increases together with a successful, verified migration.
3. The final schema is verified once more.

A rejected database is therefore left exactly as it was found.

File safety: the data directory and database must not be symbolic links. On
POSIX both (and any SQLite companion file) must be owned by the current user
and inaccessible to group and others; new ones are created as 0700/0600 and
existing ones are never chmod-ed. SQLite opens the database by path, so after
opening AIDO verifies that directory and file are still the ones it checked.
Remaining race: a process running as the same user (or root) could swap the
files between those checks; such a process already has full access anyway.
"""

from __future__ import annotations

import os
import sqlite3
import stat
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from functools import wraps
from pathlib import Path
from typing import Any

from aido.updater.launcher import CoordinationError, DataGate, read_json_strict

DB_FILE_NAME = "aido.db"
# Rollback journal, WAL and shared-memory files that SQLite may place next to the database.
COMPANION_SUFFIXES = ("-journal", "-wal", "-shm")
# "AIDO" in ASCII; marks the file as an AIDO database (PRAGMA application_id).
APPLICATION_ID = 0x4149444F
BUSY_TIMEOUT_SECONDS = 5.0

# POSIX permission bits and ownership are only meaningful on POSIX systems;
# Windows uses ACLs, which are not inspected here.
_POSIX = os.name == "posix"
_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)

# MIGRATIONS[n] upgrades the schema from version n to n + 1. Append only; never edit.
MIGRATIONS: tuple[tuple[str, ...], ...] = (
    (
        """
        CREATE TABLE projects (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            local_path TEXT NOT NULL UNIQUE,
            created_at TEXT NOT NULL
        )
        """,
    ),
    # 1 -> 2: task engine (tasks, dependencies, runs, agent calls, revisions,
    # test executions, reviews, events, leases, checkpoints) and project settings.
    (
        "ALTER TABLE projects ADD COLUMN settings_json TEXT NOT NULL DEFAULT '{}'",
        "ALTER TABLE projects ADD COLUMN settings_version INTEGER NOT NULL DEFAULT 1",
        """
        CREATE TABLE tasks (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects (id),
            key TEXT NOT NULL,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            acceptance TEXT NOT NULL,
            priority INTEGER NOT NULL,
            position INTEGER NOT NULL,
            status TEXT NOT NULL,
            locked INTEGER NOT NULL DEFAULT 0,
            attempt INTEGER NOT NULL DEFAULT 0,
            correction_rounds INTEGER NOT NULL DEFAULT 0,
            technical_retries INTEGER NOT NULL DEFAULT 0,
            run_id TEXT,
            branch TEXT,
            worktree_path TEXT,
            base_sha TEXT,
            head_sha TEXT,
            integrated_sha TEXT,
            feedback_json TEXT,
            status_reason TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE (project_id, key)
        )
        """,
        """
        CREATE TABLE task_dependencies (
            task_id TEXT NOT NULL REFERENCES tasks (id),
            depends_on_task_id TEXT NOT NULL REFERENCES tasks (id),
            PRIMARY KEY (task_id, depends_on_task_id)
        )
        """,
        """
        CREATE TABLE runs (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects (id),
            state TEXT NOT NULL,
            control TEXT NOT NULL DEFAULT 'none',
            settings_json TEXT NOT NULL,
            limits_json TEXT NOT NULL,
            base_branch TEXT NOT NULL,
            base_sha TEXT NOT NULL,
            integration_branch TEXT NOT NULL,
            integration_sha TEXT NOT NULL,
            active_task_id TEXT,
            resume_at TEXT,
            state_reason TEXT,
            tasks_completed INTEGER NOT NULL DEFAULT 0,
            started_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            finished_at TEXT
        )
        """,
        "CREATE UNIQUE INDEX runs_one_open_per_project ON runs (project_id) "
        "WHERE finished_at IS NULL",
        """
        CREATE TABLE agent_calls (
            id TEXT PRIMARY KEY,
            run_id TEXT NOT NULL REFERENCES runs (id),
            task_id TEXT NOT NULL REFERENCES tasks (id),
            idempotency_key TEXT NOT NULL UNIQUE,
            role TEXT NOT NULL,
            harness TEXT NOT NULL,
            requested_model TEXT,
            observed_model TEXT,
            effort TEXT,
            session_id TEXT,
            status TEXT NOT NULL,
            error_category TEXT,
            error_detail TEXT,
            exit_code INTEGER,
            log_path TEXT,
            started_at TEXT NOT NULL,
            finished_at TEXT
        )
        """,
        """
        CREATE TABLE revisions (
            id TEXT PRIMARY KEY,
            task_id TEXT NOT NULL REFERENCES tasks (id),
            run_id TEXT NOT NULL REFERENCES runs (id),
            attempt INTEGER NOT NULL,
            kind TEXT NOT NULL,
            base_sha TEXT NOT NULL,
            head_sha TEXT NOT NULL,
            branch TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE (task_id, attempt)
        )
        """,
        """
        CREATE TABLE test_executions (
            id TEXT PRIMARY KEY,
            task_id TEXT NOT NULL REFERENCES tasks (id),
            run_id TEXT NOT NULL REFERENCES runs (id),
            sha TEXT NOT NULL,
            command_id TEXT NOT NULL,
            argv_json TEXT NOT NULL,
            status TEXT NOT NULL,
            exit_code INTEGER,
            log_path TEXT,
            started_at TEXT NOT NULL,
            finished_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE reviews (
            id TEXT PRIMARY KEY,
            task_id TEXT NOT NULL REFERENCES tasks (id),
            run_id TEXT NOT NULL REFERENCES runs (id),
            attempt INTEGER NOT NULL,
            reviewer_role TEXT NOT NULL,
            harness TEXT NOT NULL,
            requested_model TEXT,
            observed_model TEXT,
            effort TEXT,
            session_id TEXT,
            reviewed_sha TEXT NOT NULL,
            verdict TEXT NOT NULL,
            summary TEXT NOT NULL,
            findings_json TEXT NOT NULL,
            profile TEXT NOT NULL,
            settings_version INTEGER NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id TEXT NOT NULL,
            run_id TEXT,
            task_id TEXT,
            dedup_key TEXT NOT NULL UNIQUE,
            type TEXT NOT NULL,
            message TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            observed_at TEXT NOT NULL
        )
        """,
        "CREATE INDEX events_by_run ON events (run_id, id)",
        """
        CREATE TABLE leases (
            scope TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            heartbeat_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE checkpoints (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id TEXT NOT NULL REFERENCES runs (id),
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
    ),
    # 2 -> 3: sandbox verification, agent output streams and usage, user messages,
    # plans from free-text requirements, model availability checks, Git finalization.
    (
        "ALTER TABLE agent_calls ADD COLUMN kind TEXT",
        "ALTER TABLE agent_calls ADD COLUMN stream_path TEXT",
        "ALTER TABLE agent_calls ADD COLUMN usage_json TEXT",
        "ALTER TABLE agent_calls ADD COLUMN duration_seconds REAL",
        "ALTER TABLE reviews ADD COLUMN independence TEXT NOT NULL DEFAULT 'separate-provider'",
        """
        CREATE TABLE sandbox_checks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            backend TEXT NOT NULL,
            ok INTEGER NOT NULL,
            summary TEXT NOT NULL,
            details_json TEXT NOT NULL,
            checked_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE task_messages (
            id TEXT PRIMARY KEY,
            task_id TEXT NOT NULL REFERENCES tasks (id),
            author TEXT NOT NULL,
            kind TEXT NOT NULL,
            text TEXT NOT NULL,
            status TEXT NOT NULL,
            delivered_call_id TEXT,
            delivered_at TEXT,
            created_at TEXT NOT NULL
        )
        """,
        "CREATE INDEX task_messages_by_task ON task_messages (task_id, created_at)",
        """
        CREATE TABLE plans (
            id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects (id),
            status TEXT NOT NULL,
            request_text TEXT NOT NULL,
            context_text TEXT NOT NULL,
            harness TEXT NOT NULL,
            requested_model TEXT,
            effort TEXT,
            result_json TEXT,
            error TEXT,
            session_id TEXT,
            stream_path TEXT,
            usage_json TEXT,
            applied_keys_json TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            finished_at TEXT
        )
        """,
        """
        CREATE TABLE model_checks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            harness TEXT NOT NULL,
            model TEXT NOT NULL,
            effort TEXT,
            ok INTEGER NOT NULL,
            observed_model TEXT,
            detail TEXT NOT NULL,
            checked_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE quota_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            harness TEXT NOT NULL,
            data_json TEXT NOT NULL,
            observed_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE finalizations (
            id TEXT PRIMARY KEY,
            run_id TEXT NOT NULL REFERENCES runs (id),
            target_branch TEXT NOT NULL,
            from_sha TEXT,
            to_sha TEXT NOT NULL,
            method TEXT NOT NULL,
            status TEXT NOT NULL,
            detail TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """,
    ),
    (
        # Extra checks a reviewer asked AIDO to run on the reviewed commit.
        "ALTER TABLE reviews ADD COLUMN requested_checks_json TEXT NOT NULL DEFAULT '[]'",
        # Where a test execution came from: the project's tests, a mandatory extra check
        # or a check the reviewer requested.
        "ALTER TABLE test_executions ADD COLUMN origin TEXT NOT NULL DEFAULT 'tests'",
        "ALTER TABLE test_executions ADD COLUMN summary TEXT NOT NULL DEFAULT ''",
        # A planning request that waits for a usage window to reset.
        "ALTER TABLE plans ADD COLUMN resume_at TEXT",
    ),
    # 4 -> 5 (expansion phase 5): review coverage, model routing and learned routing rules.
    (
        # What the reviewer said about its context (NULL: recorded before coverage existed).
        "ALTER TABLE reviews ADD COLUMN context_complete INTEGER",
        "ALTER TABLE reviews ADD COLUMN missing_context_json TEXT NOT NULL DEFAULT '[]'",
        # What AIDO presented to the reviewer (files, ranges, whether every change was shown).
        "ALTER TABLE reviews ADD COLUMN coverage_json TEXT",
        # How model and effort of a call were chosen (manual/automatic, level, reasons).
        "ALTER TABLE agent_calls ADD COLUMN routing_json TEXT",
        "ALTER TABLE plans ADD COLUMN routing_json TEXT",
        # Per-task exception of the model/effort choice, set by the user.
        "ALTER TABLE tasks ADD COLUMN routing_json TEXT",
        """
        CREATE TABLE routing_outcomes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id TEXT NOT NULL,
            task_id TEXT NOT NULL,
            run_id TEXT NOT NULL,
            attempt INTEGER NOT NULL,
            role TEXT NOT NULL,
            harness TEXT NOT NULL,
            model TEXT NOT NULL,
            effort TEXT NOT NULL,
            level INTEGER,
            rule_offset INTEGER NOT NULL DEFAULT 0,
            task_class TEXT NOT NULL,
            selection TEXT NOT NULL,
            outcome TEXT NOT NULL,
            correction_rounds INTEGER NOT NULL,
            tokens INTEGER,
            created_at TEXT NOT NULL,
            UNIQUE (task_id, attempt, role)
        )
        """,
        """
        CREATE TABLE routing_rules (
            id TEXT PRIMARY KEY,
            role TEXT NOT NULL,
            harness TEXT NOT NULL,
            task_class TEXT NOT NULL,
            delta INTEGER NOT NULL,
            status TEXT NOT NULL,
            origin TEXT NOT NULL,
            reason TEXT NOT NULL,
            evidence_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """,
    ),
)
SCHEMA_VERSION = len(MIGRATIONS)

FileIdentity = tuple[int, int]


class StorageError(Exception):
    """Raised when the AIDO database cannot be created, opened or used."""


def data_operation(method: Callable[..., Any]) -> Callable[..., Any]:
    """Lease a complete engine operation, including Git, agents and the result write."""

    @wraps(method)
    def guarded(self: Any, *args: Any, **kwargs: Any) -> Any:
        try:
            with self.store.database.gate.operation():
                return method(self, *args, **kwargs)
        except CoordinationError as exc:
            raise StorageError(str(exc)) from exc

    return guarded


class Database:
    """Handle to an initialized AIDO database file."""

    def __init__(
        self, path: Path, identity: FileIdentity | None = None, *, gate: DataGate | None = None
    ) -> None:
        self.path = path
        self._identity = identity
        self.gate = gate or DataGate(path.parent)
        with self.gate.lock():
            self.gate.epoch = self.gate.read()["epoch"]

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        try:
            with self.gate.operation(read_only=True) as state, self._connect() as conn:
                if state["blocked"]:
                    conn.execute("PRAGMA query_only=ON")
                yield conn
        except CoordinationError as exc:
            raise StorageError(str(exc)) from exc

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """Open a short-lived connection to the file checked at initialization.

        The file must still exist and must not have been replaced (no implicit creation).
        """
        if self._identity is not None:
            try:
                st = os.lstat(self.path)
            except OSError as exc:
                raise StorageError(f"database {self.path} is missing: {_reason(exc)}") from exc
            if stat.S_ISLNK(st.st_mode) or _identity_of(st) != self._identity:
                raise StorageError(f"database {self.path} was replaced since AIDO started")
        try:
            conn = _open(self.path)
        except sqlite3.Error as exc:
            raise StorageError(f"cannot open database {self.path}: {exc}") from exc
        with closing(conn):
            yield conn


def initialize_database(data_dir: Path, *, bootstrap: tuple[Path, str] | None = None) -> Database:
    """Migration is an exclusive operation, including a token-bound update bootstrap.

    Only serve(), after taking server.lock, supplies bootstrap. A standalone scheduler never
    gets the exception, even if it inherited the launcher's environment variables.
    """
    _prepare_data_dir(data_dir)
    _check_private(data_dir, "data directory", directory=True)
    gate = DataGate(data_dir)
    try:
        with gate.lock(exclusive=True):
            state = gate.read()
            if state["blocked"]:
                allowed = False
                if bootstrap is not None:
                    root, token = bootstrap
                    install = read_json_strict(root / "install.json")
                    allowed = (
                        Path(state.get("root", "")).resolve() == root.resolve()
                        and bool(token)
                        and install.get("launch") == token
                        and bool(install.get("switching"))
                    )
                if not allowed:
                    raise CoordinationError("Ein AIDO-Update läuft. Start ist gesperrt.")
            database = _initialize_database(data_dir, gate)
            return database
    except (CoordinationError, OSError) as exc:
        raise StorageError(str(exc)) from exc


def _initialize_database(data_dir: Path, gate: DataGate) -> Database:
    """Create the data directory and database if needed, then apply pending migrations."""
    _prepare_data_dir(data_dir)
    dir_identity = _check_private(data_dir, "data directory", directory=True)
    db_path = data_dir / DB_FILE_NAME
    for suffix in COMPANION_SUFFIXES:
        companion = db_path.with_name(db_path.name + suffix)
        if companion.exists() or companion.is_symlink():
            _check_private(companion, "SQLite companion file", directory=False)
    _create_private_file(db_path)
    file_identity = _check_private(db_path, "database", directory=False)

    try:
        conn = _open(db_path)
    except sqlite3.Error as exc:
        raise StorageError(
            f"cannot open database {db_path}: {exc}; the file was left unchanged"
        ) from exc
    with closing(conn):
        # SQLite opened the file by path: make sure nothing was swapped in meanwhile.
        if (
            _current_identity(data_dir) != dir_identity
            or _current_identity(db_path) != file_identity
        ):
            raise StorageError(
                f"data directory {data_dir} or database changed while it was being opened"
            )
        try:
            _checked_version(conn)
            verify_schema(conn)  # existing schema, before anything is changed
            migrate(conn)
            verify_schema(conn)
        except (sqlite3.DatabaseError, StorageError) as exc:
            raise StorageError(
                f"cannot use database {db_path}: {exc}; the file was left unchanged"
            ) from exc
    # Reuse the exclusive gate until initialization has finished; no nested OS lock.
    return Database(db_path, identity=file_identity, gate=gate)


def migrate(conn: sqlite3.Connection) -> int:
    """Apply pending migrations and return the resulting schema version.

    ``conn`` must be in autocommit mode (``isolation_level=None``). Each step
    verifies the schema before and after the migration inside its transaction
    and rolls back completely if anything fails.
    """
    version = _checked_version(conn)
    while version < SCHEMA_VERSION:
        conn.execute("BEGIN IMMEDIATE")
        try:
            # Re-read inside the write lock in case another process migrated meanwhile.
            version = _checked_version(conn)
            if version < SCHEMA_VERSION:
                verify_schema(conn)
                for statement in MIGRATIONS[version]:
                    conn.execute(statement)
                version += 1
                conn.execute(f"PRAGMA application_id = {APPLICATION_ID}")
                conn.execute(f"PRAGMA user_version = {version}")
                verify_schema(conn)
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    return version


def schema_version(conn: sqlite3.Connection) -> int:
    return int(conn.execute("PRAGMA user_version").fetchone()[0])


@dataclass(frozen=True)
class _TableShape:
    # (name, declared type, not null, default, primary-key position) per column
    columns: dict[str, tuple[str, str, int, str | None, int]]
    # (origin, unique, indexed columns); explicit indexes ("c") also carry their name
    indexes: frozenset[tuple[str, str, int, tuple[str, ...]]]


def verify_schema(conn: sqlite3.Connection) -> None:
    """Raise StorageError unless the schema matches the one the migrations produce.

    The reference is built by applying the same migrations to an in-memory
    database, so new migrations need no separate expected-schema definition.
    """
    rows = conn.execute("PRAGMA quick_check").fetchall()
    if [tuple(row) for row in rows] != [("ok",)]:
        raise StorageError("database integrity check failed")

    version = schema_version(conn)
    with closing(sqlite3.connect(":memory:", isolation_level=None)) as reference:
        for migration in MIGRATIONS[:version]:
            for statement in migration:
                reference.execute(statement)
        expected = _describe_schema(reference)
        expected_objects = _describe_triggers_and_views(reference)
    actual = _describe_schema(conn)
    actual_objects = _describe_triggers_and_views(conn)

    problems: list[str] = []
    for kind, name in expected_objects.keys() - actual_objects.keys():
        problems.append(f"missing {kind} {name!r}")
    for kind, name in actual_objects.keys() - expected_objects.keys():
        problems.append(f"unexpected {kind} {name!r}")
    for key in expected_objects.keys() & actual_objects.keys():
        if expected_objects[key] != actual_objects[key]:
            problems.append(f"{key[0]} {key[1]!r} has an unexpected definition")
    for table, shape in expected.items():
        found = actual.get(table)
        if found is None:
            problems.append(f"missing table {table!r}")
            continue
        for column in shape.columns.keys() - found.columns.keys():
            problems.append(f"missing column {table}.{column}")
        for column in found.columns.keys() - shape.columns.keys():
            problems.append(f"unexpected column {table}.{column}")
        for column in shape.columns.keys() & found.columns.keys():
            if shape.columns[column] != found.columns[column]:
                problems.append(f"column {table}.{column} has an unexpected definition")
        for index in shape.indexes - found.indexes:
            problems.append(f"missing index on {table}({', '.join(index[3])})")
        for index in found.indexes - shape.indexes:
            problems.append(f"unexpected index on {table}({', '.join(index[3])})")
    for table in actual.keys() - expected.keys():
        problems.append(f"unexpected table {table!r}")
    if problems:
        raise StorageError(
            f"schema version {version} is inconsistent: {'; '.join(sorted(problems))}"
        )


def _describe_triggers_and_views(
    conn: sqlite3.Connection,
) -> dict[tuple[str, str], tuple[str, str]]:
    """Map (type, name) to (table, SQL text) for every trigger and view.

    SQLite stores the CREATE statement verbatim, so the reference built from
    the migrations yields identical text; any other text means a changed object.
    """
    return {
        (str(kind), str(name)): (str(table), str(sql))
        for kind, name, table, sql in conn.execute(
            "SELECT type, name, tbl_name, sql FROM sqlite_master WHERE type IN ('trigger', 'view')"
        )
    }


def _describe_schema(conn: sqlite3.Connection) -> dict[str, _TableShape]:
    tables = [
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        )
    ]
    shapes: dict[str, _TableShape] = {}
    for table in tables:
        columns = {
            row[1]: (row[1], str(row[2]).upper(), int(row[3]), row[4], int(row[5]))
            for row in conn.execute("SELECT * FROM pragma_table_info(?)", (table,))
        }
        indexes = set()
        for _, name, unique, origin, _partial in conn.execute(
            "SELECT * FROM pragma_index_list(?)", (table,)
        ):
            indexed = tuple(
                str(row[2])
                for row in conn.execute(
                    "SELECT * FROM pragma_index_info(?) ORDER BY seqno", (name,)
                )
            )
            indexes.add((origin, name if origin == "c" else "", int(unique), indexed))
        shapes[table] = _TableShape(columns=columns, indexes=frozenset(indexes))
    return shapes


def _checked_version(conn: sqlite3.Connection) -> int:
    version = schema_version(conn)
    application_id = int(conn.execute("PRAGMA application_id").fetchone()[0])
    if version == 0:
        # Only a truly empty file is a new database; any table, index, view or
        # trigger means an existing database that AIDO must not adopt.
        has_objects = conn.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone()
        if has_objects or application_id not in (0, APPLICATION_ID):
            raise StorageError("the file is an SQLite database that was not created by AIDO")
        return 0
    if application_id != APPLICATION_ID:
        raise StorageError("the file is an SQLite database that was not created by AIDO")
    if version > SCHEMA_VERSION:
        raise StorageError(
            f"database schema version {version} is newer than supported version "
            f"{SCHEMA_VERSION}; update AIDO"
        )
    return version


def _open(path: Path) -> sqlite3.Connection:
    # mode=rw: SQLite never creates the file; AIDO creates it with private permissions.
    conn = sqlite3.connect(
        f"{path.as_uri()}?mode=rw",
        uri=True,
        timeout=BUSY_TIMEOUT_SECONDS,
        isolation_level=None,
        check_same_thread=True,
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _prepare_data_dir(data_dir: Path) -> None:
    if data_dir.is_symlink():
        raise StorageError(
            f"refusing to use data directory {data_dir}: it must not be a symbolic link"
        )
    if data_dir.exists():
        if not data_dir.is_dir():
            raise StorageError(f"data directory {data_dir} exists but is not a directory")
    else:
        try:
            # 0o700 keeps runtime data private on POSIX; ignored on Windows.
            data_dir.mkdir(parents=True, mode=0o700)
        except OSError as exc:
            raise StorageError(f"cannot create data directory {data_dir}: {_reason(exc)}") from exc
    if not os.access(data_dir, os.W_OK | (os.X_OK if _POSIX else 0)):
        # On Windows os.access only reflects the read-only attribute; ACL problems
        # surface as errors when the database is opened.
        raise StorageError(f"data directory {data_dir} is not writable")


def _create_private_file(path: Path) -> None:
    """Create ``path`` as an empty 0600 file unless it exists; never follow symlinks."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | _NOFOLLOW | getattr(os, "O_BINARY", 0)
    try:
        fd = os.open(path, flags, 0o600)
    except FileExistsError:
        return  # existing files (and symlinks) are checked, never replaced
    except OSError as exc:
        # Windows reports an existing directory as "Permission denied"; the
        # following type check then gives the precise reason.
        if os.path.lexists(path):
            return
        raise StorageError(f"cannot create database {path}: {_reason(exc)}") from exc
    os.close(fd)


def _check_private(path: Path, kind: str, *, directory: bool) -> FileIdentity:
    """Reject symlinks, wrong file types and (on POSIX) foreign or shared files."""
    try:
        st = os.lstat(path)
    except OSError as exc:
        raise StorageError(f"cannot inspect {kind} {path}: {_reason(exc)}") from exc
    if stat.S_ISLNK(st.st_mode):
        raise StorageError(f"refusing to use {kind} {path}: it must not be a symbolic link")
    if directory and not stat.S_ISDIR(st.st_mode):
        raise StorageError(f"{kind} {path} is not a directory")
    if not directory and not stat.S_ISREG(st.st_mode):
        raise StorageError(f"cannot use {kind} {path}: it exists but is not a regular file")
    if _POSIX:
        if st.st_uid != os.getuid():
            raise StorageError(f"refusing to use {kind} {path}: it is owned by another user")
        if st.st_mode & 0o077:
            private = "700" if directory else "600"
            raise StorageError(
                f"refusing to use {kind} {path}: permissions "
                f"{stat.S_IMODE(st.st_mode):04o} allow access by other users; "
                f"restrict them (e.g. chmod {private} '{path}') and start AIDO again"
            )
    return _identity_of(st)


def _current_identity(path: Path) -> FileIdentity | None:
    try:
        st = os.lstat(path)
    except OSError:
        return None
    return None if stat.S_ISLNK(st.st_mode) else _identity_of(st)


def _identity_of(st: os.stat_result) -> FileIdentity:
    return (st.st_dev, st.st_ino)


def _reason(exc: OSError) -> str:
    return exc.strerror or exc.__class__.__name__
