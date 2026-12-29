import math
import os
import uuid
from dataclasses import dataclass

from django.db import IntegrityError
from django.utils import timezone
from rest_framework.exceptions import NotAuthenticated
from rest_framework.exceptions import NotFound
from rest_framework.exceptions import ValidationError

from at_ontology.apps.ontology.models import Ontology
from at_ontology.apps.ontology.models import Relationship
from at_ontology.apps.ontology.models import Vertex
from at_ontology.apps.ontology_model.family import (
    find_relationship_type_in_family,
)
from at_ontology.apps.ontology_model.family import find_vertex_type_in_family
from at_ontology.apps.ontology_model.family import get_family_vertex_type_names
from at_ontology.apps.ontology_model.family import model_family_ids
from at_ontology.apps.ontology_model.family import model_family_ordered_ids
from at_ontology.apps.ontology_model.family import model_importer_family_ids
from at_ontology.apps.ontology_model.models import OntologyModel
from at_ontology.apps.ontology_model.models import RelationshipType
from at_ontology.apps.ontology_model.models import VertexType
from at_ontology.apps.ontology_model.models import (
    RelationshipTypeArtifactDefinition,
)
from at_ontology.apps.ontology_model.models import (
    RelationshipTypePropertyDefinition,
)
from at_ontology_repertory_grids.apps.repertory_grids.enums import DEFAULT_INTERVALS
from at_ontology_repertory_grids.apps.repertory_grids.enums import RELATION_ROLES
from at_ontology_repertory_grids.apps.repertory_grids.enums import (
    ROLE_TO_TYPE_SETTING_KEY,
)
from at_ontology_repertory_grids.apps.repertory_grids.exceptions import (
    MissingScoresConflict,
)
from at_ontology_repertory_grids.apps.repertory_grids.exceptions import (
    ModelSettingsInvalidConflict,
)
from at_ontology_repertory_grids.apps.repertory_grids.exceptions import (
    ModelSettingsRequiredConflict,
)
from at_ontology_repertory_grids.apps.repertory_grids.direction import (
    DirectionRequest,
)
from at_ontology_repertory_grids.apps.repertory_grids.direction import (
    resolve_direction,
)
from at_ontology_repertory_grids.apps.repertory_grids.models import Construct
from at_ontology_repertory_grids.apps.repertory_grids.models import ConstructScore
from at_ontology_repertory_grids.apps.repertory_grids.models import GeneratedGridLink
from at_ontology_repertory_grids.apps.repertory_grids.models import RepertoryGrid
from at_ontology_repertory_grids.apps.repertory_grids.models import (
    RepertoryGridModelSettings,
)
from at_ontology_repertory_grids.apps.repertory_grids.models import default_intervals
from at_ontology_structure.apps.course_structure import service as structure_service
from at_ontology_structure.apps.course_structure.compatibility import (
    get_effective_settings,
)
from at_ontology_structure.apps.course_structure.enums import DEFAULT_MODEL_SETTINGS
from at_ontology_structure.apps.course_structure.enums import (
    DEFAULT_VERTEX_TYPE_NAMES,
)
from at_ontology_structure.apps.course_structure.enums import CourseElementType
from at_ontology_structure.apps.course_structure.enums import (
    VERTEX_ROLE_SETTINGS_KEYS,
)
from at_ontology_structure.apps.course_structure.exceptions import Conflict


def _parse_uuid(value, field="id"):
    try:
        return uuid.UUID(str(value))
    except (ValueError, AttributeError, TypeError) as exc:
        raise ValidationError({field: "Некорректный идентификатор"}) from exc


def _parse_uuid_or_not_found(value, message):
    try:
        return uuid.UUID(str(value))
    except (ValueError, AttributeError, TypeError) as exc:
        raise NotFound(message) from exc


async def get_ontology_or_404(ontology_id) -> Ontology:
    looked_up_id = _parse_uuid_or_not_found(ontology_id, "Онтология не найдена")
    ontology = await Ontology.objects.filter(pk=looked_up_id).afirst()
    if ontology is None:
        raise NotFound("Онтология не найдена")
    return ontology


def check_read_access(ontology: Ontology, user_id: int | None) -> None:
    if ontology.user_id is not None and ontology.user_id != user_id:
        raise NotFound("Онтология не найдена")


def check_write_access(ontology: Ontology, user_id: int | None) -> None:
    if ontology.user_id is None:
        return
    if user_id is None:
        raise NotAuthenticated("Требуется авторизация")
    check_read_access(ontology, user_id)


async def is_settings_configured(ontology_model_name: str) -> bool:
    settings = await RepertoryGridModelSettings.objects.filter(
        ontology_model_name=ontology_model_name
    ).afirst()
    return bool(settings and settings.vertex_type_names)


async def find_ontology_model_for_read(
    ontology: Ontology,
) -> OntologyModel | None:
    models = [model async for model in ontology.imports.all()]
    if not models:
        return None
    model_names = [model.name for model in models]
    configured_names: set[str] = set()
    async for settings in RepertoryGridModelSettings.objects.filter(
        ontology_model_name__in=model_names
    ):
        if settings.vertex_type_names:
            configured_names.add(settings.ontology_model_name)
    configured = [
        model for model in models if model.name in configured_names
    ]
    pool = configured or models
    return sorted(pool, key=lambda model: model.name, reverse=True)[0]


async def resolve_ontology_model(ontology: Ontology) -> OntologyModel:
    ontology_model = await find_ontology_model_for_read(ontology)
    if ontology_model is None:
        raise Conflict("Для онтологии не найдена модель онтологии")
    return ontology_model


async def count_model_grids(ontology_model_name: str) -> int:
    count = 0
    async for grid in RepertoryGrid.objects.all():
        ontology = await Ontology.objects.filter(pk=grid.ontology_id).afirst()
        if ontology is None:
            continue
        model = await find_ontology_model_for_read(ontology)
        if model is not None and model.name == ontology_model_name:
            count += 1
    return count


async def default_vertex_type_names(
    ontology_model_name: str | None = None,
) -> list[str]:
    if ontology_model_name:
        settings = await get_effective_settings(ontology_model_name)
        names = [
            settings[VERTEX_ROLE_SETTINGS_KEYS[code]]
            for code in CourseElementType
        ]
    else:
        names = [DEFAULT_VERTEX_TYPE_NAMES[code] for code in CourseElementType]
    return list(
        dict.fromkeys(
            name.strip()
            for name in names
            if isinstance(name, str) and name.strip()
        )
    )


