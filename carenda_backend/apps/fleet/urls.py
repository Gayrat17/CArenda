from django.urls import path

from apps.fleet.views import (
    BootstrapAPIView,
    CarDetailAPIView,
    CarListCreateAPIView,
    ClientContractExcelExportAPIView,
    ClientDashboardAPIView,
    ContractCalculateAPIView,
    ContractCancelPaymentAPIView,
    ContractCloseAPIView,
    ContractDetailAPIView,
    ContractExcelExportAPIView,
    ContractListCreateAPIView,
    ContractReminderAPIView,
    ContractTransferAPIView,
    DashboardAPIView,
    DriverDetailAPIView,
    DriverListCreateAPIView,
    DriverUnlinkTelegramAPIView,
    ExportExcelAPIView,
    MonthReportAPIView,
    OverduePaymentsAPIView,
    PaymentPayAPIView,
    PaymentPostponeAPIView,
    PaymentPromiseAPIView,
    UserScheduleAPIView,
)

urlpatterns = [
    # Bootstrap (Single-request initialization)
    path("bootstrap/", BootstrapAPIView.as_view(), name="fleet-bootstrap"),
    # Dashboard
    path("dashboard/", DashboardAPIView.as_view(), name="fleet-dashboard"),
    # Month report
    path("reports/monthly/", MonthReportAPIView.as_view(), name="fleet-report-monthly"),
    # Excel Export
    path("export/excel/", ExportExcelAPIView.as_view(), name="fleet-export-excel"),
    # Cars
    path("cars/", CarListCreateAPIView.as_view(), name="fleet-cars-list-create"),
    path("cars/<int:pk>/", CarDetailAPIView.as_view(), name="fleet-car-detail"),
    # Drivers
    path("drivers/", DriverListCreateAPIView.as_view(), name="fleet-drivers-list-create"),
    path("drivers/<int:pk>/", DriverDetailAPIView.as_view(), name="fleet-driver-detail"),
    path(
        "drivers/<int:pk>/unlink-telegram/",
        DriverUnlinkTelegramAPIView.as_view(),
        name="fleet-driver-unlink-telegram",
    ),
    # Contracts
    path(
        "contracts/calculate/", ContractCalculateAPIView.as_view(), name="fleet-contract-calculate"
    ),
    path("contracts/", ContractListCreateAPIView.as_view(), name="fleet-contracts-list-create"),
    path("contracts/<int:pk>/", ContractDetailAPIView.as_view(), name="fleet-contract-detail"),
    path("contracts/<int:pk>/close/", ContractCloseAPIView.as_view(), name="fleet-contract-close"),
    path(
        "contracts/<int:pk>/transfer/",
        ContractTransferAPIView.as_view(),
        name="fleet-contract-transfer",
    ),
    path(
        "contracts/<int:pk>/cancel-payment/",
        ContractCancelPaymentAPIView.as_view(),
        name="fleet-contract-cancel-payment",
    ),
    path(
        "contracts/<int:pk>/reminder/",
        ContractReminderAPIView.as_view(),
        name="fleet-contract-reminder",
    ),
    path(
        "contracts/<int:pk>/export/excel/",
        ContractExcelExportAPIView.as_view(),
        name="fleet-contract-export-excel",
    ),
    # Payments
    path("payments/overdue/", OverduePaymentsAPIView.as_view(), name="fleet-payments-overdue"),
    path("payments/<int:pk>/pay/", PaymentPayAPIView.as_view(), name="fleet-payment-pay"),
    path(
        "payments/<int:pk>/postpone/",
        PaymentPostponeAPIView.as_view(),
        name="fleet-payment-postpone",
    ),
    path(
        "payments/<int:pk>/promise/",
        PaymentPromiseAPIView.as_view(),
        name="fleet-payment-promise",
    ),
    # Client / User (Driver) Read-only Schedule & Dedicated Dashboard
    path("my-schedule/", UserScheduleAPIView.as_view(), name="my-schedule"),
    path("client/my-contracts/", UserScheduleAPIView.as_view(), name="client-my-contracts"),
    path("client/dashboard/", ClientDashboardAPIView.as_view(), name="client-dashboard"),
    path(
        "client/contracts/<int:pk>/export/excel/",
        ClientContractExcelExportAPIView.as_view(),
        name="client-contract-export-excel",
    ),
]
