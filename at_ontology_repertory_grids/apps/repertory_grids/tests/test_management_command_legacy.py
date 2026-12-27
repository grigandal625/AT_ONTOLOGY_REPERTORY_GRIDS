import os
import sqlite3
import tempfile

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from io import StringIO

from at_ontology.apps.ontology.models import Vertex
from at_ontology.apps.ontology_model.models import VertexType
from at_ontology_repertory_grids.apps.repertory_grids.models import Construct
from at_ontology_repertory_grids.apps.repertory_grids.models import ConstructScore
from at_ontology_repertory_grids.apps.repertory_grids.models import RepertoryGrid
from at_ontology_repertory_grids.apps.repertory_grids.tests.helpers import (
    DEFAULT_COURSE_VERTEX_TYPE_NAMES,
)
from at_ontology_repertory_grids.apps.repertory_grids.tests.helpers import (
    create_test_ontology,
)
from at_ontology_repertory_grids.apps.repertory_grids.tests.helpers import (
    load_test_models,
)


class LegacyConstructsCommandTest(TestCase):
    databases = {"default", "ontology", "structure"}

    @classmethod
    def setUpTestData(cls):
        cls.model, _ = load_test_models()

    def setUp(self):
        self.ontology = create_test_ontology("LegacyCourse")
        self.ontology_id = self.ontology["id"]
        self.topic_type = VertexType.objects.get(
            ontology_model=self.model,
            name=DEFAULT_COURSE_VERTEX_TYPE_NAMES[2],
        )
        self.competence_type = VertexType.objects.get(
            ontology_model=self.model,
            name="CourceDiscipline.vertex_types.Competence",
        )
        self.v1 = Vertex.objects.create(
            ontology_id=self.ontology_id,
            name="legacy_v1",
            label="Legacy V1",
            type=self.topic_type,
            metadata={"legacy_db_id": 10, "parent_id": None},
        )
        self.v2 = Vertex.objects.create(
            ontology_id=self.ontology_id,
            name="legacy_v2",
            label="Legacy V2",
            type=self.topic_type,
            metadata={"legacy_db_id": 20, "parent_id": None},
        )
        # Competence with the same legacy_db_id must not receive topic scores.
        self.competence = Vertex.objects.create(
            ontology_id=self.ontology_id,
            name="legacy_competence",
            label="Legacy competence",
            type=self.competence_type,
            metadata={"legacy_db_id": 10},
        )
        fd, self.db_path = tempfile.mkstemp(suffix=".sqlite3")
        os.close(fd)
        self._write_legacy_db(
            [
                (1, "История"),
                (2, "Методы"),
                (3, ""),
            ],
            [
                (10, 1, 30),
                (10, 2, 60),
                (20, 1, 70),
                (20, 2, 20),
                (30, 1, 50),
                (10, 3, 99),
            ],
        )

    def tearDown(self):
        if self.db_path and os.path.exists(self.db_path):
            os.remove(self.db_path)

    def _write_legacy_db(self, constructs, topic_constructs):
        conn = sqlite3.connect(self.db_path)
        try:
            cursor = conn.cursor()
            cursor.execute("DROP TABLE IF EXISTS constructs")
            cursor.execute("DROP TABLE IF EXISTS topic_constructs")
            cursor.execute(
                "CREATE TABLE constructs (id INTEGER PRIMARY KEY, name TEXT NOT NULL)"
            )
            cursor.execute(
                "CREATE TABLE topic_constructs ("
                "ka_topic_id INTEGER, construct_id INTEGER, mark INTEGER NOT NULL)"
            )
            cursor.executemany(
                "INSERT INTO constructs (id, name) VALUES (?, ?)", constructs
            )
            cursor.executemany(
                "INSERT INTO topic_constructs "
                "(ka_topic_id, construct_id, mark) VALUES (?, ?, ?)",
                topic_constructs,
            )
            conn.commit()
        finally:
            conn.close()

    def _run(self, **extra):
        stdout = StringIO()
        options = {
            "db": self.db_path,
            "ontology": [self.ontology_id],
            "stdout": stdout,
        }
        options.update(extra)
        call_command("load_constructs_from_legacy_db", **options)
        return stdout.getvalue()

    def test_imports_constructs_scores_idempotently_and_skips_blank(self):
        output = self._run()
        assert "создано 2" in output
        assert "Пропущено конструктов с пустым названием: 1" in output
        names = set(Construct.objects.values_list("name", flat=True))
        assert names == {"История", "Методы"}
        grid = RepertoryGrid.objects.get(ontology_id=self.ontology_id)
        assert grid.results_stale is True
        scores = {
            (score.construct.name, str(score.element_id)): score.value
            for score in ConstructScore.objects.filter(grid=grid)
        }
        assert scores == {
            ("История", str(self.v1.id)): 30.0,
            ("Методы", str(self.v1.id)): 60.0,
            ("История", str(self.v2.id)): 70.0,
            ("Методы", str(self.v2.id)): 20.0,
        }
        assert ConstructScore.objects.filter(element_id=self.competence.id).count() == 0

        # Second run creates no duplicates and updates changed marks in place.
        self._write_legacy_db(
            [(1, "История"), (2, "Методы"), (3, "")],
            [(10, 1, 45), (10, 2, 60), (20, 1, 70), (20, 2, 20)],
        )
        output = self._run()
        assert "создано оценок 0" in output
        assert "создано оценок 0, обновлено 1" in output
        assert Construct.objects.count() == 2
        assert ConstructScore.objects.filter(grid=grid).count() == 4
        score = ConstructScore.objects.get(
            grid=grid, construct__name="История", element_id=self.v1.id
        )
        assert score.value == 45.0

    def test_clear_scores_replaces_existing_scores(self):
        self._run()
        grid = RepertoryGrid.objects.get(ontology_id=self.ontology_id)
        ConstructScore.objects.filter(
            grid=grid,
            construct=Construct.objects.get(name="История"),
            element_id=self.v1.id,
        ).update(value=5)
        output = self._run(clear_scores=True)
        assert "создано оценок 4, обновлено 0" in output
        assert ConstructScore.objects.filter(grid=grid).count() == 4
        grid.refresh_from_db()
        assert grid.results_stale is True

    def test_unknown_ontology(self):
        with self.assertRaises(CommandError):
            self._run(ontology=["missing-ontology"])
        assert Construct.objects.count() == 0
