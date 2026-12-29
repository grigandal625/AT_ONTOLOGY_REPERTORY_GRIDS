import uuid

from django.test import TestCase
from rest_framework.exceptions import ValidationError

from at_ontology.apps.ontology.models import Relationship
from at_ontology.apps.ontology_model.models import OntologyModel
from at_ontology_structure.apps.course_structure import service as structure_service
from at_ontology_repertory_grids.apps.repertory_grids import service
from at_ontology_repertory_grids.apps.repertory_grids.tests.helpers import load_test_models

SECTION = "CourceDiscipline.vertex_types.Section"
TOPIC = "CourceDiscipline.vertex_types.Topic"
HIERARCHY = "CourceDiscipline.relationship_types.Hierarchy"
AGREGATION = "CourceDiscipline.relationship_types.Agregation"


class ModelFamilyRepertoryGridsTest(TestCase):
    databases = {"default", "ontology", "structure"}

    @classmethod
    def setUpTestData(cls):
        cls.model, cls.normative_model = load_test_models()
        cls.child_model = OntologyModel.objects.create(
            name="grids-family-child-model"
        )
        cls.child_model.imports.add(cls.model)

    async def _create_ontology(self, prefix="grids-family"):
        return await structure_service.create_ontology(
            {
                "name": f"{prefix}-{uuid.uuid4().hex[:8]}",
                "ontology_model_id": str(self.child_model.id),
                "is_public": True,
            },
            user_id=None,
        )

    async def _create_element(self, ontology_id, type_code, label, parent_id=None):
        return await structure_service.create_element(
            ontology_id,
            {
                "type": type_code,
                "label": label,
                "parent_id": parent_id,
            },
            user_id=1,
        )

    async def test_validation_and_selectable_types_use_family(self):
        assert await service.validate_vertex_type_names(
            [SECTION, TOPIC], self.child_model.name
        ) == [SECTION, TOPIC]
        assert await service.validate_hierarchy_relationship_type_name(
            HIERARCHY, self.child_model.name
        ) == HIERARCHY
        with self.assertRaises(ValidationError):
            await service.validate_vertex_type_names(
                ["unknown.vertex-type"], self.child_model.name
            )
        with self.assertRaises(ValidationError):
            await service.validate_hierarchy_relationship_type_name(
                "unknown.relationship-type", self.child_model.name
            )

        selectable = await service.list_selectable_relationship_types(
            self.child_model.id
        )
        names = {item["name"] for item in selectable}
        assert HIERARCHY in names
        assert AGREGATION in names

    async def test_settings_scope_and_ontology_list_use_family(self):
        ontology = await self._create_ontology()
        section = await self._create_element(ontology["id"], "section", "Section")
        topic = await self._create_element(
            ontology["id"], "topic", "Topic", parent_id=section["id"]
        )
        settings = await service.create_model_setting(
            {
                "ontology_model_name": self.child_model.name,
                "vertex_type_names": [SECTION, TOPIC],
                "hierarchy_relationship_type_name": HIERARCHY,
                "intervals": [
                    {"min": 0, "max": 100, "relationship_type_name": HIERARCHY}
                ],
            }
        )
        assert settings["vertex_type_names"] == [SECTION, TOPIC]

        ontology_obj = await service.get_ontology_or_404(ontology["id"])
        model, effective = await service.get_required_model_settings(ontology_obj)
        assert model.id == self.child_model.id
        assert effective.vertex_type_names == [SECTION, TOPIC]

        scope = await service.get_scope_context(ontology["id"], user_id=None)
        assert {item["id"] for item in scope.candidates} == {
            section["id"],
            topic["id"],
        }

        listed = await service.list_ontologies_data(
            user_id=None, model_names=[self.model.name]
        )
        assert ontology["id"] in {item["id"] for item in listed["public"]}
        for item in listed["public"]:
            if item["id"] == ontology["id"]:
                assert item["elements_count"] == 2

    async def test_generation_uses_relationship_type_from_imported_model(self):
        ontology = await self._create_ontology("grids-family-gen")
        first = await self._create_element(ontology["id"], "topic", "Topic 1")
        second = await self._create_element(ontology["id"], "topic", "Topic 2")
        await service.create_model_setting(
            {
                "ontology_model_name": self.child_model.name,
                "vertex_type_names": [TOPIC],
                "hierarchy_relationship_type_name": None,
                "intervals": [
                    {"min": 0, "max": 100, "relationship_type_name": HIERARCHY}
                ],
            }
        )
        grid = await service.create_grid(ontology["id"], {}, user_id=None)
        construct = await service.create_construct(
            {"name": f"grids-family-{uuid.uuid4().hex[:8]}"}
        )
        await service.save_scores(
            ontology["id"],
            grid["id"],
            {
                "scores": [
                    {
                        "construct_id": construct["id"],
                        "element_id": first["id"],
                        "value": 0,
                    },
                    {
                        "construct_id": construct["id"],
                        "element_id": second["id"],
                        "value": 100,
                    },
                ]
            },
            user_id=None,
        )
        result = await service.generate_grid_links(
            ontology["id"], grid["id"], user_id=None
        )
        assert result["links_count"] == 1
        relationship = await Relationship.objects.aget(
            pk=result["links"][0]["ontology_relationship_id"]
        )
        hierarchy_type = await service.RelationshipType.objects.aget(
            ontology_model=self.model, name=HIERARCHY
        )
        assert relationship.type_id == hierarchy_type.id
