from rest_framework import serializers

from apps.observations.selectors import public_presentation


class PublicObservationSerializer(serializers.Serializer):
    """Serialize only the observation data approved for public presentation."""

    id = serializers.IntegerField(read_only=True)
    title = serializers.CharField(read_only=True)
    description = serializers.CharField(read_only=True)
    category_name = serializers.CharField(read_only=True)
    tags = serializers.ListField(child=serializers.CharField(), read_only=True)
    observed_at = serializers.DateTimeField(read_only=True)
    region_label = serializers.CharField(allow_null=True, read_only=True)
    latitude = serializers.DecimalField(
        max_digits=8,
        decimal_places=6,
        allow_null=True,
        read_only=True,
    )
    longitude = serializers.DecimalField(
        max_digits=9,
        decimal_places=6,
        allow_null=True,
        read_only=True,
    )
    location_protected = serializers.BooleanField(read_only=True)

    def to_representation(self, instance):
        return super().to_representation({'id': instance.pk, **public_presentation(instance)})
