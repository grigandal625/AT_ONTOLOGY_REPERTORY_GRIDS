import uuid

from django.db import IntegrityError
from django.db import transaction
from django.test import TestCase

from at_ontology_repertory_grids.apps.repertory_grids.enums import DEFAULT_INTERVALS
from at_ontology_repertory_grids.apps.repertory_grids.enums import (
    RELATION_ROLE_AGREGATION,
)
from at_ontology_repertory_grids.apps.repertory_grids.enums import (
    RELATION_ROLE_ASSOCIATION,
)
from at_ontology_repertory_grids.apps.repertory_grids.enums import RELATION_ROLE_WEAK
from at_ontology_repertory_grids.apps.repertory_grids.models import Construct
from at_ontology_repertory_grids.apps.repertory_grids.models import ConstructScore
from at_ontology_repertory_grids.apps.repertory_grids.models import GeneratedGridLink
from at_ontology_repertory_grids.apps.repertory_grids.models import RepertoryGrid
from at_ontology_repertory_grids.apps.repertory_grids.models import (
    RepertoryGridModelSettings,
)
from at_ontology_repertory_grids.apps.repertory_grids.models import default_intervals


class ModelsTest(TestCase):
    databases = {"default"}

    def setUp(self):
        self.ontology_id = uuid.uuid4()
        self.grid = RepertoryGrid.objects.create(ontology_id=self.ontology_id)

    def test_defaults_and_intervals_copy(self):
        construct = Construct.objects.create(name="Методы")
        link = GeneratedGridLink.objects.create(
            grid=self.grid,
            source_element_id=uuid.uuid4(),
            target_element_id=uuid.uuid4(),
            relation_role=RELATION_ROLE_AGREGATION,
            relationship_type_name="CourceDiscipline.relationship_types.Agregation",
            distance_percent=12.5,
            ontology_relationship_id=uuid.uuid4(),
        )
        settings = RepertoryGridModelSettings.objects.create(
            ontology_model_name="model-1"
        )
        assert construct.weight == 1.0
        assert construct.description == ""
        assert self.grid.results_stale is False
        assert self.grid.generated_at is None
        assert link.direction_uncertain is False
        assert settings.intervals == DEFAULT_INTERVALS
        assert settings.vertex_type_names == []
        assert settings.hierarchy_relationship_type_name is None
        first = default_intervals()
        first[0]["max"] = 999
        assert default_intervals()[0]["max"] == 30.0
        assert {rule["relationship_role"] for rule in DEFAULT_INTERVALS} == {
            RELATION_ROLE_AGREGATION,
            RELATION_ROLE_ASSOCIATION,
            RELATION_ROLE_WEAK,
        }

    def test_unique_grid_per_ontology(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                RepertoryGrid.objects.create(ontology_id=self.ontology_id)

    def test_unique_construct_name_global(self):
        Construct.objects.create(name="Методы")
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Construct.objects.create(name="Методы")

    def test_unique_score_per_grid_construct_element(self):
        construct = Construct.objects.create(name="Методы")
        element_id = uuid.uuid4()
        ConstructScore.objects.create(
            grid=self.grid, construct=construct, element_id=element_id, value=50
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ConstructScore.objects.create(
                    grid=self.grid,
                    construct=construct,
                    element_id=element_id,
                    value=60,
                )
        other_grid = RepertoryGrid.objects.create(
            ontology_id=uuid.uuid4()
        )
        ConstructScore.objects.create(
            grid=other_grid, construct=construct, element_id=element_id, value=60
        )

    def test_unique_generated_link_pair(self):
        source_id = uuid.uuid4()
        target_id = uuid.uuid4()
        data = dict(
            grid=self.grid,
            source_element_id=source_id,
            target_element_id=target_id,
            relation_role=RELATION_ROLE_ASSOCIATION,
            relationship_type_name="C.relationship_types.Association",
            distance_percent=40.0,
            ontology_relationship_id=uuid.uuid4(),
        )
        GeneratedGridLink.objects.create(**data)
        data["ontology_relationship_id"] = uuid.uuid4()
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                GeneratedGridLink.objects.create(**data)

    def test_unique_model_settings_name(self):
        RepertoryGridModelSettings.objects.create(ontology_model_name="model-1")
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                RepertoryGridModelSettings.objects.create(ontology_model_name="model-1")

    def test_grid_cascade_deletes_scores_and_links_but_keeps_constructs(self):
        construct = Construct.objects.create(name="Методы")
        ConstructScore.objects.create(
            grid=self.grid,
            construct=construct,
            element_id=uuid.uuid4(),
            value=10,
        )
        GeneratedGridLink.objects.create(
            grid=self.grid,
            source_element_id=uuid.uuid4(),
            target_element_id=uuid.uuid4(),
            relation_role=RELATION_ROLE_WEAK,
            relationship_type_name="C.relationship_types.Weak",
            distance_percent=70.0,
            ontology_relationship_id=uuid.uuid4(),
        )
        self.grid.delete()
        assert ConstructScore.objects.count() == 0
        assert GeneratedGridLink.objects.count() == 0
        assert Construct.objects.count() == 1
