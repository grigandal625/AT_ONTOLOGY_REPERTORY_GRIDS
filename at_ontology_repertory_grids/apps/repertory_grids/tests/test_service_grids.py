from django.test import TestCase
from rest_framework.exceptions import NotAuthenticated
from rest_framework.exceptions import NotFound
from rest_framework.exceptions import ValidationError

from at_ontology.apps.ontology.models import Ontology
from at_ontology_repertory_grids.apps.repertory_grids import service
from at_ontology_repertory_grids.apps.repertory_grids.models import Construct
from at_ontology_repertory_grids.apps.repertory_grids.models import ConstructScore
from at_ontology_repertory_grids.apps.repertory_grids.tests.helpers import (
    create_test_element,
)
from at_ontology_repertory_grids.apps.repertory_grids.tests.helpers import (
    create_test_ontology,
)
from at_ontology_repertory_grids.apps.repertory_grids.tests.helpers import (
    load_test_models,
)
from at_ontology_structure.apps.course_structure import service as structure_service
from at_ontology_structure.apps.course_structure.exceptions import Conflict


class GridServiceTest(TestCase):
    databases = {"default", "ontology", "structure"}

    @classmethod
    def setUpTestData(cls):
        cls.model, cls.normative_model = load_test_models()

    def setUp(self):
        self.ontology = create_test_ontology("GridCourse")
        self.ontology_id = self.ontology["id"]
        self.root = create_test_element(
            self.ontology_id, "section", "Section", name="section_root"
        )
        self.sub1 = create_test_element(
            self.ontology_id,
            "subsection",
            "Sub1",
            parent_id=self.root["id"],
            name="sub1",
        )
        self.t1 = create_test_element(
            self.ontology_id, "topic", "T1", parent_id=self.sub1["id"], name="t1"
        )
        self.t2 = create_test_element(
            self.ontology_id, "topic", "T2", parent_id=self.sub1["id"], name="t2"
        )
        self.sub2 = create_test_element(
            self.ontology_id,
            "subsection",
            "Sub2",
            parent_id=self.root["id"],
            name="sub2",
        )
        self.t3 = create_test_element(
            self.ontology_id, "topic", "T3", parent_id=self.sub2["id"], name="t3"
        )
        self.t4 = create_test_element(
            self.ontology_id, "topic", "T4", parent_id=self.sub2["id"], name="t4"
        )

    async def test_full_ontology_context_candidates(self):
        context = await service.get_scope_context(self.ontology_id, user_id=None)
        candidate_ids = [item["id"] for item in context.candidates]
        assert candidate_ids == [
            self.root["id"],
            self.sub1["id"],
            self.t1["id"],
            self.t2["id"],
            self.sub2["id"],
            self.t3["id"],
            self.t4["id"],
        ]
        assert context.ancestor_ids[self.root["id"]] == set()
        assert set(context.ancestor_ids[self.t1["id"]]) == {
            self.root["id"],
            self.sub1["id"],
        }

    def test_extract_full_scope_data_cycle_safe(self):
        def node(node_id, children=None, type_code="topic"):
            return {
                "id": node_id,
                "name": node_id,
                "label": node_id,
                "type": type_code,
                "type_label": type_code,
                "parent_id": None,
                "children": children or [],
            }

        t1 = node("t1")
        cyclic_child = node("s", [t1])
        cyclic_child["children"].append(cyclic_child)
        tree = [node("root", [cyclic_child], "section")]
        candidates, ancestors = service.extract_full_scope_data(tree)
        assert [item["id"] for item in candidates] == ["root", "s", "t1"]
        assert ancestors["root"] == set()
        assert ancestors["t1"] == {"root", "s"}

    async def test_grid_crud_and_validation(self):
        created = await service.create_grid(self.ontology_id, {}, user_id=None)
        assert created["ontology_id"] == self.ontology_id
        assert "scope_element_id" not in created
        assert "scope_element" not in created
        assert [item["id"] for item in created["elements"]] == [
            self.root["id"],
            self.sub1["id"],
            self.t1["id"],
            self.t2["id"],
            self.sub2["id"],
            self.t3["id"],
            self.t4["id"],
        ]
        assert created["constructs"] == []
        assert created["scores"] == []
        assert created["links"] == []
        assert created["generated_at"] is None
        assert created["results_stale"] is False
        listed = await service.list_grids(self.ontology_id, user_id=None)
        assert [item["id"] for item in listed] == [created["id"]]
        assert "scope_element_id" not in listed[0]
        fetched = await service.get_grid(
            self.ontology_id, created["id"], user_id=None
        )
        assert fetched["id"] == created["id"]
        with self.assertRaises(Conflict):
            await service.create_grid(self.ontology_id, {}, user_id=None)
        with self.assertRaises(NotFound):
            await service.get_grid(
                self.ontology_id, "00000000-0000-0000-0000-000000000000", user_id=None
            )

    async def test_incompatible_model_conflict(self):
        ontology = await Ontology.objects.acreate(
            name="Incompatible", label="Incompatible", description="", user_id=None
        )
        await ontology.imports.aadd(self.normative_model)
        with self.assertRaises(Conflict):
            await service.get_scope_context(str(ontology.id), user_id=None)

    async def test_constructs_crud_validation_and_stale_flag(self):
        grid = await service.create_grid(self.ontology_id, {}, user_id=None)
        construct = await service.create_construct(
            {"name": " Методы ", "description": "Описание"}
        )
        assert construct["name"] == "Методы"
        assert construct["weight"] == 1.0
        assert construct["description"] == "Описание"
        assert (await service.list_constructs()) == [construct]
        assert (await service.get_grid(self.ontology_id, grid["id"], user_id=None))[
            "results_stale"
        ] is True
        with self.assertRaises(ValidationError):
            await service.create_construct({"name": "   "})
        with self.assertRaises(ValidationError):
            await service.create_construct({"name": "Other", "weight": 0})
        with self.assertRaises(ValidationError):
            await service.create_construct({"name": "Other", "weight": True})
        with self.assertRaises(Conflict):
            await service.create_construct({"name": "Методы"})
        updated = await service.update_construct(
            construct["id"],
            {"name": "Методы и модели", "weight": 2.5, "description": "new"},
        )
        assert updated["name"] == "Методы и модели"
        assert updated["weight"] == 2.5
        assert updated["description"] == "new"
        construct_obj = await Construct.objects.aget(pk=construct["id"])
        assert construct_obj.weight == 2.5
        await service.delete_construct(construct["id"])
        assert await Construct.objects.acount() == 0

    async def test_scores_bulk_upsert_validation_and_delete(self):
        grid = await service.create_grid(self.ontology_id, {}, user_id=None)
        c1 = await service.create_construct({"name": "K1"})
        c2 = await service.create_construct({"name": "K2"})
        saved = await service.save_scores(
            self.ontology_id,
            grid["id"],
            {
                "scores": [
                    {
                        "construct_id": c1["id"],
                        "element_id": self.t1["id"],
                        "value": 50,
                    },
                    {
                        "construct_id": c2["id"],
                        "element_id": self.t2["id"],
                        "value": 100,
                    },
                ]
            },
            user_id=None,
        )
        assert len(saved) == 2
        assert {item["value"] for item in saved} == {50.0, 100.0}
        updated = await service.save_scores(
            self.ontology_id,
            grid["id"],
            {
                "scores": [
                    {
                        "construct_id": c1["id"],
                        "element_id": self.t1["id"],
                        "value": 75,
                    }
                ]
            },
            user_id=None,
        )
        assert updated[0]["value"] == 75.0
        assert await ConstructScore.objects.acount() == 2
        invalid_batches = [
            {
                "scores": [
                    {
                        "construct_id": c1["id"],
                        "element_id": self.t1["id"],
                        "value": 10,
                    },
                    {
                        "construct_id": c2["id"],
                        "element_id": self.t1["id"],
                        "value": 101,
                    },
                ]
            },
            {
                "scores": [
                    {
                        "construct_id": c1["id"],
                        "element_id": "00000000-0000-0000-0000-000000000099",
                        "value": 10,
                    }
                ]
            },
            {
                "scores": [
                    {
                        "construct_id": c1["id"],
                        "element_id": self.t1["id"],
                        "value": True,
                    }
                ]
            },
        ]
        before = await ConstructScore.objects.filter(
            construct_id=c1["id"], element_id=self.t1["id"]
        ).aget()
        for payload in invalid_batches:
            with self.assertRaises(ValidationError):
                await service.save_scores(
                    self.ontology_id, grid["id"], payload, user_id=None
                )
        after = await ConstructScore.objects.filter(
            construct_id=c1["id"], element_id=self.t1["id"]
        ).aget()
        assert after.value == before.value == 75.0
        assert await ConstructScore.objects.acount() == 2
        score_id = saved[0]["id"]
        await service.delete_score(
            self.ontology_id, grid["id"], score_id, user_id=None
        )
        assert await ConstructScore.objects.acount() == 1
        with self.assertRaises(NotFound):
            await service.delete_score(
                self.ontology_id, grid["id"], score_id, user_id=None
            )

    async def test_personal_ontology_access_boundary(self):
        personal = await structure_service.create_ontology(
            {
                "name": "PersonalGrid",
                "ontology_model_id": str(self.model.id),
                "is_public": False,
            },
            user_id=42,
        )
        section = await structure_service.create_element(
            personal["id"], {"type": "section", "label": "S"}, user_id=42
        )
        topic = await structure_service.create_element(
            personal["id"],
            {"type": "topic", "label": "T", "parent_id": section["id"]},
            user_id=42,
        )
        with self.assertRaises(NotFound):
            await service.get_scope_context(personal["id"], user_id=None)
        with self.assertRaises(NotFound):
            await service.get_scope_context(personal["id"], user_id=7)
        with self.assertRaises(NotAuthenticated):
            await service.create_grid(personal["id"], {}, user_id=None)
        with self.assertRaises(NotFound):
            await service.create_grid(personal["id"], {}, user_id=7)
        grid = await service.create_grid(personal["id"], {}, user_id=42)
        assert [item["id"] for item in grid["elements"]] == [
            section["id"],
            topic["id"],
        ]
        assert [grid["id"]] == [
            item["id"] for item in await service.list_grids(personal["id"], user_id=42)
        ]
        with self.assertRaises(NotFound):
            await service.list_grids(personal["id"], user_id=None)
        with self.assertRaises(NotFound):
            await service.list_grids(personal["id"], user_id=7)
