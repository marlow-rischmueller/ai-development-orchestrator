import pytest

from minitask.graph import find_cycle, unknown_dependencies
from minitask.models import Task
from minitask.store import Store


def _is_cycle(ids: list[str], tasks: list[Task]) -> bool:
    deps = {t.id: set(t.depends_on) for t in tasks}
    return (
        len(ids) >= 2
        and ids[0] == ids[-1]
        and all(b in deps[a] for a, b in zip(ids, ids[1:], strict=False))
    )


def test_no_cycle() -> None:
    tasks = [Task("a", "A"), Task("b", "B", depends_on=["a"]), Task("c", "C", depends_on=["a", "b"])]
    assert find_cycle(tasks) is None


def test_cycles_are_found() -> None:
    tasks = [
        Task("a", "A", depends_on=["b"]),
        Task("b", "B", depends_on=["c"]),
        Task("c", "C", depends_on=["a"]),
        Task("d", "D"),
    ]
    cycle = find_cycle(tasks)
    assert cycle is not None and _is_cycle(cycle, tasks)
    assert set(cycle) == {"a", "b", "c"}


def test_self_dependency() -> None:
    tasks = [Task("a", "A", depends_on=["a"])]
    assert find_cycle(tasks) == ["a", "a"]


def test_unknown_dependencies_are_ignored_by_the_cycle_search() -> None:
    tasks = [Task("a", "A", depends_on=["x", "y"]), Task("b", "B", depends_on=["a"])]
    assert find_cycle(tasks) is None
    assert unknown_dependencies(tasks) == {"a": ["x", "y"]}
    assert unknown_dependencies([Task("a", "A")]) == {}


def test_store_validate_messages() -> None:
    store = Store()
    store.add(Task("a", "A", depends_on=["b"]))
    store.add(Task("b", "B", depends_on=["a"]))
    with pytest.raises(ValueError, match=r"cycle: (a -> b -> a|b -> a -> b)"):
        store.validate()
    store = Store()
    store.add(Task("a", "A", depends_on=["ghost"]))
    with pytest.raises(ValueError, match="unknown dependency") as info:
        store.validate()
    assert "ghost" in str(info.value)
    store = Store()
    store.add(Task("a", "A"))
    store.validate()


def test_long_chain_without_recursion_error() -> None:
    tasks = [Task(f"t{i}", "x", depends_on=[f"t{i + 1}"]) for i in range(1000)]
    tasks.append(Task("t1000", "end"))
    assert find_cycle(tasks) is None
    tasks[-1].depends_on.append("t0")
    cycle = find_cycle(tasks)
    assert cycle is not None and _is_cycle(cycle, tasks) and len(cycle) == 1002
