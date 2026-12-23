from adrf import fields
from adrf import serializers

from at_ontology_repertory_grids.apps.repertory_grids import service
from at_ontology_repertory_grids.apps.repertory_grids.models import Construct
from at_ontology_repertory_grids.apps.repertory_grids.models import ConstructScore
from at_ontology_repertory_grids.apps.repertory_grids.models import RepertoryGrid
from at_ontology_repertory_grids.apps.repertory_grids.models import (
    RepertoryGridModelSettings,
)
from at_ontology_repertory_grids.apps.repertory_grids.models import default_intervals


class AsyncUUIDField(fields.UUIDField):
    async def ato_internal_value(self, data):
        return self.to_internal_value(data)

    async def ato_representation(self, value):
        return self.to_representation(value)


class RepertoryGridSerializer(serializers.ModelSerializer):
    id = AsyncUUIDField(read_only=True)
    ontology_id = AsyncUUIDField(read_only=True)
    generated_at = fields.DateTimeField(read_only=True)
    results_stale = fields.BooleanField(read_only=True)

    class Meta:
        model = RepertoryGrid
        fields = (
            "id",
            "ontology_id",
            "generated_at",
            "results_stale",
        )


class ConstructSerializer(serializers.ModelSerializer):
    id = AsyncUUIDField(read_only=True)
    name = fields.CharField(max_length=255)
    description = fields.CharField(required=False, allow_blank=True)
    weight = fields.FloatField(required=False)

    class Meta:
        model = Construct
        fields = ("id", "name", "description", "weight")

    async def acreate(self, validated_data):
        result = await service.create_construct(validated_data)
        return await Construct.objects.aget(pk=result["id"])

    async def aupdate(self, instance, validated_data):
        result = await service.update_construct(
            str(instance.pk), validated_data
        )
        return await Construct.objects.aget(pk=result["id"])

    async def ato_representation(self, instance):
        return {
            "id": str(instance.id),
            "name": instance.name,
            "description": instance.description,
            "weight": instance.weight,
        }


class ConstructScoreSerializer(serializers.Serializer):
    id = AsyncUUIDField(read_only=True)
    construct_id = AsyncUUIDField(read_only=True)
    element_id = AsyncUUIDField(read_only=True)
    value = fields.FloatField(read_only=True)

    async def ato_representation(self, instance):
        return {
            "id": str(instance.id),
            "construct_id": str(instance.construct_id),
            "element_id": str(instance.element_id),
            "value": instance.value,
        }


class ScoresPayloadSerializer(serializers.Serializer):
    scores = fields.ListField(child=fields.DictField(), allow_empty=True)


class RepertoryGridModelSettingsSerializer(serializers.ModelSerializer):
    id = AsyncUUIDField(read_only=True)
    ontology_model_name = fields.CharField(max_length=255)
    vertex_type_names = fields.JSONField(required=False)
    hierarchy_relationship_type_name = fields.CharField(
        max_length=255, required=False, allow_null=True, allow_blank=True
    )
    intervals = fields.JSONField(required=False)
    created_at = fields.DateTimeField(read_only=True)
    updated_at = fields.DateTimeField(read_only=True)

    class Meta:
        model = RepertoryGridModelSettings
        fields = (
            "id",
            "ontology_model_name",
            "vertex_type_names",
            "hierarchy_relationship_type_name",
            "intervals",
            "created_at",
            "updated_at",
        )

    def validate_intervals(self, value):
        return service.validate_intervals(value)

    async def acreate(self, validated_data):
        data = dict(validated_data)
        if "intervals" not in data:
            data["intervals"] = default_intervals()
        result = await service.create_model_setting(data)
        return await RepertoryGridModelSettings.objects.aget(pk=result["id"])

    async def aupdate(self, instance, validated_data):
        result = await service.update_model_setting(
            str(instance.pk), dict(validated_data)
        )
        return await RepertoryGridModelSettings.objects.aget(pk=result["id"])

    async def ato_representation(self, instance):
        return {
            "id": str(instance.id),
            "ontology_model_name": instance.ontology_model_name,
            "vertex_type_names": instance.vertex_type_names,
            "hierarchy_relationship_type_name": (
                instance.hierarchy_relationship_type_name
            ),
            "intervals": instance.intervals,
            "grids_count": await service.count_model_grids(
                instance.ontology_model_name
            ),
            "created_at": instance.created_at.isoformat(),
            "updated_at": instance.updated_at.isoformat(),
        }