async def validate_vertex_type_names(
    value, ontology_model_name: str
) -> list[str]:
    if not isinstance(value, list) or not value:
        raise ValidationError(
            {"vertex_type_names": "Требуется непустой список типов вершин"}
        )
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise ValidationError(
                {"vertex_type_names": "Тип вершины должен быть непустой строкой"}
            )
        name = item.strip()
        if name not in seen:
            seen.add(name)
            cleaned.append(name)
    ontology_model = await OntologyModel.objects.filter(
        name=ontology_model_name
    ).afirst()
    if ontology_model is not None:
        existing = set(
            await get_family_vertex_type_names(ontology_model.id)
        )
        missing = [name for name in cleaned if name not in existing]
        if missing:
            raise ValidationError(
                {
                    "vertex_type_names": (
                        f"Тип вершины «{missing[0]}» отсутствует в модели "
                        "онтологии или её импортах"
                    )
                }
            )
    return cleaned


async def validate_hierarchy_relationship_type_name(
    value, ontology_model_name: str
) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValidationError(
            {
                "hierarchy_relationship_type_name": (
                    "Тип иерархической связи должен быть строкой"
                )
            }
        )
    if not value.strip():
        return None
    name = value.strip()
    ontology_model = await OntologyModel.objects.filter(
        name=ontology_model_name
    ).afirst()
    if ontology_model is not None:
        exists = (
            await find_relationship_type_in_family(
                ontology_model.id, name
            )
            is not None
        )
        if not exists:
            raise ValidationError(
                {
                    "hierarchy_relationship_type_name": (
                        f"Тип связи «{name}» отсутствует в модели онтологии "
                        "или её импортах"
                    )
                }
            )
    return name


def validate_intervals(intervals) -> list[dict]:
    if not isinstance(intervals, list) or not intervals:
        raise ValidationError(
            {"intervals": "Требуется непустой список интервалов"}
        )
    cleaned = []
    for rule in intervals:
        if not isinstance(rule, dict):
            raise ValidationError({"intervals": "Каждый интервал должен быть объектом"})
        bounds = {}
        for key in ("min", "max"):
            value = rule.get(key)
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(float(value))
            ):
                raise ValidationError(
                    {"intervals": f"Граница интервала {key} должна быть конечным числом"}
                )
            bounds[key] = float(value)
        relationship_type_name = rule.get("relationship_type_name")
        if relationship_type_name is not None:
            if (
                not isinstance(relationship_type_name, str)
                or not relationship_type_name.strip()
            ):
                raise ValidationError(
                    {"intervals": "Тип связи должен быть непустой строкой"}
                )
            type_part = {"relationship_type_name": relationship_type_name.strip()}
        else:
            role = rule.get("relationship_role")
            if role not in RELATION_ROLES:
                raise ValidationError(
                    {"intervals": f"Недопустимая роль типа связи: {role}"}
                )
            type_part = {"relationship_role": role}
        if not (0 <= bounds["min"] < bounds["max"] <= 100):
            raise ValidationError(
                {
                    "intervals": (
                        "Интервал должен удовлетворять 0 <= min < max <= 100"
                    )
                }
            )
        cleaned.append(
            {
                "min": bounds["min"],
                "max": bounds["max"],
                **type_part,
            }
        )
    for index in range(1, len(cleaned)):
        previous = cleaned[index - 1]
        current = cleaned[index]
        if current["min"] < previous["min"]:
            raise ValidationError(
                {"intervals": "Интервалы должны быть отсортированы по min"}
            )
        if current["min"] < previous["max"]:
            raise ValidationError({"intervals": "Интервалы не должны пересекаться"})
    return cleaned


async def normalize_intervals(intervals, model_name: str) -> list[dict]:
    cleaned = validate_intervals(intervals)
    role_names = None
    normalized = []
    for rule in cleaned:
        if "relationship_type_name" in rule:
            type_name = rule["relationship_type_name"]
        else:
            if role_names is None:
                role_names = await resolve_relationship_type_names(model_name)
            type_name = role_names.get(rule["relationship_role"])
            if not type_name:
                raise ValidationError(
                    {"intervals": "Не удалось определить тип связи для интервала"}
                )
        normalized.append(
            {
                "min": rule["min"],
                "max": rule["max"],
                "relationship_type_name": type_name,
            }
        )
    return normalized


async def get_effective_interval_settings(model_name: str) -> list[dict]:
    settings = await RepertoryGridModelSettings.objects.filter(
        ontology_model_name=model_name
    ).afirst()
    raw = settings.intervals if settings is not None else default_intervals()
    return await normalize_intervals(raw, model_name)


async def resolve_relationship_type_names(model_name: str) -> dict[str, str]:
    settings = await get_effective_settings(model_name)
    return {
        role: settings[ROLE_TO_TYPE_SETTING_KEY[role]] for role in RELATION_ROLES
    }


async def _relationship_type_has_required(relationship_type: RelationshipType) -> bool:
    visited = set()
    current = relationship_type
    while current is not None and current.pk not in visited:
        visited.add(current.pk)
        if await RelationshipTypePropertyDefinition.objects.filter(
            relationship_type_id=current.pk, required=True
        ).aexists():
            return True
        if await RelationshipTypeArtifactDefinition.objects.filter(
            relationship_type_id=current.pk, required=True
        ).aexists():
            return True
        if current.derived_from_id is None:
            break
        current = await RelationshipType.objects.filter(
            pk=current.derived_from_id
        ).afirst()
    return False


async def list_selectable_relationship_types(ontology_model_id) -> list[dict]:
    looked_up_id = _parse_uuid_or_not_found(
        ontology_model_id, "Модель онтологии не найдена"
    )
    ontology_model = await OntologyModel.objects.filter(pk=looked_up_id).afirst()
    if ontology_model is None:
        raise NotFound("Модель онтологии не найдена")
    by_name = {}
    for model_id in await model_family_ordered_ids(ontology_model.id):
        async for relationship_type in RelationshipType.objects.filter(
            ontology_model_id=model_id
        ).order_by("name", "id"):
            if relationship_type.name in by_name:
                continue
            if await _relationship_type_has_required(relationship_type):
                continue
            by_name[relationship_type.name] = {
                "name": relationship_type.name,
                "label": relationship_type.label,
                "description": relationship_type.description,
            }
    return sorted(by_name.values(), key=lambda item: item["name"])


async def _validate_interval_types_for_model(
    model_name: str, intervals: list[dict]
) -> None:
    ontology_model = await OntologyModel.objects.filter(name=model_name).afirst()
    if ontology_model is None:
        return
    selectable = {
        item["name"]
        for item in await list_selectable_relationship_types(ontology_model.id)
    }
    for rule in intervals:
        type_name = rule.get("relationship_type_name")
        if type_name not in selectable:
            raise ValidationError(
                {
                    "intervals": (
                        f"Тип связи «{type_name}» отсутствует в модели онтологии "
                        "или имеет обязательные свойства/артефакты"
                    )
                }
            )


