import pytest

from demo.shop.models import (
    RevertChildCascade,
    RevertChildProtect,
    RevertChildSetNull,
    RevertParent,
)
from modelsheet.models import Operation

pytestmark = pytest.mark.django_db(transaction=True)

BASE = "/admin/shop/revertparent/sheet/"
CHILD_BASE = "/admin/shop/revertchildcascade/sheet/"


def post_sheet(api, route, payload):
    return api.post(BASE + route + "/", payload, content_type="application/json")


def load_sheet(api, **params):
    params.setdefault("sort", '[{"field":"pk","dir":"asc"}]')
    response = api.get(BASE + "rows/", params)
    assert response.status_code == 200, response.content
    return response.json()


def load_child_sheet(api, **params):
    params.setdefault("sort", '[{"field":"pk","dir":"asc"}]')
    response = api.get(CHILD_BASE + "rows/", params)
    assert response.status_code == 200, response.content
    return response.json()


def post_child_sheet(api, route, payload):
    return api.post(CHILD_BASE + route + "/", payload, content_type="application/json")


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
    victim = RevertParent.objects.create(name="victim")
    RevertChildCascade.objects.create(parent=victim, label="child")
    response = delete_parent(revert_api, victim)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "revert_incomplete"
    assert RevertParent.objects.filter(pk=victim.pk).exists()
    assert RevertChildCascade.objects.filter(parent=victim).exists()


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


def test_same_save_batch_child_parent_link_and_parent_delete_rolls_back(revert_api):
    victim = RevertParent.objects.create(name="victim")
    holder = RevertParent.objects.create(name="holder")
    child = RevertChildCascade.objects.create(parent=holder, label="kid")
    ops_before = Operation.objects.count()
    child_view = load_child_sheet(revert_api)
    child_row = next(row for row in child_view["rows"] if row["pk"] == str(child.pk))
    parent_view = load_sheet(revert_api)
    victim_row = next(row for row in parent_view["rows"] if row["pk"] == str(victim.pk))
    payload = {
        "snapshot": child_view["snapshot"],
        "view_state": child_view["state"],
        "idempotency_key": "batch-child-parent-delete",
        "changes": [
            {
                "pk": str(child.pk),
                "version": child_row["version"],
                "values": {"parent": str(victim.pk)},
            }
        ],
        "deletes": [{"pk": str(victim.pk), "version": victim_row["version"]}],
    }
    response = post_child_sheet(revert_api, "save", payload)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "revert_incomplete"
    child.refresh_from_db()
    assert child.parent_id == holder.pk
    assert RevertParent.objects.filter(pk=victim.pk).exists()
    assert Operation.objects.count() == ops_before


def test_delete_and_undo_succeed_without_related_rows(revert_api):
    parent = RevertParent.objects.create(name="lone-parent")
    response = delete_parent(revert_api, parent, key="lone-delete")
    assert response.status_code == 200, response.content
    assert not RevertParent.objects.filter(pk=parent.pk).exists()
    undo = post_sheet(revert_api, "undo", {"idempotency_key": "lone-undo"})
    assert undo.status_code == 200, undo.content
    assert RevertParent.objects.filter(pk=parent.pk, name="lone-parent").exists()