from django.test import TestCase
from rest_framework.exceptions import ValidationError

from at_ontology_repertory_grids.apps.repertory_grids import service
from at_ontology_repertory_grids.apps.repertory_grids.enums import (
    RELATION_ROLE_AGREGATION,
)
from at_ontology_repertory_grids.apps.repertory_grids.enums import (
    RELATION_ROLE_ASSOCIATION,
)
from at_ontology_repertory_grids.apps.repertory_grids.tests.helpers import (
    load_test_models,
)
from at_ontology_structure.apps.course_structure.exceptions import Conflict

AG = "CourceDiscipline.relationship_types.Agregation"
ASSOC = "CourceDiscipline.relationship_types.Association"
WEAK = "CourceDiscipline.relationship_types.Weak"
HIERARCHY = "CourceDiscipline.relationship_types.Hierarchy"
COMPETENCE_TO_ELEMENT = "CourceDiscipline.relationship_types.CompetenceToElement"


def default_typed_intervals():
    return [
        {"min": 0.0, "max": 30.0, "relationship_type_name": AG},
        {"min": 30.0, "max": 45.0, "relationship_type_name": ASSOC},
        {"min": 45.0, "max": 100.0, "relationship_type_name": WEAK},
    ]


def valid_intervals():
    return [
        {"min": 0, "max": 20, "relationship_role": RELATION_ROLE_AGREGATION},
        {"min": 20, "max": 70, "relationship_role": RELATION_ROLE_ASSOCIATION},
        {"min": 70, "max": 100, "relationship_role": "weak"},
    ]


class ModelSettingsServiceTest(TestCase):
    databases = {"default", "ontology", "structure"}

    @classmethod
    def setUpTestData(cls):
        cls.model, _ = load_test_models()

    def test_validate_intervals_accepts_valid_roles_and_gaps(self):
        cleaned = service.validate_intervals(valid_intervals())
        assert cleaned == [
            {
                "min": 0.0,
                "max": 20.0,
                "relationship_role": RELATION_ROLE_AGREGATION,
            },
            {
                "min": 20.0,
                "max": 70.0,
                "relationship_role": RELATION_ROLE_ASSOCIATION,
            },
            {"min": 70.0, "max": 100.0, "relationship_role": "weak"},
        ]
        gapped = service.validate_intervals(
            [{"min": 5, "max": 15, "relationship_type_name": HIERARCHY}]
        )
        assert gapped == [
            {"min": 5.0, "max": 15.0, "relationship_type_name": HIERARCHY}
        ]

    def test_validate_intervals_rejects_invalid_payloads(self):
        invalid_cases = [
            [],
            "bad",
            [{"min": 0, "max": 10, "relationship_role": "unknown"}],
            [{"min": 0, "max": 10, "relationship_type_name": ""}],
            [{"min": 0, "max": 10}],
            [{"min": True, "max": 10, "relationship_role": "weak"}],
            [{"min": 0, "max": float("nan"), "relationship_role": "weak"}],
            [{"min": 0, "max": float("inf"), "relationship_role": "weak"}],
            [{"min": -1, "max": 10, "relationship_role": "weak"}],
            [{"min": 10, "max": 10, "relationship_role": "weak"}],
            [{"min": 10, "max": 110, "relationship_role": "weak"}],
            [
                {"min": 0, "max": 50, "relationship_role": "weak"},
                {"min": 40, "max": 60, "relationship_role": "weak"},
            ],
            [
                {"min": 50, "max": 60, "relationship_role": "weak"},
                {"min": 0, "max": 40, "relationship_role": "weak"},
            ],
        ]
        for intervals in invalid_cases:
            with self.assertRaises(ValidationError) as exc:
                service.validate_intervals(intervals)
            assert "intervals" in exc.exception.detail

    async def test_defaults_and_resolved_type_names(self):
        default = await service.get_default_model_settings()
        assert default["intervals"] == default_typed_intervals()
        effective = await service.get_effective_interval_settings(self.model.name)
        assert effective == default_typed_intervals()
        names = await service.resolve_relationship_type_names(self.model.name)
        assert names == {
            RELATION_ROLE_AGREGATION: AG,
            RELATION_ROLE_ASSOCIATION: ASSOC,
            "weak": WEAK,
        }
        resolved_defaults = await service.get_default_model_settings(
            self.model.name
        )
        assert resolved_defaults["intervals"][0]["relationship_type_name"] == AG

    async def test_selectable_relationship_types(self):
        types = await service.list_selectable_relationship_types(self.model.id)
        by_name = {item["name"]: item for item in types}
        assert AG in by_name
        assert ASSOC in by_name
        assert WEAK in by_name
        assert HIERARCHY in by_name
        assert COMPETENCE_TO_ELEMENT not in by_name
        assert by_name[AG]["label"]
        assert "description" in by_name[AG]

    async def test_custom_relationship_type_settings_and_validation(self):
        created = await service.create_model_setting(
            {
                "ontology_model_name": self.model.name,
                "intervals": [
                    {"min": 0, "max": 50, "relationship_type_name": HIERARCHY}
                ],
            }
        )
        assert created["intervals"] == [
            {"min": 0.0, "max": 50.0, "relationship_type_name": HIERARCHY}
        ]
        assert len(await service.list_model_settings()) == 1
        with self.assertRaises(Conflict):
            await service.create_model_setting(
                {"ontology_model_name": self.model.name}
            )
        with self.assertRaises(ValidationError):
            await service.create_model_setting(
                {"ontology_model_name": "other-model", "intervals": []}
            )
        with self.assertRaises(ValidationError):
            await service.update_model_setting(
                created["id"],
                {
                    "intervals": [
                        {
                            "min": 0,
                            "max": 100,
                            "relationship_type_name": COMPETENCE_TO_ELEMENT,
                        }
                    ]
                },
            )
        updated = await service.update_model_setting(
            created["id"],
            {"intervals": [{"min": 0, "max": 100, "relationship_role": "weak"}]},
        )
        assert updated["intervals"] == [
            {"min": 0.0, "max": 100.0, "relationship_type_name": WEAK}
        ]
        assert await service.get_effective_interval_settings(self.model.name) == [
            {"min": 0.0, "max": 100.0, "relationship_type_name": WEAK}
        ]
        assert (await service.get_model_setting(created["id"]))["id"] == created["id"]
        await service.delete_model_setting(created["id"])
        assert await service.list_model_settings() == []
        assert (
            await service.get_effective_interval_settings(self.model.name)
            == default_typed_intervals()
        )

    async def test_create_settings_default_intervals(self):
        created = await service.create_model_setting(
            {"ontology_model_name": self.model.name}
        )
        assert created["intervals"] == default_typed_intervals()
