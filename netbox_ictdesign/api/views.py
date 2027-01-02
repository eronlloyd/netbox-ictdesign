from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404
from netbox.api.viewsets import NetBoxModelViewSet
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from .. import filtersets, trays
from ..models import CableTray, TrayRecord
from .serializers import CableTraySerializer, TicketsSerializer, TrayRecordSerializer


class TrayRecordViewSet(NetBoxModelViewSet):
    queryset = TrayRecord.objects.select_related('location').prefetch_related('tags')
    serializer_class = TrayRecordSerializer
    filterset_class = filtersets.TrayRecordFilterSet

    @action(detail=True, methods=['post'], url_path='tickets')
    def tickets(self, request, pk=None):
        """Apply a log of closed tickets, all or nothing unless ``leave_out`` is true."""
        if not request.user.has_perm('netbox_ictdesign.change_trayrecord'):
            raise PermissionDenied('This needs permission to change tray records.')
        asked = TicketsSerializer(data=request.data)
        asked.is_valid(raise_exception=True)
        log, through = asked.validated_data['log'], asked.validated_data.get('through')
        with transaction.atomic():
            allowed = TrayRecord.objects.restrict(request.user, 'change')
            record = get_object_or_404(allowed.select_for_update(of=('self',)), pk=pk)
            try:
                found = trays.apply_tickets(record.data, log, through.isoformat() if through else '')
                refused = found.refused and not asked.validated_data['leave_out']
                saves = bool(found.done) and not refused and not asked.validated_data['dry_run']
                if saves:
                    record.snapshot()
                    record.data = found.data
                    record.full_clean()
                    record.save()
            except (ValueError, ValidationError) as e:
                return Response({'detail': str(e)}, status=400)
        answer = {'saved': saves, 'as_of': found.as_of, 'done': found.done,
                  'refused': found.refused, 'skipped': found.skipped}
        return Response(answer, status=409 if refused and not asked.validated_data['dry_run'] else 200)


class CableTrayViewSet(NetBoxModelViewSet):
    """The trays of the records. They come and go with their record; notes and tags can change."""

    queryset = CableTray.objects.select_related('record').prefetch_related('tags')
    serializer_class = CableTraySerializer
    filterset_class = filtersets.CableTrayFilterSet
    http_method_names = ['get', 'patch', 'head', 'options']
