from taskhub.api import create_task, get_task, list_tasks


def test_create_and_get(store):
    assert create_task(store, {"id": "t1", "title": " First "})[0] == 201
    assert create_task(store, {"id": "t1", "title": "dup"})[0] == 409
    assert create_task(store, {"id": "Bad Id", "title": "x"})[0] == 400
    assert create_task(store, {"id": "t2", "title": "x", "depends_on": ["nope"]})[0] == 400
    code, body = get_task(store, "t1")
    assert code == 200 and body["title"] == "First"


def test_list_filters_by_status(store):
    create_task(store, {"id": "t1", "title": "one"})
    code, body = list_tasks(store, status="queued")
    assert code == 200 and body["total"] == 1
    assert list_tasks(store, status="bogus")[0] == 400