async def _reconcile_model_vertex_types(
    model_name: str,
    old_names: list[str] | None,
    new_names: list[str],
) -> None:
    changed = old_names is None or sorted(old_names) != sorted(new_names)
    if not changed:
        return
    affected: list[tuple[Ontology, OntologyModel]] = []
    async for ontology in Ontology.objects.all():
        model = await find_ontology_model_for_read(ontology)
        if model is not None and model.name == model_name:
            affected.append((ontology, model))
    if not affected:
        return
    for ontology, model in affected:
        family_ids = await model_family_ids(model.id)
        excluded_ids = [
            vertex_id
            async for vertex_id in Vertex.objects.filter(
                ontology=ontology, type__ontology_model_id__in=family_ids
            )
            .exclude(type__name__in=new_names)
            .values_list("id", flat=True)
        ]
        async for grid in RepertoryGrid.objects.filter(
            ontology_id=ontology.id
        ):
            if excluded_ids:
                await ConstructScore.objects.filter(
                    grid=grid, element_id__in=excluded_ids
                ).adelete()
            grid.results_stale = True
            await grid.asave(
                update_fields=["results_stale", "updated_at"]
            )


async def _serialize_model_setting(instance: RepertoryGridModelSettings) -> dict:
    try:
        intervals = await normalize_intervals(
            instance.intervals, instance.ontology_model_name
        )
    except ValidationError:
        intervals = instance.intervals
    return {
        "id": str(instance.id),
        "ontology_model_name": instance.ontology_model_name,
        "vertex_type_names": instance.vertex_type_names,
        "hierarchy_relationship_type_name": (
            instance.hierarchy_relationship_type_name
        ),
        "intervals": intervals,
        "grids_count": await count_model_grids(
            instance.ontology_model_name
        ),
        "created_at": instance.created_at.isoformat(),
        "updated_at": instance.updated_at.isoformat(),
    }


async def list_model_settings() -> list[dict]:
    result = []
    async for settings in RepertoryGridModelSettings.objects.all().order_by(
        "ontology_model_name"
    ):
        result.append(await _serialize_model_setting(settings))
    return result


async def _get_model_setting_instance(setting_id) -> RepertoryGridModelSettings:
    looked_up_id = _parse_uuid_or_not_found(setting_id, "Настройки не найдены")
    instance = await RepertoryGridModelSettings.objects.filter(pk=looked_up_id).afirst()
    if instance is None:
        raise NotFound("Настройки не найдены")
    return instance


async def get_model_setting(setting_id) -> dict:
    instance = await _get_model_setting_instance(setting_id)
    return await _serialize_model_setting(instance)


def _validate_model_name(value) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(
            {"ontology_model_name": "Название модели онтологии обязательно"}
        )
    return value.strip()


async def create_model_setting(data: dict) -> dict:
    if not isinstance(data, dict):
        raise ValidationError({"detail": "Ожидается объект настроек"})
    name = _validate_model_name(data.get("ontology_model_name"))
    vertex_type_names = await validate_vertex_type_names(
        data.get("vertex_type_names"), name
    )
    hierarchy_name = await validate_hierarchy_relationship_type_name(
        data.get("hierarchy_relationship_type_name"), name
    )
    intervals = await normalize_intervals(
        data.get("intervals", default_intervals()), name
    )
    await _validate_interval_types_for_model(name, intervals)
    if await RepertoryGridModelSettings.objects.filter(
        ontology_model_name=name
    ).aexists():
        raise Conflict("Настройки для этой модели онтологии уже существуют")
    try:
        instance = await RepertoryGridModelSettings.objects.acreate(
            ontology_model_name=name,
            vertex_type_names=vertex_type_names,
            hierarchy_relationship_type_name=hierarchy_name,
            intervals=intervals,
        )
    except IntegrityError as exc:
        raise Conflict("Настройки для этой модели онтологии уже существуют") from exc
    await _reconcile_model_vertex_types(
        name, None, vertex_type_names
    )
    return await _serialize_model_setting(instance)


async def update_model_setting(setting_id, data: dict) -> dict:
    instance = await _get_model_setting_instance(setting_id)
    if not isinstance(data, dict):
        raise ValidationError({"detail": "Ожидается объект настроек"})
    update_fields = []
    old_vertex_type_names = list(instance.vertex_type_names or [])
    target_name = instance.ontology_model_name
    if "ontology_model_name" in data:
        name = _validate_model_name(data["ontology_model_name"])
        if name != instance.ontology_model_name:
            if await RepertoryGridModelSettings.objects.filter(
                ontology_model_name=name
            ).exclude(pk=instance.pk).aexists():
                raise Conflict("Настройки для этой модели онтологии уже существуют")
            instance.ontology_model_name = name
            target_name = name
            update_fields.append("ontology_model_name")
    raw_vertex_names = (
        data["vertex_type_names"]
        if "vertex_type_names" in data
        else instance.vertex_type_names
    )
    vertex_type_names = await validate_vertex_type_names(
        raw_vertex_names, target_name
    )
    if (
        "vertex_type_names" in data
        or instance.vertex_type_names != vertex_type_names
    ):
        instance.vertex_type_names = vertex_type_names
        update_fields.append("vertex_type_names")
    raw_hierarchy_name = (
        data["hierarchy_relationship_type_name"]
        if "hierarchy_relationship_type_name" in data
        else instance.hierarchy_relationship_type_name
    )
    hierarchy_name = await validate_hierarchy_relationship_type_name(
        raw_hierarchy_name, target_name
    )
    if (
        "hierarchy_relationship_type_name" in data
        or instance.hierarchy_relationship_type_name != hierarchy_name
    ):
        instance.hierarchy_relationship_type_name = hierarchy_name
        update_fields.append("hierarchy_relationship_type_name")
    if "intervals" in data:
        intervals = await normalize_intervals(data["intervals"], target_name)
        await _validate_interval_types_for_model(target_name, intervals)
        instance.intervals = intervals
        update_fields.append("intervals")
    elif "ontology_model_name" in data and update_fields:
        intervals = await normalize_intervals(instance.intervals, target_name)
        await _validate_interval_types_for_model(target_name, intervals)
        instance.intervals = intervals
        update_fields.append("intervals")
    if update_fields:
        update_fields.append("updated_at")
        try:
            await instance.asave(update_fields=update_fields)
        except IntegrityError as exc:
            raise Conflict("Настройки для этой модели онтологии уже существуют") from exc
    await _reconcile_model_vertex_types(
        instance.ontology_model_name,
        old_vertex_type_names,
        list(instance.vertex_type_names or []),
    )
    return await _serialize_model_setting(instance)


async def delete_model_setting(setting_id) -> None:
    instance = await _get_model_setting_instance(setting_id)
    await instance.adelete()


