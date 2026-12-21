"""Permission-aware CRUD and per-trip reads for China trip extensions."""

import uuid

from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from adventures.access.audience import is_member
from adventures.models import Collection, Location, Lodging, Transportation
from adventures.permissions import IsOwnerOrSharedWithFullAccess

from china_ext.openapi import (
    CHINA_TAG,
    TripExtensionBatchSerializer,
    TripExtensionDetailSerializer,
    TripExtensionWriteSerializer,
)
from .models import LocationExtension, LodgingExtension, TransportationExtension
from .serializers import (
    LocationExtensionSerializer,
    LodgingExtensionSerializer,
    TransportationExtensionSerializer,
)

_KIND_PARAMETER = OpenApiParameter(
    'kind', str, OpenApiParameter.PATH,
    description='`transportation`, `lodging` or `location`.',
)
_TRIP_ID_PARAMETER = OpenApiParameter(
    'trip_id', str, OpenApiParameter.QUERY, required=True,
    description='The trip (collection) whose records are listed.',
)
_DELETED = OpenApiResponse(description='The extension was removed; the trip record itself stays.')

RESOURCES = {
    'transportation': {
        'parent_model': Transportation,
        'extension_model': TransportationExtension,
        'parent_field': 'transportation',
        'serializer_class': TransportationExtensionSerializer,
        'trip_lookup': 'collection',
    },
    'lodging': {
        'parent_model': Lodging,
        'extension_model': LodgingExtension,
        'parent_field': 'lodging',
        'serializer_class': LodgingExtensionSerializer,
        'trip_lookup': 'collection',
    },
    'location': {
        'parent_model': Location,
        'extension_model': LocationExtension,
        'parent_field': 'location',
        'serializer_class': LocationExtensionSerializer,
        'trip_lookup': 'collections',
    },
}


def _resource(kind):
    try:
        return RESOURCES[kind]
    except KeyError:
        raise NotFound('未知的行程扩展类型。') from None


def _extension_data(resource, parent):
    extension = getattr(parent, 'china_ext', None)
    serializer_class = resource['serializer_class']
    if extension is None:
        return {field: None for field in serializer_class.Meta.fields}
    return serializer_class(extension).data


def _payload(data):
    if not isinstance(data, dict):
        raise serializers.ValidationError({'china_ext': '请求体必须是 JSON 对象。'})
    payload = data.get('china_ext', data)
    if not isinstance(payload, dict):
        raise serializers.ValidationError({'china_ext': '必须是 JSON 对象。'})
    return payload


class TripExtensionPermissionView(APIView):
    permission_classes = [IsOwnerOrSharedWithFullAccess]
    openapi_tags = [CHINA_TAG]

    def get_parent(self, request, resource, object_id):
        parent = get_object_or_404(resource['parent_model'], pk=object_id)
        permission = IsOwnerOrSharedWithFullAccess()
        if not permission.has_object_permission(request, self, parent):
            raise PermissionDenied('你没有权限访问该行程条目。')
        return parent


class TripExtensionBatchView(TripExtensionPermissionView):
    @extend_schema(
        operation_id='china_trip_ext_batch_retrieve',
        parameters=[_KIND_PARAMETER, _TRIP_ID_PARAMETER],
        responses=TripExtensionBatchSerializer,
    )
    def get(self, request, kind):
        """List the China extensions of one trip

        Records without an extension are listed too, with every field `null`.
        """
        resource = _resource(kind)
        trip_id = request.query_params.get('trip_id')
        if not trip_id:
            raise serializers.ValidationError({'trip_id': '按行程批量查询时必填。'})
        try:
            trip_uuid = uuid.UUID(str(trip_id))
        except (ValueError, AttributeError):
            raise serializers.ValidationError({'trip_id': '必须是有效的 UUID。'}) from None
        trip = get_object_or_404(Collection, pk=trip_uuid)
        if not is_member(request, trip):
            # Do not disclose private trip existence or any booking details.
            raise NotFound('行程不存在。')
        lookup = f"{resource['trip_lookup']}__id" if resource['trip_lookup'] == 'collections' else 'collection_id'
        parents = (
            resource['parent_model'].objects
            .filter(**{lookup: trip.id})
            .select_related('china_ext')
            .order_by('name')
        )
        return Response({
            'trip_id': str(trip.id),
            'results': [
                {'id': str(parent.id), 'china_ext': _extension_data(resource, parent)}
                for parent in parents
            ],
        })


class TripExtensionDetailView(TripExtensionPermissionView):
    @extend_schema(
        operation_id='china_trip_ext_detail_retrieve',
        parameters=[_KIND_PARAMETER],
        responses=TripExtensionDetailSerializer,
    )
    def get(self, request, kind, object_id):
        """Get the China extension of one trip record

        Every field is `null` until the extension is written.
        """
        resource = _resource(kind)
        parent = self.get_parent(request, resource, object_id)
        return Response({'id': str(parent.id), 'china_ext': _extension_data(resource, parent)})

    @extend_schema(
        operation_id='china_trip_ext_detail_update',
        parameters=[_KIND_PARAMETER],
        request=TripExtensionWriteSerializer,
        responses={200: TripExtensionDetailSerializer, 201: TripExtensionDetailSerializer},
    )
    def put(self, request, kind, object_id):
        """Create or replace the China extension of a trip record

        Fields that are left out are cleared. `201` when the extension is created.
        """
        return self._write(request, kind, object_id)

    @extend_schema(
        operation_id='china_trip_ext_detail_partial_update',
        parameters=[_KIND_PARAMETER],
        request=TripExtensionWriteSerializer,
        responses={200: TripExtensionDetailSerializer, 201: TripExtensionDetailSerializer},
    )
    def patch(self, request, kind, object_id):
        """Create or update the China extension of a trip record

        Only the fields you send change. `201` when the extension is created.
        """
        return self._write(request, kind, object_id)

    def _write(self, request, kind, object_id):
        resource = _resource(kind)
        parent = self.get_parent(request, resource, object_id)
        extension_model = resource['extension_model']
        parent_field = resource['parent_field']
        extension = extension_model.objects.filter(**{parent_field: parent}).first()
        created = extension is None
        if extension is None:
            extension = extension_model(**{parent_field: parent})
        serializer = resource['serializer_class'](
            extension, data=_payload(request.data), partial=True
        )
        serializer.is_valid(raise_exception=True)
        extension = serializer.save()
        response_status = status.HTTP_201_CREATED if created else status.HTTP_200_OK
        return Response({
            'id': str(parent.id),
            'china_ext': resource['serializer_class'](extension).data,
        }, status=response_status)

    @extend_schema(
        operation_id='china_trip_ext_detail_destroy',
        parameters=[_KIND_PARAMETER],
        responses={204: _DELETED},
    )
    def delete(self, request, kind, object_id):
        """Remove the China extension of a trip record

        The trip record itself is not touched.
        """
        resource = _resource(kind)
        parent = self.get_parent(request, resource, object_id)
        resource['extension_model'].objects.filter(
            **{resource['parent_field']: parent}
        ).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
