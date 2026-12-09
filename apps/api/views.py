from datetime import date, datetime, time

from django.db.models import Count
from django.db.models.functions import TruncMonth
from django.urls import reverse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache

from apps.engagement.models import Collection
from apps.notifications.models import Notification
from apps.observations.models import Observation
from apps.observations.selectors import (
    public_mappable_observations,
    public_observations,
    public_presentation,
)
from rest_framework.generics import ListAPIView, RetrieveAPIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .serializers import PublicObservationSerializer


class ApiRootView(APIView):
    """Authenticated, non-sensitive API foundation metadata."""

    permission_classes = [IsAuthenticated]
    http_method_names = ['get']

    def get(self, request):
        return Response({'name': 'EcoTrace API', 'version': 'v1'})


class PublicObservationListApiView(ListAPIView):
    """Read-only public observations using the established visibility selector."""

    serializer_class = PublicObservationSerializer
    permission_classes = [AllowAny]
    http_method_names = ['get']

    def get_queryset(self):
        queryset = (
            public_observations()
            .select_related('category')
            .prefetch_related('tags')
            .order_by('-observed_at', '-pk')
        )
        category_slug = self.request.query_params.get('category')
        if category_slug:
            queryset = queryset.filter(category__slug=category_slug)
        return queryset


class PublicObservationDetailApiView(RetrieveAPIView):
    """Read-only public observation detail with the same visibility boundary."""

    serializer_class = PublicObservationSerializer
    permission_classes = [AllowAny]
    http_method_names = ['get']

    def get_queryset(self):
        return public_observations().select_related('category').prefetch_related('tags')


class PublicObservationMapApiView(APIView):
    """Return at most 500 public observations as GeoJSON map features."""

    permission_classes = [AllowAny]
    http_method_names = ['get']
    feature_limit = 500

    def get(self, request):
        queryset = (
            public_mappable_observations()
            .select_related('category')
            .prefetch_related('tags')
            .order_by('-observed_at', '-pk')
        )
        category_slug = request.query_params.get('category')
        if category_slug:
            queryset = queryset.filter(category__slug=category_slug)

        features = []
        truncated = False
        for observation in queryset[: self.feature_limit + 1]:
            presentation = public_presentation(observation)
            latitude = presentation['latitude']
            longitude = presentation['longitude']
            if not self._valid_coordinates(latitude, longitude):
                continue
            if len(features) == self.feature_limit:
                truncated = True
                break
            features.append(
                {
                    'type': 'Feature',
                    'id': observation.pk,
                    'geometry': {
                        'type': 'Point',
                        'coordinates': [float(longitude), float(latitude)],
                    },
                    'properties': {
                        'observation_id': observation.pk,
                        'title': presentation['title'],
                        'category': presentation['category_name'],
                        'observation_date': presentation['observed_at'].date().isoformat(),
                        'detail_url': reverse(
                            'observations:public-detail',
                            kwargs={'pk': observation.pk},
                        ),
                    },
                }
            )

        return Response(
            {
                'type': 'FeatureCollection',
                'features': features,
                'metadata': {
                    'limit': self.feature_limit,
                    'returned': len(features),
                    'truncated': truncated,
                },
            }
        )

    @staticmethod
    def _valid_coordinates(latitude, longitude):
        return (
            latitude is not None
            and longitude is not None
            and -90 <= latitude <= 90
            and -180 <= longitude <= 180
        )


class PublicStatisticsApiView(APIView):
    """Public aggregates with ordered categories and 12 oldest-to-current month buckets."""

    permission_classes = [AllowAny]
    http_method_names = ['get']

    def get(self, request):
        queryset = public_observations()
        month_starts = _latest_calendar_month_starts()
        first_month = _month_start_datetime(month_starts[0])
        next_month = _month_start_datetime(_next_month(month_starts[-1]))
        monthly_counts = {
            item['month'].strftime('%Y-%m'): item['count']
            for item in (
                queryset.filter(observed_at__gte=first_month, observed_at__lt=next_month)
                .annotate(month=TruncMonth('observed_at', tzinfo=timezone.get_current_timezone()))
                .values('month')
                .annotate(count=Count('pk'))
            )
        }

        return Response(
            {
                'total_observations': queryset.count(),
                'by_category': [
                    {'category': item['category__name'], 'count': item['count']}
                    for item in (
                        queryset.values('category__name')
                        .annotate(count=Count('pk'))
                        .order_by('category__name', 'category__pk')
                    )
                ],
                'by_month': [
                    {
                        'month': month_start.strftime('%Y-%m'),
                        'count': monthly_counts.get(month_start.strftime('%Y-%m'), 0),
                    }
                    for month_start in month_starts
                ],
            }
        )


@method_decorator(never_cache, name='dispatch')
class MyStatisticsApiView(APIView):
    """Authenticated aggregates with status rows in Observation.Status order."""

    permission_classes = [IsAuthenticated]
    http_method_names = ['get']

    def get(self, request):
        observations = Observation.objects.filter(owner=request.user)
        status_counts = {
            item['status']: item['count']
            for item in observations.values('status').annotate(count=Count('pk'))
        }

        return Response(
            {
                'total_observations': observations.count(),
                'by_status': [
                    {'status': status, 'count': status_counts.get(status, 0)}
                    for status, _ in Observation.Status.choices
                ],
                'private_collections': Collection.objects.filter(owner=request.user).count(),
                'unread_notifications': Notification.objects.filter(
                    recipient=request.user,
                    read_at__isnull=True,
                ).count(),
            }
        )


def _latest_calendar_month_starts():
    """Return calendar-month starts from oldest through the current month."""
    current_month = timezone.localdate().replace(day=1)
    return [_add_months(current_month, offset) for offset in range(-11, 1)]


def _add_months(month_start, offset):
    month_number = month_start.year * 12 + month_start.month - 1 + offset
    year, month_index = divmod(month_number, 12)
    return date(year, month_index + 1, 1)


def _next_month(month_start):
    return _add_months(month_start, 1)


def _month_start_datetime(month_start):
    return timezone.make_aware(
        datetime.combine(month_start, time.min),
        timezone.get_current_timezone(),
    )