async def get_default_model_settings(ontology_model_name: str | None = None) -> dict:
    if ontology_model_name:
        role_names = await resolve_relationship_type_names(ontology_model_name)
    else:
        role_names = {
            role: DEFAULT_MODEL_SETTINGS[ROLE_TO_TYPE_SETTING_KEY[role]]
            for role in RELATION_ROLES
        }
    intervals = [
        {
            "min": rule["min"],
            "max": rule["max"],
            "relationship_type_name": role_names[rule["relationship_role"]],
        }
        for rule in default_intervals()
    ]
    grids_count = 0
    if ontology_model_name:
        grids_count = await count_model_grids(ontology_model_name)
    return {
        "ontology_model_name": ontology_model_name,
        "vertex_type_names": await default_vertex_type_names(
            ontology_model_name
        ),
        "hierarchy_relationship_type_name": None,
        "intervals": intervals,
        "grids_count": grids_count,
    }


async def list_models_data() -> list[dict]:
    return await structure_service.list_models_data()


async def _serialize_ontology_item(ontology: Ontology) -> dict:
    model = await find_ontology_model_for_read(ontology)
    settings_configured = False
    elements_count = 0
    if model is None:
        ontology_model_name = None
        ontology_model_id = None
    else:
        ontology_model_name = model.name
        ontology_model_id = str(model.id)
        settings = await RepertoryGridModelSettings.objects.filter(
            ontology_model_name=model.name
        ).afirst()
        settings_configured = bool(settings and settings.vertex_type_names)
        if settings_configured:
            type_ids = set()
            for type_name in settings.vertex_type_names:
                vertex_type = await find_vertex_type_in_family(
                    model.id, type_name
                )
                if vertex_type is not None:
                    type_ids.add(vertex_type.id)
            elements_count = await Vertex.objects.filter(
                ontology=ontology,
                type_id__in=type_ids,
            ).acount()
        else:
            elements_count = await Vertex.objects.filter(
                ontology=ontology
            ).acount()
    return {
        "id": str(ontology.id),
        "name": ontology.name,
        "label": ontology.label,
        "description": ontology.description,
        "user_id": ontology.user_id,
        "ontology_model_id": ontology_model_id,
        "ontology_model_name": ontology_model_name,
        "settings_configured": settings_configured,
        "elements_count": elements_count,
    }


async def list_ontologies_data(
    user_id: int | None, model_names: list[str] | None = None
) -> dict:
    names = None
    if model_names:
        names = [str(name) for name in model_names]
    else:
        env_names = [
            name.strip()
            for name in os.getenv(
                "AT_ONTOLOGY_REPERTORY_GRIDS_DEFAULT_MODELS", ""
            ).split(",")
            if name.strip()
        ]
        if env_names:
            names = env_names
    filter_models = None
    if names is not None:
        filter_models = [
            model
            async for model in OntologyModel.objects.filter(name__in=names)
        ]
        found_names = {model.name for model in filter_models}
        missing = [name for name in names if name not in found_names]
        if missing:
            raise ValidationError(
                {"models": "Модель онтологии не найдена"}
            )
    queryset = Ontology.objects.all().order_by("name")
    if filter_models is not None:
        if not filter_models:
            return {"public": [], "personal": []}
        allowed_model_ids = set()
        for model in filter_models:
            allowed_model_ids |= await model_importer_family_ids(model.id)
        queryset = queryset.filter(imports__id__in=allowed_model_ids).distinct()
    public = []
    async for ontology in queryset.filter(user_id__isnull=True):
        public.append(await _serialize_ontology_item(ontology))
    personal = []
    if user_id is not None:
        async for ontology in queryset.filter(user_id=user_id):
            personal.append(await _serialize_ontology_item(ontology))
    return {"public": public, "personal": personal}


async def get_ontology_detail(ontology_id: str, user_id: int | None) -> dict:
    ontology = await get_ontology_or_404(ontology_id)
    check_read_access(ontology, user_id)
    return await _serialize_ontology_item(ontology)


async def get_ontology_tree(ontology_id: str, user_id: int | None) -> dict:
    return await structure_service.get_ontology_tree(ontology_id, user_id)


async def list_model_vertex_type_names(ontology_model_id) -> list[str]:
    return await structure_service.get_model_vertex_type_names(ontology_model_id)


async def list_model_relationship_type_names(ontology_model_id) -> list[str]:
    return await structure_service.get_model_relationship_type_names(
        ontology_model_id
    )


async def list_model_type_property_names(
    ontology_model_id, type_name: str
) -> list[str]:
    return await structure_service.get_model_type_property_names(
        ontology_model_id, type_name
    )


@dataclass
class ScopeContext:
    ontology: Ontology
    ontology_model: OntologyModel
    settings: RepertoryGridModelSettings
    candidates: list[dict]
    ancestor_ids: dict[str, set[str]]


def _vertex_sort_key(vertex: Vertex) -> tuple:
    return (
        (vertex.label or vertex.name or "").lower(),
        vertex.name or "",
        str(vertex.id),
    )


def _serialize_vertex(
    vertex: Vertex, parent_id: str | None = None
) -> dict:
    return {
        "id": str(vertex.id),
        "name": vertex.name,
        "label": vertex.label,
        "description": vertex.description,
        "type": vertex.type.name,
        "type_label": vertex.type.label or vertex.type.name,
        "parent_id": parent_id,
    }


async def get_required_model_settings(
    ontology: Ontology,
) -> tuple[OntologyModel, RepertoryGridModelSettings]:
    ontology_model = await resolve_ontology_model(ontology)
    settings = await RepertoryGridModelSettings.objects.filter(
        ontology_model_name=ontology_model.name
    ).afirst()
    if settings is None or not settings.vertex_type_names:
        raise ModelSettingsRequiredConflict()
    names = settings.vertex_type_names
    if not isinstance(names, list) or not all(
        isinstance(name, str) and name.strip() for name in names
    ):
        raise ModelSettingsInvalidConflict(
            "Список типов вершин в настройках модели некорректен"
        )
    for name in names:
        if await find_vertex_type_in_family(ontology_model.id, name) is None:
            raise ModelSettingsInvalidConflict(
                f"Тип вершины «{name}» отсутствует в модели онтологии или её импортах"
            )
    hierarchy_name = settings.hierarchy_relationship_type_name
    if hierarchy_name:
        hierarchy_type = await find_relationship_type_in_family(
            ontology_model.id, hierarchy_name
        )
        if hierarchy_type is None:
            raise ModelSettingsInvalidConflict(
                "Тип иерархической связи "
                f"«{hierarchy_name}» отсутствует в модели онтологии или её импортах"
            )
    return ontology_model, settings


