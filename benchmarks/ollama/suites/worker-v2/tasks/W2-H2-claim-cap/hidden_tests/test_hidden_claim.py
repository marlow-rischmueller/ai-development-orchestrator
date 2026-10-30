import threading

import pytest

from taskhub.models import Status, Task
from taskhub.scheduler import claim_next
from taskhub.store import Store


def make(tmp_path, count, **kw):
    store = Store(tmp_path / "t.db")
    for n in range(count):
        store.add(Task(f"t{n:02d}", f"T{n}", priority=n, **kw))
    return store


def run_threads(n, target):
    barrier = threading.Barrier(n)
    errors = []

    def wrapped(i):
        barrier.wait()
        try:
            target(i)
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=wrapped, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(120)
    return errors


def test_sequential_claims_follow_priority_and_dependencies(tmp_path):
    store = Store(tmp_path / "t.db")
    store.add(Task("dep", "D", priority=5))
    store.add(Task("a", "A", priority=1, depends_on=["dep"]))
    store.add(Task("b", "B", priority=3))
    assert claim_next(store).id == "b"
    assert claim_next(store).id == "dep"
    assert claim_next(store) is None
    store.transition("dep", Status.RUNNING, Status.DONE)
    assert claim_next(store).id == "a"


def test_concurrent_workers_never_get_the_same_task(tmp_path):
    make(tmp_path, 20)
    claimed = []
    lock = threading.Lock()

    def worker(_):
        store = Store(tmp_path / "t.db")
        while True:
            task = claim_next(store)
            if task is None:
                return
            with lock:
                claimed.append(task.id)

    assert run_threads(8, worker) == []
    assert sorted(claimed) == [f"t{n:02d}" for n in range(20)]
    assert all(t.attempts == 1 for t in Store(tmp_path / "t.db").all())


def test_the_cap_holds_under_concurrency(tmp_path):
    make(tmp_path, 10)
    results = []
    lock = threading.Lock()

    def worker(_):
        task = claim_next(Store(tmp_path / "t.db"), max_running=3)
        with lock:
            results.append(task)

    assert run_threads(8, worker) == []
    assert len([r for r in results if r is not None]) == 3
    store = Store(tmp_path / "t.db")
    running = [t for t in store.all() if t.status is Status.RUNNING]
    assert len(running) == 3
    assert claim_next(store, max_running=3) is None
    store.transition(running[0].id, Status.RUNNING, Status.DONE)
    assert claim_next(store, max_running=3) is not None
    assert claim_next(store, max_running=3) is None


def test_a_chain_is_started_once_even_with_many_workers(tmp_path):
    store = Store(tmp_path / "t.db")
    store.add(Task("a", "A"))
    store.add(Task("b", "B", depends_on=["a"]))
    results = []

    def worker(_):
        results.append(claim_next(Store(tmp_path / "t.db")))

    assert run_threads(6, worker) == []
    assert [r.id for r in results if r is not None] == ["a"]


@pytest.mark.parametrize("cap", [0, -1])
def test_the_cap_must_be_positive(tmp_path, cap):
    with pytest.raises(ValueError):
        claim_next(make(tmp_path, 1), max_running=cap)


CHILD = """
import sys, time
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from taskhub.scheduler import claim_next
from taskhub.store import Store
store = Store(sys.argv[2])
go = Path(sys.argv[3])
cap = None if sys.argv[4] == "-" else int(sys.argv[4])
once = sys.argv[5] == "once"
while not go.exists():
    time.sleep(0.005)
while True:
    task = claim_next(store, max_running=cap)
    print("CLAIM", task.id if task else "-")
    if task is None or once:
        break
"""


def claims_from_processes(tmp_path, count, cap, mode):
    import subprocess
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    go = tmp_path / "go"
    procs = [
        subprocess.Popen(
            [sys.executable, "-c", CHILD, str(root), str(tmp_path / "t.db"), str(go),
             "-" if cap is None else str(cap), mode],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        for _ in range(count)
    ]
    go.write_text("go")
    claimed = []
    for proc in procs:
        try:
            out, err = proc.communicate(timeout=180)
        except subprocess.TimeoutExpired:
            proc.kill()
            out, err = proc.communicate()
        assert proc.returncode == 0, err
        claimed += [line.split()[1] for line in out.splitlines() if line.startswith("CLAIM")]
    return [c for c in claimed if c != "-"]


def test_separate_processes_never_get_the_same_task(tmp_path):
    make(tmp_path, 12)
    claimed = claims_from_processes(tmp_path, 4, None, "loop")
    assert sorted(claimed) == [f"t{n:02d}" for n in range(12)]


def test_the_cap_holds_across_processes(tmp_path):
    make(tmp_path, 8)
    claimed = claims_from_processes(tmp_path, 5, 2, "once")
    assert len(claimed) == 2 and len(set(claimed)) == 2
    running = [t for t in Store(tmp_path / "t.db").all() if t.status is Status.RUNNING]
    assert len(running) == 2
