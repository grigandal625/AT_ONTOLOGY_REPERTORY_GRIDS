import os
from unittest.mock import patch

from django.test import TestCase
from rest_framework.exceptions import NotFound

from at_ontology_repertory_grids.apps.repertory_grids import service
from at_ontology_repertory_grids.apps.repertory_grids.tests.helpers import (
    load_test_models,
)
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
