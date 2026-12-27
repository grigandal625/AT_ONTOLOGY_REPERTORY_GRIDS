import json
import os
import tempfile

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from io import StringIO

from at_ontology.apps.ontology.models import Relationship
from at_ontology.apps.ontology.models import Vertex
from at_ontology.apps.ontology_model.models import VertexType
from at_ontology_repertory_grids.apps.repertory_grids.models import Construct
from at_ontology_repertory_grids.apps.repertory_grids.models import ConstructScore
from at_ontology_repertory_grids.apps.repertory_grids.models import GeneratedGridLink
from at_ontology_repertory_grids.apps.repertory_grids.models import RepertoryGrid
from at_ontology_repertory_grids.apps.repertory_grids.models import (
    RepertoryGridModelSettings,
)
from at_ontology_repertory_grids.apps.repertory_grids.tests.helpers import (
    DEFAULT_COURSE_VERTEX_TYPE_NAMES,
)
from at_ontology_repertory_grids.apps.repertory_grids.tests.helpers import (
    create_test_model_settings,
)
from at_ontology_repertory_grids.apps.repertory_grids.tests.helpers import (
    create_test_ontology,
)
from at_ontology_repertory_grids.apps.repertory_grids.tests.helpers import (
    load_test_models,
)

def typed_intervals():
    return [
        {
            "min": 0,
            "max": 30,
            "relationship_type_name": "CourceDiscipline.relationship_types.Agregation",
        },
        {
            "min": 30,
            "max": 45,
            "relationship_type_name": "CourceDiscipline.relationship_types.Association",
        },
        {
            "min": 45,
            "max": 100,
            "relationship_type_name": "CourceDiscipline.relationship_types.Weak",
        },
    ]


class GenerateGridLinksCommandTest(TestCase):
    databases = {"default", "ontology", "structure"}

    @classmethod
    def setUpTestData(cls):
        cls.model, cls.normative_model = load_test_models()

    def setUp(self):
        self.ontology = create_test_ontology("GenerateCourse")
        self.ontology_id = self.ontology["id"]
        self.topic_type = VertexType.objects.get(
            ontology_model=self.model,
            name=DEFAULT_COURSE_VERTEX_TYPE_NAMES[2],
        )
        self.v1 = Vertex.objects.create(
            ontology_id=self.ontology_id,
            name="gen_v1",
            label="Gen V1",
            type=self.topic_type,
            metadata={"legacy_db_id": 10, "parent_id": None},
        )
        self.v2 = Vertex.objects.create(
            ontology_id=self.ontology_id,
            name="gen_v2",
            label="Gen V2",
            type=self.topic_type,
            metadata={"legacy_db_id": 20, "parent_id": None},
        )
        self.grid = RepertoryGrid.objects.create(ontology_id=self.ontology_id)
        self.k1 = Construct.objects.create(name="K1")
        self.k2 = Construct.objects.create(name="K2")
        for construct, first, second in (
            (self.k1, 30, 70),
            (self.k2, 60, 20),
        ):
            ConstructScore.objects.create(
                grid=self.grid,
                construct=construct,
                element_id=self.v1.id,
                value=first,
            )
            ConstructScore.objects.create(
                grid=self.grid,
                construct=construct,
                element_id=self.v2.id,
                value=second,
            )
        self.temp_files = []

    def tearDown(self):
        for path in self.temp_files:
            if os.path.exists(path):
                os.remove(path)

    def _write_json(self, data):
        fd, path = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        with open(path, "w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False)
        self.temp_files.append(path)
        return path

    def _run(self, **extra):
        stdout = StringIO()
        stderr = StringIO()
        options = {
            "ontology": [self.ontology_id],
            "stdout": stdout,
            "stderr": stderr,
        }
        options.update(extra)
        call_command("generate_grid_links", **options)
        return stdout.getvalue(), stderr.getvalue()

    def test_settings_files_create_missing_and_override_existing(self):
        create_test_model_settings(
            self.model.name,
            intervals=[
                {
                    "min": 0,
                    "max": 100,
                    "relationship_type_name": "CourceDiscipline.relationship_types.Weak",
                }
            ],
        )
        course_settings_path = self._write_json(
            {
                "ontology_model_name": self.model.name,
                "vertex_type_names": DEFAULT_COURSE_VERTEX_TYPE_NAMES,
                "hierarchy_relationship_type_name": None,
                "intervals": typed_intervals(),
            }
        )
        normative_type_name = VertexType.objects.get(
            ontology_model=self.normative_model,
            name="ATOntology.vertex_types.Root",
        ).name
        normative_settings_path = self._write_json(
            [
                {
                    "ontology_model_name": self.normative_model.name,
                    "vertex_type_names": [normative_type_name],
                    "hierarchy_relationship_type_name": None,
                    "intervals": [
                        {
                            "min": 0,
                            "max": 100,
                            "relationship_type_name": "ATOntology.relationship_types.Root",
                        }
                    ],
                }
            ]
        )
        output, _ = self._run(
            settings_json=[course_settings_path, normative_settings_path]
        )
        assert "Настройки модели" in output
        assert "обновлены" in output
        assert "созданы" in output
        assert RepertoryGridModelSettings.objects.count() == 2
        course_settings = RepertoryGridModelSettings.objects.get(
            ontology_model_name=self.model.name
        )
        assert course_settings.intervals == typed_intervals()
        assert RepertoryGridModelSettings.objects.filter(
            ontology_model_name=self.normative_model.name
        ).exists()
        assert "связи рассчитаны: 1" in output
        self.grid.refresh_from_db()
        assert self.grid.results_stale is False
        assert self.grid.generated_at is not None
        link = GeneratedGridLink.objects.get(grid=self.grid)
        assert link.relationship_type_name == (
            "CourceDiscipline.relationship_types.Association"
        )
        assert {str(link.source_element_id), str(link.target_element_id)} == {
            str(self.v1.id),
            str(self.v2.id),
        }
        assert Relationship.objects.filter(
            ontology_id=self.ontology_id, name__startswith="amrr_link_"
        ).count() == 1

    def test_missing_settings_reports_error(self):
        with self.assertRaises(CommandError) as exc:
            self._run()
        assert "Не удалось рассчитать связи" in str(exc.exception)
        assert GeneratedGridLink.objects.filter(grid=self.grid).count() == 0

    def test_confirm_missing_and_default_score(self):
        create_test_model_settings(self.model.name)
        ConstructScore.objects.filter(
            grid=self.grid, construct=self.k2, element_id=self.v2.id
        ).delete()
        with self.assertRaises(CommandError):
            self._run()
        output, _ = self._run(confirm_missing=True, default_score=25)
        assert "заполнено пропусков 1" in output
        score = ConstructScore.objects.get(
            grid=self.grid, construct=self.k2, element_id=self.v2.id
        )
        assert score.value == 25.0