async def get_scope_context(
    ontology_id, user_id: int | None, *, write: bool = False
) -> ScopeContext:
    ontology = await get_ontology_or_404(ontology_id)
    if write:
        check_write_access(ontology, user_id)
    else:
        check_read_access(ontology, user_id)
    ontology_model, settings = await get_required_model_settings(ontology)
    type_ids = set()
    for type_name in settings.vertex_type_names:
        vertex_type = await find_vertex_type_in_family(
            ontology_model.id, type_name
        )
        if vertex_type is not None:
            type_ids.add(vertex_type.id)
    vertices = [
        vertex
        async for vertex in Vertex.objects.filter(
            ontology=ontology,
            type_id__in=type_ids,
        ).select_related("type")
    ]
    vertices_by_id = {str(vertex.id): vertex for vertex in vertices}
    hierarchy_name = settings.hierarchy_relationship_type_name
    if not hierarchy_name:
        ordered = sorted(vertices, key=_vertex_sort_key)
        candidates = [
            _serialize_vertex(vertex, parent_id=None) for vertex in ordered
        ]
        ancestor_ids = {str(vertex.id): set() for vertex in ordered}
        return ScopeContext(
            ontology=ontology,
            ontology_model=ontology_model,
            settings=settings,
            candidates=candidates,
            ancestor_ids=ancestor_ids,
        )

    hierarchy_type = await find_relationship_type_in_family(
        ontology_model.id, hierarchy_name
    )
    if hierarchy_type is None:
        raise ModelSettingsInvalidConflict(
            "Тип иерархической связи "
            f"«{hierarchy_name}» отсутствует в модели онтологии или её импортах"
        )
    vertex_ids = [vertex.id for vertex in vertices]
    parents_by_child = {str(vertex.id): [] for vertex in vertices}
    async for source_id, target_id in Relationship.objects.filter(
        ontology=ontology,
        type=hierarchy_type,
        source_id__in=vertex_ids,
        target_id__in=vertex_ids,
    ).values_list("source_id", "target_id"):
        source = str(source_id)
        target = str(target_id)
        if source in vertices_by_id and target in vertices_by_id:
            parents_by_child[target].append(source)
    chosen_parent: dict[str, str] = {}
    for child_id, parent_ids in parents_by_child.items():
        unique_parent_ids = sorted(
            set(parent_ids),
            key=lambda parent_id: _vertex_sort_key(
                vertices_by_id[parent_id]
            ),
        )
        if unique_parent_ids:
            chosen_parent[child_id] = unique_parent_ids[0]
    children_by_parent = {vertex_id: [] for vertex_id in vertices_by_id}
    for child_id, parent_id in chosen_parent.items():
        children_by_parent[parent_id].append(child_id)
    candidates: list[dict] = []
    ancestor_ids: dict[str, set[str]] = {}
    visited: set[str] = set()

    def build(
        vertex_id: str,
        parent_id: str | None,
        ancestors: set[str],
    ) -> None:
        if vertex_id in visited:
            return
        visited.add(vertex_id)
        candidates.append(
            _serialize_vertex(vertices_by_id[vertex_id], parent_id=parent_id)
        )
        ancestor_ids[vertex_id] = set(ancestors)
        child_ids = sorted(
            (
                child_id
                for child_id in children_by_parent[vertex_id]
                if child_id not in visited
            ),
            key=lambda child_id: _vertex_sort_key(
                vertices_by_id[child_id]
            ),
        )
        next_ancestors = set(ancestors) | {vertex_id}
        for child_id in child_ids:
            build(child_id, vertex_id, next_ancestors)

    root_ids = sorted(
        (
            vertex_id
            for vertex_id in vertices_by_id
            if vertex_id not in chosen_parent
        ),
        key=lambda vertex_id: _vertex_sort_key(vertices_by_id[vertex_id]),
    )
    for vertex_id in root_ids:
        build(vertex_id, None, set())
    for vertex_id in sorted(
        vertices_by_id,
        key=lambda vertex_id: _vertex_sort_key(vertices_by_id[vertex_id]),
    ):
        if vertex_id not in visited:
            build(vertex_id, None, set())
    return ScopeContext(
        ontology=ontology,
        ontology_model=ontology_model,
        settings=settings,
        candidates=candidates,
        ancestor_ids=ancestor_ids,
    )


def _serialize_construct(construct: Construct) -> dict:
    return {
        "id": str(construct.id),
        "name": construct.name,
        "description": construct.description,
        "weight": construct.weight,
    }


def _serialize_score(score: ConstructScore) -> dict:
    return {
        "id": str(score.id),
        "construct_id": str(score.construct_id),
        "element_id": str(score.element_id),
        "value": score.value,
    }


def serialize_generated_link(link: GeneratedGridLink) -> dict:
    return {
        "id": str(link.id),
        "source_element_id": str(link.source_element_id),
        "target_element_id": str(link.target_element_id),
        "relation_role": link.relation_role,
        "relationship_type_name": link.relationship_type_name,
        "distance_percent": link.distance_percent,
        "direction_uncertain": link.direction_uncertain,
        "ontology_relationship_id": str(link.ontology_relationship_id),
    }


def _grid_summary(
    grid: RepertoryGrid,
    *,
    constructs_count: int,
    scores_count: int,
    links_count: int,
) -> dict:
    return {
        "id": str(grid.id),
        "ontology_id": str(grid.ontology_id),
        "generated_at": grid.generated_at.isoformat() if grid.generated_at else None,
        "results_stale": grid.results_stale,
        "constructs_count": constructs_count,
        "scores_count": scores_count,
        "links_count": links_count,
        "created_at": grid.created_at.isoformat(),
        "updated_at": grid.updated_at.isoformat(),
    }


async def _get_grid_or_404(ontology: Ontology, grid_id) -> RepertoryGrid:
    canonical = _parse_uuid_or_not_found(grid_id, "Решетка не найдена")
    grid = await RepertoryGrid.objects.filter(
        pk=canonical, ontology_id=ontology.id
    ).afirst()
    if grid is None:
        raise NotFound("Решетка не найдена")
    return grid


async def _grid_detail(grid: RepertoryGrid, context: ScopeContext) -> dict:
    constructs = []
    async for construct in Construct.objects.all().order_by("created_at", "id"):
        constructs.append(_serialize_construct(construct))
    scores = []
    async for score in ConstructScore.objects.filter(grid=grid).order_by(
        "created_at", "id"
    ):
        scores.append(_serialize_score(score))
    links = []
    async for link in GeneratedGridLink.objects.filter(grid=grid).order_by(
        "created_at", "id"
    ):
        links.append(serialize_generated_link(link))
    return {
        "id": str(grid.id),
        "ontology_id": str(grid.ontology_id),
        "elements": context.candidates,
        "constructs": constructs,
        "scores": scores,
        "links": links,
        "generated_at": grid.generated_at.isoformat() if grid.generated_at else None,
        "results_stale": grid.results_stale,
        "created_at": grid.created_at.isoformat(),
        "updated_at": grid.updated_at.isoformat(),
    }


async def resolve_grid_access(
    ontology_id, grid_id, user_id: int | None, *, write: bool = False
) -> tuple[Ontology, RepertoryGrid]:
    ontology = await get_ontology_or_404(ontology_id)
    if write:
        check_write_access(ontology, user_id)
    else:
        check_read_access(ontology, user_id)
    grid = await _get_grid_or_404(ontology, grid_id)
    return ontology, grid


