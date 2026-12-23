from django.test import TestCase
from rest_framework.exceptions import NotFound
from rest_framework.exceptions import ValidationError

from at_ontology_repertory_grids.apps.repertory_grids import service
from at_ontology_repertory_grids.apps.repertory_grids.models import Construct
from at_ontology_repertory_grids.apps.repertory_grids.models import ConstructScore
from at_ontology_repertory_grids.apps.repertory_grids.tests.helpers import (
    DEFAULT_HIERARCHY_TYPE_NAME,
)
from at_ontology_repertory_grids.apps.repertory_grids.tests.helpers import (
    create_test_element,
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
from at_ontology_structure.apps.course_structure.exceptions import Conflict


class ConstructsServiceTest(TestCase):
    databases = {"default", "ontology", "structure"}

    @classmethod
    def setUpTestData(cls):
        cls.model, _ = load_test_models()

    def setUp(self):
        self.ontology = create_test_ontology("ConstructsCourse")
        self.ontology_id = self.ontology["id"]
        self.root = create_test_element(
            self.ontology_id, "section", "Section", name="c_root"
        )
        self.sub = create_test_element(
            self.ontology_id,
            "subsection",
            "Sub",
            parent_id=self.root["id"],
            name="c_sub",
        )
        self.t1 = create_test_element(
            self.ontology_id, "topic", "T1", parent_id=self.sub["id"], name="c_t1"
        )
        self.t2 = create_test_element(
            self.ontology_id, "topic", "T2", parent_id=self.sub["id"], name="c_t2"
        )
        create_test_model_settings(
            self.model.name,
            hierarchy_relationship_type_name=DEFAULT_HIERARCHY_TYPE_NAME,
        )

    async def test_global_construct_crud_validation_and_stale(self):
        grid = await service.create_grid(self.ontology_id, {}, user_id=None)
        assert (await service.get_grid(self.ontology_id, grid["id"], None))[
            "results_stale"
        ] is False
        created = await service.create_construct(
            {"name": " Методы ", "description": "Описание"}
        )
        assert created["name"] == "Методы"
        assert created["weight"] == 1.0
        assert created["description"] == "Описание"
        assert await service.list_constructs() == [created]
        assert (await service.get_grid(self.ontology_id, grid["id"], None))[
            "results_stale"
        ] is True
        assert (await service.get_construct(created["id"]))["id"] == created["id"]
        with self.assertRaises(ValidationError):
            await service.create_construct({"name": "   "})
        with self.assertRaises(ValidationError):
            await service.create_construct({"name": "Other", "weight": 0})
        with self.assertRaises(ValidationError):
            await service.create_construct({"name": "Other", "weight": True})
        with self.assertRaises(Conflict):
            await service.create_construct({"name": "Методы"})
        updated = await service.update_construct(
            created["id"],
            {"name": "Методы и модели", "weight": 2.5, "description": "new"},
        )
        assert updated["name"] == "Методы и модели"
        assert updated["weight"] == 2.5
        assert updated["description"] == "new"
        detail = await service.get_grid(self.ontology_id, grid["id"], None)
        assert [item["id"] for item in detail["constructs"]] == [created["id"]]
        await service.delete_construct(created["id"])
        assert await Construct.objects.acount() == 0
        with self.assertRaises(NotFound):
            await service.get_construct(created["id"])

    async def test_construct_delete_cascades_scores_across_grids(self):
        grid = await service.create_grid(self.ontology_id, {}, user_id=None)
        construct = await service.create_construct({"name": "K1"})
        await service.save_scores(
            self.ontology_id,
            grid["id"],
            {
                "scores": [
                    {
                        "construct_id": construct["id"],
                        "element_id": self.t1["id"],
                        "value": 50,
                    }
                ]
            },
            user_id=None,
        )
        assert await ConstructScore.objects.filter(grid_id=grid["id"]).acount() == 1
        await service.delete_construct(construct["id"])
        assert await ConstructScore.objects.acount() == 0
        detail = await service.get_grid(self.ontology_id, grid["id"], None)
        assert detail["constructs"] == []
        assert detail["results_stale"] is True
