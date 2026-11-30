import pytest

from demo.shop.models import (
    RevertChildCascade,
    RevertChildProtect,
    RevertChildSetNull,
    RevertParent,
)

pytestmark = pytest.mark.django_db(transaction=True)

BASE = "/admin/shop/revertparent/sheet/"


def post_sheet(api, route, payload):
    return api.post(BASE + route + "/", payload, content_type="application/json")


def load_sheet(api, **params):
    params.setdefault("sort", '[{"field":"pk","dir":"asc"}]')
    response = api.get(BASE + "rows/", params)
    assert response.status_code == 200, response.content
    return response.json()


def delete_parent(api, parent, key="revert-delete"):
    view = load_sheet(api)
    row = next(r for r in view["rows"] if r["pk"] == str(parent.pk))
    payload = {
        "snapshot": view["snapshot"],
        "view_state": view["state"],
        "idempotency_key": key,
        "changes": [],
        "deletes": [{"pk": str(parent.pk), "version": row["version"]}],
    }
    return post_sheet(api, "save", payload)


def create_parent(api, name, key="revert-create"):
    view = load_sheet(api)
    payload = {
        "snapshot": view["snapshot"],
        "view_state": view["state"],
        "idempotency_key": key,
        "changes": [],
        "creates": [{"temp_id": "new:1", "values": {"name": name}}],
    }
    return post_sheet(api, "save", payload)


@pytest.fixture
def revert_api(api):
    return api


def test_sheet_delete_refused_with_cascade_child(revert_api):
    parent = RevertParent.objects.create(name="parent-cascade")
    RevertChildCascade.objects.create(parent=parent, label="child")
    response = delete_parent(revert_api, parent)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "revert_incomplete"
    assert RevertParent.objects.filter(pk=parent.pk).exists()
    assert RevertChildCascade.objects.filter(parent=parent).exists()


def test_sheet_delete_refused_with_set_null_child(revert_api):
    parent = RevertParent.objects.create(name="parent-set-null")
    RevertChildSetNull.objects.create(parent=parent, label="child")
    response = delete_parent(revert_api, parent)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "revert_incomplete"
    assert RevertParent.objects.filter(pk=parent.pk).exists()


def test_sheet_delete_refused_with_protect_child(revert_api):
    parent = RevertParent.objects.create(name="parent-protect")
    RevertChildProtect.objects.create(parent=parent, label="child")
    response = delete_parent(revert_api, parent)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "revert_incomplete"


def test_undo_create_refused_when_cascade_child_added_after_save(revert_api):
    saved = create_parent(revert_api, "undo-parent", key="create-parent")
    assert saved.status_code == 200, saved.content
    parent = RevertParent.objects.get(name="undo-parent")
    RevertChildCascade.objects.create(parent=parent, label="late-child")
    undo = post_sheet(revert_api, "undo", {"idempotency_key": "undo-create"})
    assert undo.status_code == 409
    assert undo.json()["error"]["code"] == "revert_incomplete"
    assert RevertParent.objects.filter(pk=parent.pk).exists()
    assert RevertChildCascade.objects.filter(parent=parent).exists()


def test_delete_and_undo_succeed_without_related_rows(revert_api):
    parent = RevertParent.objects.create(name="lone-parent")
    response = delete_parent(revert_api, parent, key="lone-delete")
    assert response.status_code == 200, response.content
    assert not RevertParent.objects.filter(pk=parent.pk).exists()
    undo = post_sheet(revert_api, "undo", {"idempotency_key": "lone-undo"})
    assert undo.status_code == 200, undo.content
    assert RevertParent.objects.filter(pk=parent.pk, name="lone-parent").exists()