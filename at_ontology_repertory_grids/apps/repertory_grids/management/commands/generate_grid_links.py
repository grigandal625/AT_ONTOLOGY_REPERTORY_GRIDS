import json
import uuid
from pathlib import Path

from asgiref.sync import async_to_sync
from django.core.management.base import BaseCommand
from django.core.management.base import CommandError

from at_ontology.apps.ontology.models import Ontology
from at_ontology_repertory_grids.apps.repertory_grids import service
from at_ontology_repertory_grids.apps.repertory_grids.models import RepertoryGrid
from at_ontology_repertory_grids.apps.repertory_grids.models import (
    RepertoryGridModelSettings,
)

SETTINGS_FIELDS = (
    "ontology_model_name",
    "vertex_type_names",
    "hierarchy_relationship_type_name",
    "intervals",
)


def _normalize_setting_item(item, *, fallback_model_name=None):
    if not isinstance(item, dict):
        raise CommandError("Элемент настроек JSON должен быть объектом")
    payload = {}
    for key in SETTINGS_FIELDS:
        if key in item:
            payload[key] = item[key]
    if "ontology_model_name" not in payload and "model_name" in item:
        payload["ontology_model_name"] = item["model_name"]
    if "ontology_model_name" not in payload and fallback_model_name:
        payload["ontology_model_name"] = fallback_model_name
    name = payload.get("ontology_model_name")
    if not isinstance(name, str) or not name.strip():
        raise CommandError(
            "В настройках JSON отсутствует ontology_model_name"
        )
    payload["ontology_model_name"] = name.strip()
    return payload


def _parse_settings_document(data, source: str):
    if isinstance(data, list):
        return [_normalize_setting_item(item) for item in data]
    if not isinstance(data, dict):
        raise CommandError(f"Файл настроек {source} должен содержать объект или список")
    if isinstance(data.get("settings"), list):
        return [_normalize_setting_item(item) for item in data["settings"]]
    if "ontology_model_name" in data or "model_name" in data:
        return [_normalize_setting_item(data)]
    if data and all(isinstance(value, dict) for value in data.values()):
        return [
            _normalize_setting_item(item, fallback_model_name=name)
            for name, item in data.items()
        ]
    raise CommandError(
        f"Не удалось распознать формат настроек в файле {source}: "
        "ожидается объект с ontology_model_name, список или словарь моделей"
    )


async def _apply_settings(payloads):
    outcomes = []
    for payload in payloads:
        name = payload["ontology_model_name"]
        instance = await RepertoryGridModelSettings.objects.filter(
            ontology_model_name=name
        ).afirst()
        if instance is None:
            await service.create_model_setting(payload)
            outcomes.append(("созданы", name))
        else:
            await service.update_model_setting(instance.id, payload)
            outcomes.append(("обновлены", name))
    return outcomes


def _resolve_ontologies(values):
    if not values:
        result = []
        seen = set()
        for grid in RepertoryGrid.objects.all().order_by("created_at", "id"):
            ontology = Ontology.objects.filter(pk=grid.ontology_id).first()
            if ontology is None or ontology.id in seen:
                continue
            seen.add(ontology.id)
            result.append(ontology)
        return result
    queryset = Ontology.objects.all().order_by("name")
    result = []
    seen = set()
    for raw in values:
        ontology = None
        try:
            ontology_id = uuid.UUID(str(raw))
        except (ValueError, AttributeError, TypeError):
            ontology_id = None
        if ontology_id is not None:
            ontology = queryset.filter(pk=ontology_id).first()
        else:
            ontology = queryset.filter(name=str(raw)).first()
        if ontology is None:
            raise CommandError(f"Онтология не найдена: {raw}")
        if ontology.id in seen:
            continue
        seen.add(ontology.id)
        result.append(ontology)
    return result


class Command(BaseCommand):
    help = (
        "Запускает расчёт связей для репертуарных решёток; при необходимости "
        "загружает настройки моделей из JSON-файлов (файлы имеют приоритет "
        "над существующими настройками в БД)."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--ontology",
            action="append",
            default=[],
            help=(
                "UUID или имя онтологии (можно несколько раз). По умолчанию "
                "обрабатываются все онтологии с существующими решётками."
            ),
        )
        parser.add_argument(
            "--settings-json",
            action="extend",
            nargs="+",
            default=[],
            help=(
                "Путь(и) к JSON-файлам с настройками моделей онтологий. "
                "Можно передать несколько файлов; файл может содержать один "
                "объект настроек, список объектов или словарь моделей. "
                "Настройки из файлов создаются при отсутствии в БД и "
                "перезаписывают существующие."
            ),
        )
        parser.add_argument(
            "--confirm-missing",
            action="store_true",
            help="Заполнять пропущенные оценки значением --default-score.",
        )
        parser.add_argument(
            "--default-score",
            type=float,
            default=0.0,
            help="Значение для пропущенных оценок при --confirm-missing (0..100).",
        )
        parser.add_argument(
            "--user-id",
            type=int,
            default=None,
            help="ID пользователя для проверки доступа при расчёте связей.",
        )

    def _read_settings_files(self, paths):
        payloads = []
        for raw_path in paths:
            path = Path(raw_path)
            if not path.is_file():
                raise CommandError(f"Файл настроек не найден: {raw_path}")
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise CommandError(
                    f"Не удалось прочитать JSON-настройки {raw_path}: {exc}"
                ) from exc
            payloads.extend(_parse_settings_document(data, str(raw_path)))
        return payloads

    def handle(self, *args, **options):
        default_score = options["default_score"]
        if not (0 <= default_score <= 100):
            raise CommandError("--default-score должен быть в диапазоне 0..100")

        settings_payloads = self._read_settings_files(options["settings_json"])
        if settings_payloads:
            try:
                outcomes = async_to_sync(_apply_settings)(settings_payloads)
            except Exception as exc:
                detail = getattr(exc, "detail", None) or str(exc)
                raise CommandError(
                    f"Ошибка загрузки настроек из JSON: {detail}"
                ) from exc
            for status, name in outcomes:
                self.stdout.write(f"Настройки модели «{name}»: {status}")

        ontologies = _resolve_ontologies(options["ontology"])
        if not ontologies:
            self.stdout.write("Нет онтологий/решёток для расчёта связей.")
            return

        failures = []
        for ontology in ontologies:
            grid = RepertoryGrid.objects.filter(ontology_id=ontology.id).first()
            if grid is None:
                failures.append((ontology.name, "решетка не найдена"))
                self.stderr.write(
                    f"[{ontology.name}] ошибка расчёта связей: решетка не найдена"
                )
                continue
            try:
                result = async_to_sync(service.generate_grid_links)(
                    str(ontology.id),
                    str(grid.id),
                    user_id=options["user_id"],
                    data={
                        "confirm_missing": options["confirm_missing"],
                        "default_value": default_score,
                    },
                )
            except Exception as exc:
                detail = getattr(exc, "detail", None) or str(exc)
                failures.append((ontology.name, detail))
                self.stderr.write(
                    f"[{ontology.name}] ошибка расчёта связей: {detail}"
                )
            else:
                self.stdout.write(
                    f"[{ontology.name}] связи рассчитаны: "
                    f"{result['links_count']} (пар {result['pairs_total']}, "
                    f"пропущено пар {result['skipped_pairs']}, "
                    f"заполнено пропусков {result['missing_filled']})"
                )
        if failures:
            raise CommandError(
                "Не удалось рассчитать связи для онтологий: "
                + "; ".join(f"{name}: {detail}" for name, detail in failures)
            )
