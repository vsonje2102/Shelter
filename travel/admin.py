"""Who works for accounts or reads everything in travel. Only accounts see this page and give or take it; a super user without
it sees nothing. Nothing else of travel is in admin. Admin itself opens only for a login with "Staff status"."""

from django.contrib import admin
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.db import ProgrammingError, transaction

from travel import constants as c
from travel.access import viewer_of, working
from travel.models import Access
from travel.services.history import note


def runs(request):
    viewer = viewer_of(request)
    try:
        with transaction.atomic():      # admin draws some pages inside a transaction, which an error would end
            return bool(viewer and request.user.is_active and viewer.accounts)
    except ProgrammingError:
        return False    # the table is not there yet, and every page of admin asks


def is_last(row):
    """Without this one nobody could give access any more."""
    others = working(Access.objects.filter(level=c.ACCOUNTS, user__is_active=True, user__is_staff=True)).exclude(pk=row.pk)
    return row.level == c.ACCOUNTS and not others.exists()


@admin.register(Access)
class AccessAdmin(admin.ModelAdmin):
    list_display = ("user", "level", "given_by", "given_at")
    fields = ("user", "level")

    def has_module_permission(self, request):
        return runs(request)

    def has_view_permission(self, request, obj=None):
        return runs(request)

    def has_add_permission(self, request):
        return runs(request)

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return runs(request) and not (obj and is_last(obj))

    def get_actions(self, request):
        return {}

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "user":
            kwargs["queryset"] = User.objects.filter(is_active=True, travel_access__isnull=True).order_by("username")
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def save_model(self, request, obj, form, change):
        obj.given_by = request.user.get_username()
        super().save_model(request, obj, form, change)
        note(None, c.ACCOUNTS, "access_given", viewer_of(request), login=obj.user.get_username(), level=obj.level, text=str(obj))

    @transaction.atomic
    def delete_model(self, request, obj):
        list(Access.objects.select_for_update())
        if is_last(obj):
            raise PermissionDenied
        note(None, c.ACCOUNTS, "access_taken", viewer_of(request), login=obj.user.get_username(), level=obj.level, text=str(obj))
        super().delete_model(request, obj)
