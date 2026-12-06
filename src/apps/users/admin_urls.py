from django.urls import path

from apps.users.views.admin_interest_view import (
    AdminInterestCategoriesView,
    AdminInterestCategoryDetailView,
)
from apps.users.views.admin_view import (
    AdminRolesView,
    AdminUserRolesView,
    AdminUserStatusView,
    AdminUsersView,
)

urlpatterns = [
    path(
        "interest-categories/",
        AdminInterestCategoriesView.as_view(),
        name="admin-interest-categories",
    ),
    path(
        "interest-categories/<uuid:category_id>/",
        AdminInterestCategoryDetailView.as_view(),
        name="admin-interest-category-detail",
    ),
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
