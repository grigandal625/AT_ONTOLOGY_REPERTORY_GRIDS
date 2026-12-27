import json
import sqlite3
import uuid
from pathlib import Path

from django.core.management.base import BaseCommand
from django.core.management.base import CommandError
from django.db import transaction
from django.utils import timezone

from at_ontology.apps.ontology.models import Ontology
from at_ontology.apps.ontology.models import Vertex
from at_ontology_repertory_grids.apps.repertory_grids.models import Construct
from at_ontology_repertory_grids.apps.repertory_grids.models import ConstructScore
from at_ontology_repertory_grids.apps.repertory_grids.models import RepertoryGrid


def _parse_metadata(raw) -> dict:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
        except ValueError:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def _short_type_name(type_name: str) -> str:
    return (type_name or "").rsplit(".", 1)[-1]


class Command(BaseCommand):
    help = (
        "Импортирует конструкты и оценки по вершинам из legacy SQLite-базы "
        "в репертуарные решётки."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--db",
            required=True,
            help="Путь к legacy SQLite-базе (таблицы constructs, topic_constructs).",
        )
        parser.add_argument(
            "--ontology",
            action="append",
            default=[],
            help=(
                "UUID или имя онтологии (можно указывать несколько раз). "
                "По умолчанию обрабатываются все онтологии."
            ),
        )
        parser.add_argument(
            "--vertex-type-name",
            action="append",
            default=[],
            help=(
                "Полное имя типа вершин-элементов (можно несколько раз). "
                "По умолчанию берутся все вершины с metadata.legacy_db_id, "
                "кроме типов Competence."
            ),
        )
        parser.add_argument(
            "--clear-scores",
            action="store_true",
            help="Очистить существующие оценки целевых решёток перед импортом.",
        )

    def _read_legacy(self, db_path: str):
        path = Path(db_path)
        if not path.is_file():
            raise CommandError(f"Legacy-база не найдена: {db_path}")
        conn = sqlite3.connect(str(path))
        try:
            cursor = conn.cursor()
            try:
                cursor.execute("SELECT id, name FROM constructs ORDER BY id")
                constructs = cursor.fetchall()
                cursor.execute(
                    "SELECT ka_topic_id, construct_id, mark "
                    "FROM topic_constructs ORDER BY rowid"
                )
                topic_constructs = cursor.fetchall()
            except sqlite3.Error as exc:
                raise CommandError(
                    f"Не удалось прочитать таблицы constructs/topic_constructs: {exc}"
                ) from exc
        finally:
            conn.close()
        scores_by_topic = {}
        for ka_topic_id, construct_id, mark in topic_constructs:
            scores_by_topic.setdefault(int(ka_topic_id), []).append(
                (int(construct_id), float(mark))
            )
        return constructs, scores_by_topic

    def _resolve_ontologies(self, values):
        queryset = Ontology.objects.all().order_by("name")
        if not values:
            return list(queryset)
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

    def _build_vertex_map(self, ontology, vertex_type_names):
        allowed_types = {
            str(value).strip() for value in vertex_type_names if str(value).strip()
        }
        mapping = {}
        for vertex in Vertex.objects.filter(ontology=ontology).select_related("type"):
            type_name = vertex.type.name if vertex.type is not None else ""
            if allowed_types:
                if type_name not in allowed_types:
                    continue
            elif _short_type_name(type_name) == "Competence":
                continue
            metadata = _parse_metadata(vertex.metadata)
            if "legacy_db_id" not in metadata:
                continue
            try:
                legacy_id = int(metadata["legacy_db_id"])
            except (ValueError, TypeError):
                continue
            if legacy_id in mapping:
                raise CommandError(
                    f"В онтологии «{ontology.name}» несколько вершин с "
                    f"legacy_db_id={legacy_id}"
                )
            mapping[legacy_id] = vertex.id
        return mapping

    def _get_or_create_constructs(self, legacy_constructs):
        mapping = {}
        created = 0
        skipped = 0
        for legacy_id, raw_name in legacy_constructs:
            name = (raw_name or "").strip()
            if not name:
                skipped += 1
                continue
            construct, was_created = Construct.objects.get_or_create(name=name)
            mapping[int(legacy_id)] = construct
            if was_created:
                created += 1
        return mapping, created, skipped

    def _import_ontology_scores(
        self,
        ontology,
        constructs_by_legacy_id,
        scores_by_topic,
        *,
        vertex_type_names,
        clear_scores,
        stdout,
    ):
        vertex_map = self._build_vertex_map(ontology, vertex_type_names)
        if not vertex_map:
            stdout.write(
                f"[{ontology.name}] подходящие вершины с legacy_db_id не найдены — пропуск"
            )
            return None, {"vertices": 0, "created": 0, "updated": 0}

        entries = []
        for legacy_topic_id, vertex_id in vertex_map.items():
            for construct_id, mark in scores_by_topic.get(legacy_topic_id, []):
                construct = constructs_by_legacy_id.get(construct_id)
                if construct is None:
                    continue
                if not (0 <= mark <= 100):
                    raise CommandError(
                        f"Некорректная оценка {mark} для темы "
                        f"{legacy_topic_id}, конструкта {construct_id}"
                    )
                entries.append((construct, vertex_id, mark))
        if not entries:
            stdout.write(
                f"[{ontology.name}] оценки для вершин онтологии не найдены — пропуск"
            )
            return None, {"vertices": len(vertex_map), "created": 0, "updated": 0}

        grid, grid_created = RepertoryGrid.objects.get_or_create(
            ontology_id=ontology.id
        )
        if clear_scores:
            ConstructScore.objects.filter(grid=grid).delete()

        existing = {
            (score.construct_id, score.element_id): score
            for score in ConstructScore.objects.filter(grid=grid)
        }
        now = timezone.now()
        to_create = []
        to_update = []
        seen_keys = set()
        for construct, vertex_id, mark in entries:
            key = (construct.pk, vertex_id)
            if key in seen_keys:
                continue
            seen_keys.add(key)
            score = existing.get(key)
            if score is None:
                to_create.append(
                    ConstructScore(
                        grid=grid,
                        construct=construct,
                        element_id=vertex_id,
                        value=mark,
                    )
                )
            elif score.value != mark:
                score.value = mark
                score.updated_at = now
                to_update.append(score)
        if to_create:
            ConstructScore.objects.bulk_create(to_create, batch_size=500)
        if to_update:
            ConstructScore.objects.bulk_update(
                to_update, ["value", "updated_at"], batch_size=500
            )
        changed = bool(to_create or to_update or clear_scores or grid_created)
        if changed:
            grid.results_stale = True
            grid.save(update_fields=["results_stale", "updated_at"])
        stdout.write(
            f"[{ontology.name}] решётка {grid.id}{' (создана)' if grid_created else ''}: "
            f"вершин {len(vertex_map)}, создано оценок {len(to_create)}, "
            f"обновлено {len(to_update)}"
        )
        return grid, {
            "vertices": len(vertex_map),
            "created": len(to_create),
            "updated": len(to_update),
            "grid_id": str(grid.id),
        }

    def handle(self, *args, **options):
        legacy_constructs, scores_by_topic = self._read_legacy(options["db"])
        ontologies = self._resolve_ontologies(options["ontology"])
        vertex_type_names = options["vertex_type_name"]
        stdout = self.stdout

        with transaction.atomic(using="default"):
            constructs_by_legacy_id, created_constructs, skipped_constructs = (
                self._get_or_create_constructs(legacy_constructs)
            )
            if created_constructs:
                RepertoryGrid.objects.all().update(
                    results_stale=True, updated_at=timezone.now()
                )
            if skipped_constructs:
                stdout.write(
                    f"Пропущено конструктов с пустым названием: {skipped_constructs}"
                )
            stdout.write(
                f"Конструкты: всего {len(constructs_by_legacy_id)}, "
                f"создано {created_constructs}"
            )
            for ontology in ontologies:
                self._import_ontology_scores(
                    ontology,
                    constructs_by_legacy_id,
                    scores_by_topic,
                    vertex_type_names=vertex_type_names,
                    clear_scores=options["clear_scores"],
                    stdout=stdout,
                )
        self.stdout.write("Импорт завершён.")
