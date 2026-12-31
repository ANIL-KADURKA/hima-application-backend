from django.urls import path

from apps.users.views.account_deletion_view import AccountDeletionView
from apps.users.views.category_view import (
    InterestCategoriesView,
    InterestCategoryDetailView,
    MyInterestCategoriesView,
)
from apps.users.views.moderation_view import MyWarningsView, ReportView
from apps.users.views.portrait_view import ProfilePortraitView
from apps.users.views.social_view import (
    ClientsView,
    CreatorsView,
    FollowActionView,
    FollowersView,
    FollowingView,
    FriendRequestCancelView,
    FriendRequestRejectView,
    FriendRequestResponseView,
    FriendRequestsView,
    FriendsView,
    PublicUserProfileView,
    RecentCreatorsView,
)
from apps.users.views.support_view import SupportTicketsView, SupportTicketView
from apps.users.views.users_view import (
    UserOnboardingView,
    UserPreferencesView,
    UserProfileView,
    UserSelfView,
)

urlpatterns = [
    path("reports/", ReportView.as_view(), name="submit-report"),
    path("me/warnings/", MyWarningsView.as_view(), name="my-warnings"),
    path("me/support/", SupportTicketsView.as_view(), name="my-support-tickets"),
    path(
        "me/support/<uuid:ticket_id>/",
        SupportTicketView.as_view(),
        name="my-support-ticket",
    ),
    path("me/deletion/", AccountDeletionView.as_view(), name="account-deletion"),
    path("me/", UserSelfView.as_view(), name="user-self"),
    path("me/onboarding/", UserOnboardingView.as_view(), name="user-onboarding"),
    path("me/portrait/", ProfilePortraitView.as_view(), name="profile-portrait"),
    path("me/profile/", UserProfileView.as_view(), name="user-profile"),
    path("me/preferences/", UserPreferencesView.as_view(), name="user-preferences"),
    path("creators/", CreatorsView.as_view(), name="user-creators"),
    path("creators/recent/", RecentCreatorsView.as_view(), name="recent-creators"),
    path("clients/", ClientsView.as_view(), name="user-clients"),
    path(
        "interest-categories/",
        InterestCategoriesView.as_view(),
        name="interest-categories",
    ),
    path(
        "interest-categories/<uuid:category_id>/",
        InterestCategoryDetailView.as_view(),
        name="interest-category-detail",
    ),
    path(
        "me/interest-categories/",
        MyInterestCategoriesView.as_view(),
        name="my-interest-categories",
    ),
    path(
        "<uuid:user_id>/profile/",
        PublicUserProfileView.as_view(),
        name="public-user-profile",
    ),
    path("me/followers/", FollowersView.as_view(), name="user-followers"),
    path("me/following/", FollowingView.as_view(), name="user-following"),
    path("friends/", FriendsView.as_view(), name="user-friends"),
    path(
        "<uuid:user_id>/follow/",
        FollowActionView.as_view(),
        name="user-follow-action",
    ),
    path("friend-requests/", FriendRequestsView.as_view(), name="friend-requests"),
    path(
        "friend-requests/<uuid:request_id>/accept/",
        FriendRequestResponseView.as_view(),
        name="friend-request-accept",
    ),
    path(
        "friend-requests/<uuid:request_id>/reject/",
        FriendRequestRejectView.as_view(),
        name="friend-request-reject",
    ),
    path(
        "friend-requests/<uuid:request_id>/cancel/",
        FriendRequestCancelView.as_view(),
        name="friend-request-cancel",
    ),
]
