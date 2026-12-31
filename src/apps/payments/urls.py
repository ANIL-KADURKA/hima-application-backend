from django.urls import path

from apps.payments.cashfree_views import (
    CashfreeReturnView,
    CashfreeVerifyOrderView,
    CashfreeWebhookView,
)
from apps.payments.referral_views import AdminReferralRulesView, ReferralSummaryView
from apps.payments.views import (
    AdminCoinPackageDetailView,
    AdminCoinPackagesView,
    AdminPaymentOrderDetailView,
    AdminPaymentOrdersView,
    CallQuoteView,
    CoinPackagesView,
    CreatorEarningsView,
    PaymentOrderDetailView,
    PaymentOrderStatusView,
    PaymentOrdersView,
    PurchaseHistoryView,
    WalletSummaryView,
    WalletTransactionsView,
)

urlpatterns = [
    path(
        "admin/referrals/",
        AdminReferralRulesView.as_view(),
        name="admin-referral-rules",
    ),
    path("referrals/", ReferralSummaryView.as_view(), name="referral-summary"),
    path(
        "admin/coin-packages/",
        AdminCoinPackagesView.as_view(),
        name="admin-coin-packages",
    ),
    path(
        "admin/coin-packages/<uuid:package_id>/",
        AdminCoinPackageDetailView.as_view(),
        name="admin-coin-package-detail",
    ),
    path(
        "admin/orders/", AdminPaymentOrdersView.as_view(), name="admin-payment-orders"
    ),
    path(
        "admin/orders/<uuid:order_id>/",
        AdminPaymentOrderDetailView.as_view(),
        name="admin-payment-order-detail",
    ),
    path("creator/earnings/", CreatorEarningsView.as_view(), name="creator-earnings"),
    path("wallet/", WalletSummaryView.as_view(), name="wallet-summary"),
    path("coin-packages/", CoinPackagesView.as_view(), name="coin-packages"),
    path("orders/", PaymentOrdersView.as_view(), name="payment-orders"),
    path(
        "orders/<uuid:order_id>/verify/",
        CashfreeVerifyOrderView.as_view(),
        name="cashfree-verify-order",
    ),
    path(
        "orders/<uuid:order_id>/",
        PaymentOrderDetailView.as_view(),
        name="payment-order-detail",
    ),
    path(
        "orders/<uuid:order_id>/status/",
        PaymentOrderStatusView.as_view(),
        name="payment-order-status",
    ),
    path("purchases/", PurchaseHistoryView.as_view(), name="purchase-history"),
    path("cashfree/return/", CashfreeReturnView.as_view(), name="cashfree-return"),
    path(
        "webhooks/cashfree/",
        CashfreeWebhookView.as_view(),
        name="cashfree-webhook",
    ),
    path(
        "wallet/transactions/",
        WalletTransactionsView.as_view(),
        name="wallet-transactions",
    ),
    path("wallet/call-quote/", CallQuoteView.as_view(), name="wallet-call-quote"),
]
