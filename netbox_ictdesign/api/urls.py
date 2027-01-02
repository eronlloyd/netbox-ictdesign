from netbox.api.routers import NetBoxRouter

from . import views

app_name = 'netbox_ictdesign'

router = NetBoxRouter()
router.register('tray-records', views.TrayRecordViewSet)
router.register('cable-trays', views.CableTrayViewSet)
urlpatterns = router.urls
