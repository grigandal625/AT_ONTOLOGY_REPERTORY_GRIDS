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
from at_ontology.apps.ontology_model.models import OntologyModel
from at_ontology.apps.ontology_model.models import RelationshipType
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
    find_course_model_for_ontology,
)
from at_ontology_structure.apps.course_structure.compatibility import (
    get_compatible_models,
)
from at_ontology_structure.apps.course_structure.compatibility import (
    get_effective_settings,
)
from at_ontology_structure.apps.course_structure.enums import DEFAULT_MODEL_SETTINGS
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


async def get_course_model(ontology: Ontology) -> OntologyModel:
    ontology_model = await find_course_model_for_ontology(ontology)
    if ontology_model is None:
        raise Conflict("Для онтологии не найдена совместимая модель")
    return ontology_model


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
    result = []
    async for relationship_type in RelationshipType.objects.filter(
        ontology_model=ontology_model
    ).order_by("name"):
        if await _relationship_type_has_required(relationship_type):
            continue
        result.append(
            {
                "name": relationship_type.name,
                "label": relationship_type.label,
                "description": relationship_type.description,
            }
        )
    return result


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
        "intervals": intervals,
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
            ontology_model_name=name, intervals=intervals
        )
    except IntegrityError as exc:
        raise Conflict("Настройки для этой модели онтологии уже существуют") from exc
    return await _serialize_model_setting(instance)


async def update_model_setting(setting_id, data: dict) -> dict:
    instance = await _get_model_setting_instance(setting_id)
    if not isinstance(data, dict):
        raise ValidationError({"detail": "Ожидается объект настроек"})
    update_fields = []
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
    return {
        "ontology_model_name": ontology_model_name,
        "intervals": intervals,
    }


async def list_models_data() -> list[dict]:
    return await structure_service.list_models_data()


async def list_ontologies_data(
    user_id: int | None, model_names: list[str] | None = None
) -> dict:
    if not model_names:
        env_names = [
            name.strip()
            for name in os.getenv(
                "AT_ONTOLOGY_REPERTORY_GRIDS_DEFAULT_MODELS", ""
            ).split(",")
            if name.strip()
        ]
        if env_names:
            model_names = env_names
        else:
            compatible_models = await get_compatible_models()
            model_names = [ontology_model.name for ontology_model in compatible_models]
    return await structure_service.list_ontologies_data(
        user_id, model_names=model_names
    )


async def get_ontology_detail(ontology_id: str, user_id: int | None) -> dict:
    return await structure_service.get_ontology_detail(ontology_id, user_id)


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
    settings: dict
    candidates: list[dict]
    ancestor_ids: dict[str, set[str]]


def _public_node(node: dict) -> dict:
    return {
        "id": str(node.get("id")),
        "name": node.get("name"),
        "label": node.get("label"),
        "type": node.get("type"),
        "type_label": node.get("type_label"),
        "parent_id": node.get("parent_id"),
    }


def extract_full_scope_data(
    tree: list[dict],
) -> tuple[list[dict], dict[str, set[str]]]:
    candidates: list[dict] = []
    ancestor_ids: dict[str, set[str]] = {}
    seen: set[str] = set()

    def walk(nodes, ancestors):
        for node in nodes or []:
            node_id = str(node.get("id"))
            if node_id in seen:
                continue
            seen.add(node_id)
            candidates.append(_public_node(node))
            ancestor_ids[node_id] = set(ancestors)
            walk(
                node.get("children") or [],
                set(ancestors) | {node_id},
            )

    walk(tree, set())
    return candidates, ancestor_ids


async def get_scope_context(
    ontology_id, user_id: int | None, *, write: bool = False
) -> ScopeContext:
    ontology = await get_ontology_or_404(ontology_id)
    if write:
        check_write_access(ontology, user_id)
    else:
        check_read_access(ontology, user_id)
    ontology_model = await get_course_model(ontology)
    settings = await get_effective_settings(ontology_model.name)
    tree_data = await structure_service.get_ontology_tree(
        str(ontology.id), user_id
    )
    candidates, ancestor_ids = extract_full_scope_data(tree_data.get("tree", []))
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


def _tree_node_index(tree: list[dict]) -> dict[str, dict]:
    index: dict[str, dict] = {}

    def walk(nodes, seen):
        for node in nodes or []:
            node_id = str(node.get("id"))
            if node_id in seen:
                continue
            seen.add(node_id)
            index[node_id] = node
            walk(node.get("children") or [], seen)

    walk(tree, set())
    return index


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
    await get_course_model(ontology)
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
        relationship_type = await RelationshipType.objects.filter(
            ontology_model=ontology_model, name=type_name
        ).afirst()
        if relationship_type is None:
            raise Conflict(f"В модели онтологии отсутствует тип связи: {type_name}")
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