async def list_grids(ontology_id, user_id: int | None) -> list[dict]:
    ontology = await get_ontology_or_404(ontology_id)
    check_read_access(ontology, user_id)
    result = []
    async for grid in RepertoryGrid.objects.filter(
        ontology_id=ontology.id
    ).order_by("created_at", "id"):
        constructs_count = await Construct.objects.acount()
        scores_count = await ConstructScore.objects.filter(grid=grid).acount()
        links_count = await GeneratedGridLink.objects.filter(grid=grid).acount()
        result.append(
            _grid_summary(
                grid,
                constructs_count=constructs_count,
                scores_count=scores_count,
                links_count=links_count,
            )
        )
    return result


async def get_grid(ontology_id, grid_id, user_id: int | None) -> dict:
    ontology = await get_ontology_or_404(ontology_id)
    check_read_access(ontology, user_id)
    grid = await _get_grid_or_404(ontology, grid_id)
    context = await get_scope_context(ontology_id, user_id)
    return await _grid_detail(grid, context)


async def create_grid(ontology_id, data=None, user_id: int | None = None) -> dict:
    ontology = await get_ontology_or_404(ontology_id)
    check_write_access(ontology, user_id)
    await get_scope_context(ontology_id, user_id, write=True)
    if await RepertoryGrid.objects.filter(ontology_id=ontology.id).aexists():
        raise Conflict("Матрица онтологии уже существует")
    try:
        grid = await RepertoryGrid.objects.acreate(ontology_id=ontology.id)
    except IntegrityError as exc:
        raise Conflict("Матрица онтологии уже существует") from exc
    return await get_grid(ontology_id, str(grid.id), user_id)


def validate_weight(value) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(float(value))
        or float(value) <= 0
    ):
        raise ValidationError(
            {"weight": "Вес конструкта должен быть положительным конечным числом"}
        )
    return float(value)


def validate_score_value(value) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(float(value))
        or not (0 <= float(value) <= 100)
    ):
        raise ValidationError(
            {"value": "Оценка должна быть числом от 0 до 100"}
        )
    return float(value)


async def _mark_grid_stale(grid: RepertoryGrid) -> None:
    if not grid.results_stale:
        grid.results_stale = True
        await grid.asave(update_fields=["results_stale", "updated_at"])


async def _mark_all_grids_stale() -> None:
    await RepertoryGrid.objects.all().aupdate(
        results_stale=True, updated_at=timezone.now()
    )


async def list_constructs() -> list[dict]:
    result = []
    async for construct in Construct.objects.all().order_by("created_at", "id"):
        result.append(_serialize_construct(construct))
    return result


async def create_construct(data: dict) -> dict:
    if not isinstance(data, dict):
        raise ValidationError({"detail": "Ожидается объект конструкта"})
    raw_name = data.get("name")
    if not isinstance(raw_name, str) or not raw_name.strip():
        raise ValidationError({"name": "Название конструкта обязательно"})
    name = raw_name.strip()
    description = data.get("description", "")
    if not isinstance(description, str):
        raise ValidationError({"description": "Описание должно быть строкой"})
    weight = validate_weight(data.get("weight", 1.0))
    if await Construct.objects.filter(name=name).aexists():
        raise Conflict("Конструкт с таким названием уже существует")
    try:
        construct = await Construct.objects.acreate(
            name=name, description=description, weight=weight
        )
    except IntegrityError as exc:
        raise Conflict("Конструкт с таким названием уже существует") from exc
    await _mark_all_grids_stale()
    return _serialize_construct(construct)


async def get_construct(construct_id) -> dict:
    construct = await _get_construct_or_404(construct_id)
    return _serialize_construct(construct)


async def _get_construct_or_404(construct_id) -> Construct:
    canonical = _parse_uuid_or_not_found(construct_id, "Конструкт не найден")
    construct = await Construct.objects.filter(pk=canonical).afirst()
    if construct is None:
        raise NotFound("Конструкт не найден")
    return construct


async def update_construct(construct_id, data: dict) -> dict:
    construct = await _get_construct_or_404(construct_id)
    if not isinstance(data, dict):
        raise ValidationError({"detail": "Ожидается объект конструкта"})
    update_fields = []
    if "name" in data:
        raw_name = data.get("name")
        if not isinstance(raw_name, str) or not raw_name.strip():
            raise ValidationError({"name": "Название конструкта обязательно"})
        name = raw_name.strip()
        if (
            name != construct.name
            and await Construct.objects.filter(name=name)
            .exclude(pk=construct.pk)
            .aexists()
        ):
            raise Conflict("Конструкт с таким названием уже существует")
        construct.name = name
        update_fields.append("name")
    if "description" in data:
        if not isinstance(data["description"], str):
            raise ValidationError({"description": "Описание должно быть строкой"})
        construct.description = data["description"]
        update_fields.append("description")
    if "weight" in data:
        construct.weight = validate_weight(data["weight"])
        update_fields.append("weight")
    if update_fields:
        update_fields.append("updated_at")
        try:
            await construct.asave(update_fields=update_fields)
        except IntegrityError as exc:
            raise Conflict("Конструкт с таким названием уже существует") from exc
        await _mark_all_grids_stale()
    return _serialize_construct(construct)


async def delete_construct(construct_id) -> None:
    construct = await _get_construct_or_404(construct_id)
    await construct.adelete()
    await _mark_all_grids_stale()


async def save_scores(
    ontology_id, grid_id, data: dict, user_id: int | None
) -> list[dict]:
    ontology = await get_ontology_or_404(ontology_id)
    check_write_access(ontology, user_id)
    grid = await _get_grid_or_404(ontology, grid_id)
    context = await get_scope_context(ontology_id, user_id, write=True)
    if not isinstance(data, dict) or not isinstance(data.get("scores"), list):
        raise ValidationError({"scores": "Требуется список оценок"})
    raw_items = data["scores"]
    parsed = []
    construct_ids = set()
    candidate_ids = {candidate["id"] for candidate in context.candidates}
    for item in raw_items:
        if not isinstance(item, dict):
            raise ValidationError({"scores": "Каждая оценка должна быть объектом"})
        construct_id = _parse_uuid(item.get("construct_id"), "construct_id")
        element_id = _parse_uuid(item.get("element_id"), "element_id")
        value = validate_score_value(item.get("value"))
        if str(element_id) not in candidate_ids:
            raise ValidationError(
                {"element_id": "Элемент не входит в область решетки"}
            )
        construct_ids.add(construct_id)
        parsed.append((construct_id, element_id, value))
    if construct_ids:
        constructs = {}
        async for construct in Construct.objects.filter(
            pk__in=construct_ids
        ):
            constructs[construct.id] = construct
        if len(constructs) != len(construct_ids):
            raise NotFound("Конструкт не найден")
    else:
        constructs = {}
    result = []
    for construct_id, element_id, value in parsed:
        construct = constructs[construct_id]
        score = await ConstructScore.objects.filter(
            grid=grid, construct=construct, element_id=element_id
        ).afirst()
        if score is not None:
            score.value = value
            await score.asave(update_fields=["value", "updated_at"])
        else:
            try:
                score = await ConstructScore.objects.acreate(
                    grid=grid,
                    construct=construct,
                    element_id=element_id,
                    value=value,
                )
            except IntegrityError:
                score = await ConstructScore.objects.filter(
                    grid=grid, construct=construct, element_id=element_id
                ).afirst()
                if score is None:
                    raise
                score.value = value
                await score.asave(update_fields=["value", "updated_at"])
        result.append(_serialize_score(score))
    if parsed:
        await _mark_grid_stale(grid)
    return result


