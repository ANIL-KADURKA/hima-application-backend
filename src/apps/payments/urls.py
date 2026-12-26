from django.urls import path

from apps.payments.views import (
    CallQuoteView,
    CoinPackagesView,
    PurchaseHistoryView,
    WalletSummaryView,
    WalletTransactionsView,
)

urlpatterns = [
    path("wallet/", WalletSummaryView.as_view(), name="wallet-summary"),
    path("coin-packages/", CoinPackagesView.as_view(), name="coin-packages"),
    path("purchases/", PurchaseHistoryView.as_view(), name="purchase-history"),
    path(
        "wallet/transactions/",
        WalletTransactionsView.as_view(),
        name="wallet-transactions",
    ),
    path("wallet/call-quote/", CallQuoteView.as_view(), name="wallet-call-quote"),
]
