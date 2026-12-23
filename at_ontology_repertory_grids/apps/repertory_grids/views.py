from adrf import mixins
from adrf import viewsets
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import NotAuthenticated
from rest_framework.exceptions import PermissionDenied
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from at_ontology.apps.ontology.models import Ontology
from at_ontology.apps.ontology_model.models import OntologyModel
from at_ontology_structure.apps.course_structure.serializers import (
    OntologyModelSerializer,
)
from at_ontology_structure.apps.course_structure.serializers import OntologySerializer
from at_ontology_repertory_grids.apps.repertory_grids import service
from at_ontology_repertory_grids.apps.repertory_grids.models import Construct
from at_ontology_repertory_grids.apps.repertory_grids.models import ConstructScore
from at_ontology_repertory_grids.apps.repertory_grids.models import RepertoryGrid
from at_ontology_repertory_grids.apps.repertory_grids.models import (
    RepertoryGridModelSettings,
)
from at_ontology_repertory_grids.apps.repertory_grids.serializers import (
    ConstructScoreSerializer,
)
from at_ontology_repertory_grids.apps.repertory_grids.serializers import (
    ConstructSerializer,
)
from at_ontology_repertory_grids.apps.repertory_grids.serializers import (
    RepertoryGridModelSettingsSerializer,
)
from at_ontology_repertory_grids.apps.repertory_grids.serializers import (
    RepertoryGridSerializer,
)
from at_ontology_repertory_grids.apps.repertory_grids.serializers import (
    ScoresPayloadSerializer,
)
from at_ontology_repertory_grids.utils.mixins import ComponentMixin

COMPONENT_NAME = "ATOntologyRepertoryGrids"


def request_user_id(request) -> int | None:
    user = request.user
    if getattr(user, "is_authenticated", False):
        return int(user.pk)
    return None


def require_superuser(request) -> None:
    user = request.user
    if not getattr(user, "is_authenticated", False):
        raise NotAuthenticated("Требуется авторизация")
    if not getattr(user, "is_superuser", False):
        raise PermissionDenied("Требуются права суперпользователя")


class OntologyModelViewSet(
    viewsets.GenericViewSet, mixins.ListModelMixin, ComponentMixin
):
    component_name = COMPONENT_NAME
    queryset = OntologyModel.objects.all().order_by("name")
    serializer_class = OntologyModelSerializer
    http_method_names = ["get", "head", "options"]

    async def alist(self, request, *args, **kwargs):
        models = [
            model async for model in OntologyModel.objects.all().order_by("name")
        ]
        data = await self.get_serializer(models, many=True).adata
        if request.query_params.get("compatible") == "true":
            data = [item for item in data if item["compatible"]]
        return Response(data)

    @action(methods=["GET"], detail=True, url_path="vertex-types")
    async def vertex_types(self, request, pk=None):
        return Response(await service.list_model_vertex_type_names(pk))

    @action(methods=["GET"], detail=True, url_path="relationship-types")
    async def relationship_types(self, request, pk=None):
        return Response(await service.list_model_relationship_type_names(pk))

    @action(methods=["GET"], detail=True, url_path="properties")
    async def properties(self, request, pk=None):
        type_name = request.query_params.get("type_name")
        if not type_name:
            raise ValidationError({"type_name": "Обязательное поле"})
        return Response(
            await service.list_model_type_property_names(pk, type_name)
        )

    @action(methods=["GET"], detail=True, url_path="selectable-relationship-types")
    async def selectable_relationship_types(self, request, pk=None):
        return Response(await service.list_selectable_relationship_types(pk))


class OntologyViewSet(
    viewsets.GenericViewSet,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    ComponentMixin,
):
    component_name = COMPONENT_NAME
    queryset = Ontology.objects.all()
    serializer_class = OntologySerializer
    http_method_names = ["get", "head", "options"]

    async def alist(self, request, *args, **kwargs):
        raw_values = request.query_params.getlist("models")
        model_names = [
            name.strip()
            for raw_value in raw_values
            for name in raw_value.split(",")
            if name.strip()
        ] or None
        data = await service.list_ontologies_data(
            request_user_id(request), model_names=model_names
        )
        return Response(data)

    async def aretrieve(self, request, pk=None):
        data = await service.get_ontology_detail(
            str(pk), request_user_id(request)
        )
        return Response(data)

    @action(methods=["GET"], detail=True)
    async def tree(self, request, pk=None):
        data = await service.get_ontology_tree(str(pk), request_user_id(request))
        return Response(data)


