from django.urls import path

from apps.users.views.admin_view import (
    AdminRolesView,
    AdminUserRolesView,
    AdminUserStatusView,
    AdminUsersView,
)

urlpatterns = [
    path("users/", AdminUsersView.as_view(), name="admin-users"),
    path(
        "users/<uuid:user_id>/status/",
        AdminUserStatusView.as_view(),
        name="admin-user-status",
    ),
    path(
        "users/<uuid:user_id>/roles/",
        AdminUserRolesView.as_view(),
        name="admin-user-roles",
    ),
    path("roles/", AdminRolesView.as_view(), name="admin-roles"),
]
