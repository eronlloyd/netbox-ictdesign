from django.urls import include, path

from utilities.urls import get_model_urls

from . import views  # noqa: F401 (registers the model views)

urlpatterns = [
    path('health/', views.HealthReportView.as_view(), name='health'),
    path('location-profiles/', include(get_model_urls('netbox_ictdesign', 'locationprofile', detail=False))),
    path('location-profiles/<int:pk>/', include(get_model_urls('netbox_ictdesign', 'locationprofile'))),
    path('tray-records/', include(get_model_urls('netbox_ictdesign', 'trayrecord', detail=False))),
    path('tray-records/<int:pk>/', include(get_model_urls('netbox_ictdesign', 'trayrecord'))),
    path('cable-trays/', include(get_model_urls('netbox_ictdesign', 'cabletray', detail=False))),
    path('cable-trays/<int:pk>/', include(get_model_urls('netbox_ictdesign', 'cabletray'))),
]
