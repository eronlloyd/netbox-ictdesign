from django.urls import include, path

from utilities.urls import get_model_urls

from . import views  # noqa: F401 (registers the model views)

urlpatterns = [
    path('location-profiles/', include(get_model_urls('netbox_ictdesign', 'locationprofile', detail=False))),
    path('location-profiles/<int:pk>/', include(get_model_urls('netbox_ictdesign', 'locationprofile'))),
]
