from django.contrib.admin.utils import NestedObjects
from django.db import router
from django.utils.translation import gettext_lazy as _

from .errors import SheetError


def require_reversible_row_delete(obj, *, pk=None):
    """Блокируем удаление, если откат save/undo не восстановит связанные строки."""
    pv = str(obj.pk if pk is None else pk)
    using = router.db_for_write(obj.__class__)
    collector = NestedObjects(using=using)
    collector.collect([obj])
    if collector.protected:
        raise SheetError(
            "revert_incomplete",
            _(
                "Delete is blocked: related rows are protected and would not be restored on revert."
            ),
            pk=pv,
            status=409,
        )
    root = obj._meta.model
    affected = 0
    for model, instances in collector.data.items():
        for instance in instances:
            if model == root and instance.pk == obj.pk:
                continue
            affected += 1
    for batches in collector.field_updates.values():
        for batch in batches:
            affected += len(batch)
    if affected:
        raise SheetError(
            "revert_incomplete",
            _(
                "Delete is blocked: related rows would be removed or changed and cannot be restored on revert."
            ),
            pk=pv,
            status=409,
        )