class RepertoryGridModelSettingsViewSet(viewsets.ModelViewSet, ComponentMixin):
    component_name = COMPONENT_NAME
    queryset = RepertoryGridModelSettings.objects.all().order_by(
        "ontology_model_name"
    )
    serializer_class = RepertoryGridModelSettingsSerializer
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    async def perform_acreate(self, serializer):
        require_superuser(self.request)
        await serializer.asave()

    async def perform_aupdate(self, serializer):
        require_superuser(self.request)
        await serializer.asave()

    async def perform_adestroy(self, instance):
        require_superuser(self.request)
        await instance.adelete()

    @action(methods=["GET"], detail=False, url_path="defaults")
    async def defaults(self, request):
        return Response(
            await service.get_default_model_settings(
                request.query_params.get("ontology_model_name")
            )
        )


class RepertoryGridViewSet(
    viewsets.GenericViewSet,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.DestroyModelMixin,
    ComponentMixin,
):
    component_name = COMPONENT_NAME
    queryset = RepertoryGrid.objects.all()
    serializer_class = RepertoryGridSerializer
    http_method_names = ["get", "post", "delete", "head", "options"]

    async def alist(self, request, *args, **kwargs):
        ontology_id = self.kwargs.get("ontology_pk")
        return Response(
            await service.list_grids(str(ontology_id), request_user_id(request))
        )

    async def acreate(self, request, *args, **kwargs):
        ontology_id = self.kwargs.get("ontology_pk")
        data = await service.create_grid(
            str(ontology_id), request.data, request_user_id(request)
        )
        return Response(data, status=status.HTTP_201_CREATED)

    async def aretrieve(self, request, *args, **kwargs):
        ontology_id = self.kwargs.get("ontology_pk")
        grid_id = self.kwargs.get("pk")
        data = await service.get_grid(
            str(ontology_id), str(grid_id), request_user_id(request)
        )
        return Response(data)

    async def adestroy(self, request, *args, **kwargs):
        ontology_id = self.kwargs.get("ontology_pk")
        grid_id = self.kwargs.get("pk")
        await service.delete_grid(
            str(ontology_id), str(grid_id), request_user_id(request)
        )
        return Response(status=status.HTTP_204_NO_CONTENT)

    async def generate(self, request, *args, **kwargs):
        ontology_id = self.kwargs.get("ontology_pk")
        grid_id = self.kwargs.get("pk")
        payload = request.data if request.data else None
        data = await service.generate_grid_links(
            str(ontology_id),
            str(grid_id),
            request_user_id(request),
            data=payload,
        )
        return Response(data)

    async def links(self, request, *args, **kwargs):
        ontology_id = self.kwargs.get("ontology_pk")
        grid_id = self.kwargs.get("pk")
        data = await service.get_generated_links(
            str(ontology_id), str(grid_id), request_user_id(request)
        )
        return Response(data)


class ConstructViewSet(
    viewsets.GenericViewSet,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    ComponentMixin,
):
    component_name = COMPONENT_NAME
    queryset = Construct.objects.all()
    serializer_class = ConstructSerializer
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    async def aget_queryset(self):
        return Construct.objects.all()

    async def alist(self, request, *args, **kwargs):
        constructs = [item async for item in Construct.objects.all()]
        data = await self.get_serializer(constructs, many=True).adata
        return Response(data)

    async def aretrieve(self, request, *args, **kwargs):
        data = await service.get_construct(str(self.kwargs.get("pk")))
        return Response(data)

    async def perform_adestroy(self, instance):
        await service.delete_construct(str(instance.pk))


class ScoreViewSet(
    viewsets.GenericViewSet,
    mixins.ListModelMixin,
    mixins.DestroyModelMixin,
    ComponentMixin,
):
    component_name = COMPONENT_NAME
    queryset = ConstructScore.objects.all()
    serializer_class = ConstructScoreSerializer
    http_method_names = ["get", "post", "delete", "head", "options"]

    async def aget_queryset(self):
        write = self.request.method in ("DELETE",)
        ontology, grid = await service.resolve_grid_access(
            str(self.kwargs.get("ontology_pk")),
            str(self.kwargs.get("grid_pk")),
            request_user_id(self.request),
            write=write,
        )
        await service.get_required_model_settings(ontology)
        return ConstructScore.objects.filter(grid=grid)

    async def alist(self, request, *args, **kwargs):
        scores = [item async for item in await self.aget_queryset()]
        data = await self.get_serializer(scores, many=True).adata
        return Response(data)

    async def bulk_upsert(self, request, *args, **kwargs):
        serializer = ScoresPayloadSerializer(data=request.data)
        await serializer.ais_valid(raise_exception=True)
        result = await service.save_scores(
            str(self.kwargs.get("ontology_pk")),
            str(self.kwargs.get("grid_pk")),
            {"scores": serializer.validated_data["scores"]},
            request_user_id(request),
        )
        return Response(result, status=status.HTTP_200_OK)

    async def perform_adestroy(self, instance):
        await service.delete_score(
            str(self.kwargs.get("ontology_pk")),
            str(self.kwargs.get("grid_pk")),
            str(instance.pk),
            request_user_id(self.request),
        )
