from django.urls import path

from apps.communications.admin_pricing_view import AdminCallPricingView
from apps.communications.admin_views import (
    AdminCommunicationProviderConfigView,
    AdminCommunicationProviderRouteView,
    AdminCommunicationProvidersView,
)
from apps.communications.contact_block_view import (
    ContactBlockListView,
    ContactBlockView,
)
from apps.communications.views import (
    CallActionView,
    CallDetailsView,
    CallEndView,
    CallLeaveView,
    CallMissedView,
    CallRejectView,
    CallsView,
    ChatContactsView,
    ChatTokenView,
    ConversationHistoryView,
    ConversationMessagesView,
    ConversationPinView,
    ConversationReadView,
    ConversationsView,
    LiveStreamCohostView,
    LiveStreamEndView,
    LiveStreamJoinView,
    LiveStreamLeaveView,
    LiveStreamStartView,
    LiveStreamsView,
)
from apps.communications.webhook_views import DailyWebhookView

urlpatterns = [
    path(
        "admin/coin-pricing/", AdminCallPricingView.as_view(), name="admin-coin-pricing"
    ),
    path("blocks/", ContactBlockListView.as_view(), name="contact-block-list"),
    path("blocks/<uuid:user_id>/", ContactBlockView.as_view(), name="contact-block"),
    path("chat/token/", ChatTokenView.as_view(), name="chat-provider-token"),
    path("conversations/", ConversationsView.as_view(), name="conversations"),
    path("chat-contacts/", ChatContactsView.as_view(), name="chat-contacts"),
    path(
        "conversations/<uuid:conversation_id>/messages/",
        ConversationMessagesView.as_view(),
        name="conversation-messages",
    ),
    path(
        "conversations/<uuid:conversation_id>/read/",
        ConversationReadView.as_view(),
        name="conversation-read",
    ),
    path(
        "conversations/<uuid:conversation_id>/pin/",
        ConversationPinView.as_view(),
        name="conversation-pin",
    ),
    path(
        "conversations/<uuid:conversation_id>/history/",
        ConversationHistoryView.as_view(),
        name="conversation-history",
    ),
    path("calls/", CallsView.as_view(), name="calls"),
    path(
        "calls/<uuid:call_id>/missed/",
        CallMissedView.as_view(),
        name="call-missed",
    ),
    path(
        "calls/<uuid:call_id>/reject/",
        CallRejectView.as_view(),
        name="call-reject",
    ),
    path("calls/<uuid:call_id>/", CallDetailsView.as_view(), name="call-details"),
    path("calls/<uuid:call_id>/join/", CallActionView.as_view(), name="call-join"),
    path("calls/<uuid:call_id>/leave/", CallLeaveView.as_view(), name="call-leave"),
    path("calls/<uuid:call_id>/end/", CallEndView.as_view(), name="call-end"),
    path("live-streams/", LiveStreamsView.as_view(), name="live-streams"),
    path(
        "live-streams/<uuid:stream_id>/join/",
        LiveStreamJoinView.as_view(),
        name="live-stream-join",
    ),
    path(
        "live-streams/<uuid:stream_id>/start/",
        LiveStreamStartView.as_view(),
        name="live-stream-start",
    ),
    path(
        "live-streams/<uuid:stream_id>/co-hosts/",
        LiveStreamCohostView.as_view(),
        name="live-stream-cohosts",
    ),
    path(
        "live-streams/<uuid:stream_id>/leave/",
        LiveStreamLeaveView.as_view(),
        name="live-stream-leave",
    ),
    path(
        "live-streams/<uuid:stream_id>/end/",
        LiveStreamEndView.as_view(),
        name="live-stream-end",
    ),
    path(
        "admin/providers/",
        AdminCommunicationProvidersView.as_view(),
        name="admin-communication-providers",
    ),
    path(
        "admin/providers/<str:provider_code>/config/",
        AdminCommunicationProviderConfigView.as_view(),
        name="admin-communication-provider-config",
    ),
    path(
        "admin/providers/routes/<str:capability>/",
        AdminCommunicationProviderRouteView.as_view(),
        name="admin-communication-provider-route",
    ),
    path(
        "webhooks/daily/",
        DailyWebhookView.as_view(),
        name="daily-webhook",
    ),
]
