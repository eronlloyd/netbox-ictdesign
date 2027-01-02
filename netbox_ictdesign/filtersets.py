import django_filters
from django.db.models import Q
from netbox.filtersets import NetBoxModelFilterSet

from .models import CableTray, TrayRecord, TrayStatusChoices


class TrayRecordFilterSet(NetBoxModelFilterSet):
    class Meta:
        model = TrayRecord
        fields = ('id', 'name', 'location', 'as_of')

    def search(self, queryset, name, value):
        return queryset.filter(Q(name__icontains=value) | Q(description__icontains=value))


class CableTrayFilterSet(NetBoxModelFilterSet):
    record_id = django_filters.ModelMultipleChoiceFilter(queryset=TrayRecord.objects.all())
    status = django_filters.MultipleChoiceFilter(choices=TrayStatusChoices)

    class Meta:
        model = CableTray
        fields = ('id', 'name', 'cables', 'fill_pct')

    def search(self, queryset, name, value):
        return queryset.filter(Q(name__icontains=value) | Q(comments__icontains=value))