async def delete_score(
    ontology_id, grid_id, score_id, user_id: int | None
) -> None:
    ontology = await get_ontology_or_404(ontology_id)
    check_write_access(ontology, user_id)
    grid = await _get_grid_or_404(ontology, grid_id)
    canonical = _parse_uuid_or_not_found(score_id, "Оценка не найдена")
    score = await ConstructScore.objects.filter(
        pk=canonical, grid=grid
    ).afirst()
    if score is None:
        raise NotFound("Оценка не найдена")
    await score.adelete()
    await _mark_grid_stale(grid)


def are_in_different_branches(
    ancestor_ids: dict[str, set[str]] | dict[str, dict[str, set[str]]],
    a_id: str,
    b_id: str,
) -> bool:
    if a_id == b_id:
        return False
    return a_id not in ancestor_ids.get(b_id, set()) and b_id not in ancestor_ids.get(
        a_id, set()
    )


def match_interval(intervals: list[dict], distance_percent: float) -> dict | None:
    for rule in intervals:
        minimum = float(rule["min"])
        maximum = float(rule["max"])
        if minimum <= distance_percent < maximum:
            return rule
        if distance_percent == maximum == 100.0:
            return rule
    return None


def calculate_distance_percent(
    profiles, construct_ids, a_id: str, b_id: str
) -> float:
    total = 0.0
    profile_a = profiles.get(a_id, {})
    profile_b = profiles.get(b_id, {})
    for construct_id in construct_ids:
        diff = float(profile_a.get(construct_id, 0.0)) - float(
            profile_b.get(construct_id, 0.0)
        )
        total += diff * diff
    return math.sqrt(total) / math.sqrt(len(construct_ids))


async def _parse_generate_payload(grid: RepertoryGrid, data):
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise ValidationError({"detail": "Ожидается объект параметров генерации"})
    all_constructs = []
    async for construct in Construct.objects.all().order_by(
        "created_at", "id"
    ):
        all_constructs.append(construct)
    raw_ids = data.get("construct_ids")
    if raw_ids is None:
        selected = all_constructs
    else:
        if not isinstance(raw_ids, (list, tuple)) or not raw_ids:
            raise ValidationError(
                {"construct_ids": "Требуется непустой список идентификаторов конструктов"}
            )
        parsed_ids = []
        for raw_id in raw_ids:
            try:
                parsed_ids.append(uuid.UUID(str(raw_id)))
            except (ValueError, AttributeError, TypeError) as exc:
                raise ValidationError(
                    {"construct_ids": "Некорректный идентификатор конструкта"}
                ) from exc
        by_id = {construct.id: construct for construct in all_constructs}
        if any(construct_id not in by_id for construct_id in parsed_ids):
            raise ValidationError({"construct_ids": "Конструкт не найден"})
        selected_ids = set(parsed_ids)
        selected = [
            construct for construct in all_constructs if construct.id in selected_ids
        ]
    confirm_missing = data.get("confirm_missing", False)
    if not isinstance(confirm_missing, bool):
        raise ValidationError(
            {"confirm_missing": "Параметр confirm_missing должен быть логическим"}
        )
    default_value = validate_score_value(data.get("default_value", 0))
    return selected, confirm_missing, default_value


async def _resolve_relationship_types(
    ontology_model: OntologyModel, type_names: set[str]
) -> dict[str, RelationshipType]:
    result = {}
    for type_name in sorted(type_names):
        relationship_type = await find_relationship_type_in_family(
            ontology_model.id, type_name
        )
        if relationship_type is None:
            raise Conflict(
                "В модели онтологии или её импортах отсутствует тип связи: "
                f"{type_name}"
            )
        result[type_name] = relationship_type
    return result


async def _create_owned_relationship(
    ontology: Ontology,
    relationship_type: RelationshipType,
    source_id: str,
    target_id: str,
) -> Relationship:
    for _ in range(5):
        name = f"amrr_link_{uuid.uuid4().hex[:8]}"
        try:
            return await Relationship.objects.acreate(
                ontology=ontology,
                type=relationship_type,
                source_id=uuid.UUID(str(source_id)),
                target_id=uuid.UUID(str(target_id)),
                name=name,
            )
        except IntegrityError:
            continue
    raise Conflict("Не удалось создать уникальное имя связи")


async def _persist_generated_link(
    grid: RepertoryGrid,
    payload: dict,
    relationship: Relationship,
    existing: GeneratedGridLink | None = None,
) -> GeneratedGridLink:
    data = {
        "source_element_id": uuid.UUID(str(payload["source_element_id"])),
        "target_element_id": uuid.UUID(str(payload["target_element_id"])),
        "relation_role": payload["relation_role"],
        "relationship_type_name": payload["relationship_type_name"],
        "distance_percent": payload["distance_percent"],
        "direction_uncertain": payload["direction_uncertain"],
        "ontology_relationship_id": relationship.id,
    }
    if existing is None:
        return await GeneratedGridLink.objects.acreate(grid=grid, **data)
    for field, value in data.items():
        setattr(existing, field, value)
    await existing.asave(update_fields=[*data.keys(), "updated_at"])
    return existing


