import os
from unittest.mock import patch

from django.test import TestCase
from rest_framework.exceptions import NotFound

from at_ontology_repertory_grids.apps.repertory_grids import service
from at_ontology_repertory_grids.apps.repertory_grids.tests.helpers import (
    load_test_models,
)
from at_ontology.apps.ontology.models import Ontology
from at_ontology.apps.ontology_model.models import OntologyModel
from at_ontology_repertory_grids.apps.repertory_grids.models import RepertoryGrid
from at_ontology_structure.apps.course_structure.exceptions import Conflict
from at_ontology_structure.apps.course_structure import service as structure_service


class ReadStructureServiceTest(TestCase):
    databases = {"default", "ontology", "structure"}

    @classmethod
    def setUpTestData(cls):
        cls.model, cls.normative_model = load_test_models()

    async def test_list_models_data_reports_compatibility(self):
        data = {item["name"]: item for item in await service.list_models_data()}
        assert data[self.model.name]["compatible"] is True
        assert data[self.model.name]["errors"] == []
        assert data["normative-types"]["compatible"] is False
        assert data["normative-types"]["errors"]

    async def test_list_ontologies_public_personal_and_default_models(self):
        public = await structure_service.create_ontology(
            {
                "name": "Public",
                "ontology_model_id": str(self.model.id),
                "is_public": True,
            },
            user_id=None,
        )
        personal = await structure_service.create_ontology(
            {
                "name": "Personal",
                "ontology_model_id": str(self.model.id),
                "is_public": False,
            },
            user_id=42,
        )
        result = await service.list_ontologies_data(None, model_names=[self.model.name])
        assert [item["id"] for item in result["public"]] == [public["id"]]
        assert result["personal"] == []
        with_auth = await service.list_ontologies_data(
            42, model_names=[self.model.name]
        )
        assert [item["id"] for item in with_auth["personal"]] == [personal["id"]]
        with patch.dict(
            os.environ,
            {"AT_ONTOLOGY_REPERTORY_GRIDS_DEFAULT_MODELS": self.model.name},
        ):
            default_result = await service.list_ontologies_data(None)
        assert [item["id"] for item in default_result["public"]] == [public["id"]]

    async def test_detail_and_tree_personal_access(self):
        personal = await structure_service.create_ontology(
            {
                "name": "Secret",
                "ontology_model_id": str(self.model.id),
                "is_public": False,
            },
            user_id=42,
        )
        section = await structure_service.create_element(
            personal["id"],
            {"type": "section", "label": "Section"},
            user_id=42,
        )
        with self.assertRaises(NotFound):
            await service.get_ontology_detail(personal["id"], user_id=None)
        with self.assertRaises(NotFound):
            await service.get_ontology_detail(personal["id"], user_id=7)
        assert (await service.get_ontology_detail(personal["id"], user_id=42))[
            "id"
        ] == personal["id"]
        with self.assertRaises(NotFound):
            await service.get_ontology_tree(personal["id"], user_id=None)
        tree = await service.get_ontology_tree(personal["id"], user_id=42)
        assert tree["tree"][0]["id"] == section["id"]

    async def test_model_option_delegation(self):
        vertex_types = await service.list_model_vertex_type_names(self.model.id)
        assert "CourceDiscipline.vertex_types.Section" in vertex_types
        relationship_types = await service.list_model_relationship_type_names(
            self.model.id
        )
        assert (
            "CourceDiscipline.relationship_types.Agregation" in relationship_types
        )
        props = await service.list_model_type_property_names(
            self.model.id, "CourceDiscipline.vertex_types.CourseElement"
        )
        assert "questions" in props

    async def test_list_ontologies_includes_all_models_and_augmented_fields(self):
        course = await structure_service.create_ontology(
            {
                "name": "AugCourse",
                "ontology_model_id": str(self.model.id),
                "is_public": True,
            },
            user_id=None,
        )
        await structure_service.create_element(
            course["id"], {"type": "section", "label": "Section"}, user_id=None
        )
        await structure_service.create_element(
            course["id"], {"type": "topic", "label": "Topic"}, user_id=None
        )
        normative = await Ontology.objects.acreate(
            name="AugNormative", label="AugNormative", description="", user_id=None
        )
        await normative.imports.aadd(self.normative_model)
        result = await service.list_ontologies_data(None)
        by_id = {item["id"]: item for item in result["public"]}
        course_item = by_id[course["id"]]
        assert course_item["ontology_model_name"] == self.model.name
        assert course_item["settings_configured"] is False
        assert course_item["elements_count"] == 2
        normative_item = by_id[str(normative.id)]
        assert normative_item["ontology_model_name"] == "normative-types"
        assert normative_item["settings_configured"] is False
        assert normative_item["elements_count"] == 0
        await service.create_model_setting(
            {
                "ontology_model_name": self.model.name,
                "vertex_type_names": ["CourceDiscipline.vertex_types.Section"],
            }
        )
        result = await service.list_ontologies_data(None)
        by_id = {item["id"]: item for item in result["public"]}
        assert by_id[course["id"]]["settings_configured"] is True
        assert by_id[course["id"]]["elements_count"] == 1
        detail = await service.get_ontology_detail(course["id"], user_id=None)
        assert detail["ontology_model_name"] == self.model.name
        assert detail["settings_configured"] is True
        assert detail["elements_count"] == 1

    async def test_ontology_without_imports_tolerant_read(self):
        orphan = await Ontology.objects.acreate(
            name="Orphan", label="Orphan", description="", user_id=None
        )
        result = await service.list_ontologies_data(None)
        item = {row["id"]: row for row in result["public"]}[str(orphan.id)]
        assert item["ontology_model_name"] is None
        assert item["settings_configured"] is False
        assert item["elements_count"] == 0
        detail = await service.get_ontology_detail(str(orphan.id), user_id=None)
        assert detail["ontology_model_name"] is None
        assert detail["settings_configured"] is False
        assert detail["elements_count"] == 0

    async def test_resolver_prefers_configured_model_and_raises_when_no_imports(
        self,
    ):
        ontology = await Ontology.objects.acreate(
            name="MultiModel", label="Multi", description="", user_id=None
        )
        await ontology.imports.aadd(self.model, self.normative_model)
        selected = await service.find_ontology_model_for_read(ontology)
        assert selected.name == "normative-types"
        await service.create_model_setting(
            {
                "ontology_model_name": self.model.name,
                "vertex_type_names": [
                    "CourceDiscipline.vertex_types.Section"
                ],
            }
        )
        selected = await service.find_ontology_model_for_read(ontology)
        assert selected.name == self.model.name
        orphan = await Ontology.objects.acreate(
            name="NoModel", label="NoModel", description="", user_id=None
        )
        assert await service.find_ontology_model_for_read(orphan) is None
        with self.assertRaises(Conflict):
            await service.resolve_ontology_model(orphan)

    async def test_count_model_grids(self):
        ontology = await structure_service.create_ontology(
            {
                "name": "CountCourse",
                "ontology_model_id": str(self.model.id),
                "is_public": True,
            },
            user_id=None,
        )
        await service.create_model_setting(
            {
                "ontology_model_name": self.model.name,
                "vertex_type_names": [
                    "CourceDiscipline.vertex_types.Section"
                ],
            }
        )
        await RepertoryGrid.objects.acreate(ontology_id=ontology["id"])
        assert await service.count_model_grids(self.model.name) == 1
        assert await service.count_model_grids("normative-types") == 0
