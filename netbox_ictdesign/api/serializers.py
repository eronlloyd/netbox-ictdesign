from dcim.api.serializers import LocationSerializer
from netbox.api.fields import ChoiceField
from netbox.api.serializers import NetBoxModelSerializer
from rest_framework import serializers

from ..models import CableTray, TrayRecord, TrayStatusChoices


class TrayRecordSerializer(NetBoxModelSerializer):
    url = serializers.HyperlinkedIdentityField(
        view_name='plugins-api:netbox_ictdesign-api:trayrecord-detail')
    location = LocationSerializer(nested=True, required=False, allow_null=True)

    class Meta:
        model = TrayRecord
        fields = ('id', 'url', 'display', 'name', 'location', 'description', 'as_of', 'data', 'tags',
                  'custom_fields', 'created', 'last_updated')
        read_only_fields = ('as_of',)
        brief_fields = ('id', 'url', 'display', 'name', 'description')


class CableTraySerializer(NetBoxModelSerializer):
    url = serializers.HyperlinkedIdentityField(
        view_name='plugins-api:netbox_ictdesign-api:cabletray-detail')
    record = TrayRecordSerializer(nested=True, read_only=True)
    status = ChoiceField(choices=TrayStatusChoices, read_only=True)

    class Meta:
        model = CableTray
        fields = ('id', 'url', 'display', 'record', 'name', 'width_mm', 'depth_mm', 'elevation_mm',
                  'cables', 'fill_pct', 'limit_pct', 'status', 'comments', 'tags', 'custom_fields',
                  'created', 'last_updated')
        read_only_fields = ('name', 'width_mm', 'depth_mm', 'elevation_mm', 'cables', 'fill_pct',
                            'limit_pct')
        brief_fields = ('id', 'url', 'display', 'name', 'status')


class TicketsSerializer(serializers.Serializer):
    """A log of closed tickets to apply to a tray record."""

    log = serializers.CharField(trim_whitespace=False, help_text='The CSV export, as text')
    through = serializers.DateField(required=False, help_text='The last day to apply')
    leave_out = serializers.BooleanField(
        default=False, help_text='Apply the rest when some rows are refused')
    dry_run = serializers.BooleanField(default=False, help_text='Say what it would do, and stop')
