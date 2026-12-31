from django.urls import path

from apps.users.views.account_deletion_view import (
    AdminAccountDeletionListView,
    AdminCompleteAccountDeletionView,
)
from apps.users.views.admin_interest_view import (
    AdminInterestCategoriesView,
    AdminInterestCategoryDetailView,
    AdminUserInterestCategoriesView,
)
from apps.users.views.admin_view import (
    AdminRolesView,
    AdminUserRolesView,
    AdminUserStatusView,
    AdminUsersView,
)
from apps.users.views.moderation_view import AdminReportReviewView, AdminReportsView
from apps.users.views.support_view import (
    AdminSupportTicketsView,
    AdminSupportTicketView,
)

urlpatterns = [
    path("reports/", AdminReportsView.as_view(), name="admin-reports"),
    path(
        "reports/<uuid:report_id>/review/",
        AdminReportReviewView.as_view(),
        name="admin-report-review",
    ),
    path("support/", AdminSupportTicketsView.as_view(), name="admin-support-tickets"),
    path(
        "support/<uuid:ticket_id>/",
        AdminSupportTicketView.as_view(),
        name="admin-support-ticket",
    ),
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
        "account-deletions/",
        AdminAccountDeletionListView.as_view(),
        name="admin-account-deletions",
    ),
    path(
        "account-deletions/<uuid:user_id>/complete/",
        AdminCompleteAccountDeletionView.as_view(),
        name="admin-complete-account-deletion",
    ),
    path(
        "users/<uuid:user_id>/interest-categories/",
        AdminUserInterestCategoriesView.as_view(),
        name="admin-user-interest-categories",
    ),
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