async def generate_grid_links(
    ontology_id, grid_id, user_id: int | None, data: dict | None = None
) -> dict:
    ontology = await get_ontology_or_404(ontology_id)
    check_write_access(ontology, user_id)
    grid = await _get_grid_or_404(ontology, grid_id)
    context = await get_scope_context(ontology_id, user_id, write=True)
    if len(context.candidates) < 2:
        raise Conflict("Недостаточно элементов области для генерации")
    selected, confirm_missing, default_value = await _parse_generate_payload(
        grid, data
    )
    if not selected:
        raise Conflict("Недостаточно конструктов для генерации")
    interval_rules = await get_effective_interval_settings(
        context.ontology_model.name
    )
    type_names = await resolve_relationship_type_names(context.ontology_model.name)
    reverse_roles = {type_name: role for role, type_name in type_names.items()}
    relationship_types = await _resolve_relationship_types(
        context.ontology_model,
        {rule["relationship_type_name"] for rule in interval_rules},
    )

    selected_ids = [str(construct.id) for construct in selected]
    weights = {str(construct.id): float(construct.weight) for construct in selected}
    candidates = context.candidates
    candidate_ids = [item["id"] for item in candidates]
    candidate_uuids = [uuid.UUID(item["id"]) for item in candidates]

    profiles = {candidate_id: {} for candidate_id in candidate_ids}
    async for score in ConstructScore.objects.filter(
        grid=grid,
        construct_id__in=[construct.id for construct in selected],
        element_id__in=candidate_uuids,
    ):
        profiles[str(score.element_id)][str(score.construct_id)] = float(score.value)

    missing = []
    construct_by_id = {str(construct.id): construct for construct in selected}
    for construct in selected:
        construct_id = str(construct.id)
        for candidate in candidates:
            element_id = candidate["id"]
            if construct_id not in profiles[element_id]:
                missing.append(
                    {"construct_id": construct_id, "element_id": element_id}
                )
    if missing and not confirm_missing:
        raise MissingScoresConflict(missing)
    missing_filled = 0
    if missing:
        for item in missing:
            construct = construct_by_id[item["construct_id"]]
            element_uuid = uuid.UUID(item["element_id"])
            await ConstructScore.objects.acreate(
                grid=grid,
                construct=construct,
                element_id=element_uuid,
                value=default_value,
            )
            profiles[item["element_id"]][item["construct_id"]] = default_value
            missing_filled += 1
        await _mark_grid_stale(grid)

    targets = []
    pairs_total = 0
    skipped_pairs = 0
    for index, a_node in enumerate(candidates):
        a_id = a_node["id"]
        for b_node in candidates[index + 1 :]:
            b_id = b_node["id"]
            if not are_in_different_branches(context.ancestor_ids, a_id, b_id):
                continue
            pairs_total += 1
            distance_percent = calculate_distance_percent(
                profiles, selected_ids, a_id, b_id
            )
            matched_rule = match_interval(interval_rules, distance_percent)
            if matched_rule is None:
                skipped_pairs += 1
                continue
            type_name = matched_rule["relationship_type_name"]
            role = reverse_roles.get(type_name, "")
            direction = resolve_direction(
                DirectionRequest(
                    element_a_id=a_id,
                    element_b_id=b_id,
                    profiles=profiles,
                    weights=weights,
                    construct_ids=selected_ids,
                )
            )
            targets.append(
                {
                    "pair_key": tuple(sorted((a_id, b_id))),
                    "source_element_id": direction.source_element_id,
                    "target_element_id": direction.target_element_id,
                    "relation_role": role,
                    "relationship_type_name": type_name,
                    "distance_percent": distance_percent,
                    "direction_uncertain": direction.uncertain,
                    "relationship_type": relationship_types[type_name],
                }
            )

    target_by_pair = {target["pair_key"]: target for target in targets}
    existing_links = []
    async for link in GeneratedGridLink.objects.filter(grid=grid).order_by(
        "created_at", "id"
    ):
        existing_links.append(link)
    existing_by_pair = {
        tuple(
            sorted(
                (str(link.source_element_id), str(link.target_element_id))
            )
        ): link
        for link in existing_links
    }
    relationship_ids = {
        link.ontology_relationship_id for link in existing_links
    }
    relationships_by_id = {}
    if relationship_ids:
        async for relationship in Relationship.objects.filter(
            pk__in=relationship_ids, ontology=context.ontology
        ):
            relationships_by_id[relationship.id] = relationship

    created_relationship_ids = []
    created_link_ids = []
    try:
        for pair_key, existing in existing_by_pair.items():
            if pair_key not in target_by_pair:
                relationship = relationships_by_id.get(
                    existing.ontology_relationship_id
                )
                if relationship is not None:
                    await relationship.adelete()
                await existing.adelete()
        for target in targets:
            existing = existing_by_pair.get(target["pair_key"])
            if existing is not None:
                relationship = relationships_by_id.get(
                    existing.ontology_relationship_id
                )
                if relationship is None:
                    relationship = await _create_owned_relationship(
                        context.ontology,
                        target["relationship_type"],
                        target["source_element_id"],
                        target["target_element_id"],
                    )
                    created_relationship_ids.append(relationship.id)
                else:
                    relationship.type = target["relationship_type"]
                    relationship.source_id = uuid.UUID(
                        str(target["source_element_id"])
                    )
                    relationship.target_id = uuid.UUID(
                        str(target["target_element_id"])
                    )
                    await relationship.asave(
                        update_fields=["type", "source", "target"]
                    )
                await _persist_generated_link(
                    grid, target, relationship=relationship, existing=existing
                )
            else:
                relationship = await _create_owned_relationship(
                    context.ontology,
                    target["relationship_type"],
                    target["source_element_id"],
                    target["target_element_id"],
                )
                created_relationship_ids.append(relationship.id)
                link = await _persist_generated_link(
                    grid, target, relationship=relationship, existing=None
                )
                created_link_ids.append(link.id)
        grid.generated_at = timezone.now()
        grid.results_stale = False
        await grid.asave(
            update_fields=["generated_at", "results_stale", "updated_at"]
        )
    except Exception:
        for relationship_id in reversed(created_relationship_ids):
            await Relationship.objects.filter(pk=relationship_id).adelete()
        for link_id in reversed(created_link_ids):
            await GeneratedGridLink.objects.filter(pk=link_id).adelete()
        grid.results_stale = True
        await grid.asave(update_fields=["results_stale", "updated_at"])
        raise

    result_links = []
    async for link in GeneratedGridLink.objects.filter(grid=grid).order_by(
        "created_at", "id"
    ):
        result_links.append(serialize_generated_link(link))
    return {
        "generated_at": grid.generated_at.isoformat(),
        "construct_ids": selected_ids,
        "links": result_links,
        "pairs_total": pairs_total,
        "links_count": len(targets),
        "skipped_pairs": skipped_pairs,
        "missing_filled": missing_filled,
    }


async def get_generated_links(
    ontology_id, grid_id, user_id: int | None
) -> list[dict]:
    ontology = await get_ontology_or_404(ontology_id)
    check_read_access(ontology, user_id)
    grid = await _get_grid_or_404(ontology, grid_id)
    result = []
    async for link in GeneratedGridLink.objects.filter(grid=grid).order_by(
        "created_at", "id"
    ):
        result.append(serialize_generated_link(link))
    return result


async def delete_grid(ontology_id, grid_id, user_id: int | None) -> None:
    ontology = await get_ontology_or_404(ontology_id)
    check_write_access(ontology, user_id)
    grid = await _get_grid_or_404(ontology, grid_id)
    relationship_ids = []
    async for link in GeneratedGridLink.objects.filter(grid=grid):
        relationship_ids.append(link.ontology_relationship_id)
    if relationship_ids:
        await Relationship.objects.filter(
            ontology=ontology, pk__in=relationship_ids
        ).adelete()
    await grid.adelete()
