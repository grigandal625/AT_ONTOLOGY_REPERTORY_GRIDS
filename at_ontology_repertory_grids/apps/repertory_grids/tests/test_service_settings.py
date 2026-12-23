import uuid
from django.test import TestCase
from rest_framework.exceptions import ValidationError

from at_ontology_repertory_grids.apps.repertory_grids import service
from at_ontology_repertory_grids.apps.repertory_grids.enums import (
    RELATION_ROLE_AGREGATION,
)
from at_ontology_repertory_grids.apps.repertory_grids.models import (
    RepertoryGridModelSettings,
)
from at_ontology_repertory_grids.apps.repertory_grids.models import ConstructScore
from at_ontology_repertory_grids.apps.repertory_grids.models import (
    GeneratedGridLink,
)
from at_ontology_repertory_grids.apps.repertory_grids.models import RepertoryGrid
from at_ontology_repertory_grids.apps.repertory_grids.tests.helpers import (
    create_test_element,
)
from at_ontology_repertory_grids.apps.repertory_grids.tests.helpers import (
    create_test_ontology,
)
from at_ontology_structure.apps.course_structure import service as structure_service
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

    async def test_default_vertex_type_names_and_defaults_payload(self):
        defaults = await service.default_vertex_type_names()
        assert "CourceDiscipline.vertex_types.Section" in defaults
        model_defaults = await service.default_vertex_type_names(self.model.name)
        assert model_defaults == [
            "CourceDiscipline.vertex_types.Section",
            "CourceDiscipline.vertex_types.Subsection",
            "CourceDiscipline.vertex_types.Topic",
            "CourceDiscipline.vertex_types.Subtopic",
        ]
        payload = await service.get_default_model_settings(self.model.name)
        assert payload["vertex_type_names"] == model_defaults
        assert payload["hierarchy_relationship_type_name"] is None
        assert payload["intervals"] == default_typed_intervals()
        assert payload["grids_count"] == 0
        no_model = await service.get_default_model_settings()
        assert no_model["vertex_type_names"] == defaults
        assert no_model["hierarchy_relationship_type_name"] is None
        assert no_model["grids_count"] == 0

    async def test_vertex_type_names_validation(self):
        assert await service.validate_vertex_type_names(
            [" CourceDiscipline.vertex_types.Section ",
             "CourceDiscipline.vertex_types.Topic",
             "CourceDiscipline.vertex_types.Section"],
            self.model.name,
        ) == [
            "CourceDiscipline.vertex_types.Section",
            "CourceDiscipline.vertex_types.Topic",
        ]
        for invalid in ([], "bad", [""], [1], ["unknown.vertex-type"]):
            with self.assertRaises(ValidationError):
                await service.validate_vertex_type_names(invalid, self.model.name)
        with self.assertRaises(ValidationError):
            await service.create_model_setting(
                {"ontology_model_name": self.model.name}
            )
        created = await service.create_model_setting(
            {
                "ontology_model_name": self.model.name,
                "vertex_type_names": ["CourceDiscipline.vertex_types.Section"],
            }
        )
        assert created["vertex_type_names"] == [
            "CourceDiscipline.vertex_types.Section"
        ]
        await RepertoryGridModelSettings.objects.filter(pk=created["id"]).aupdate(
            vertex_type_names=[]
        )
        with self.assertRaises(ValidationError):
            await service.update_model_setting(
                created["id"],
                {"intervals": [{"min": 0, "max": 100, "relationship_type_name": WEAK}]},
            )

    async def test_hierarchy_relationship_type_validation(self):
        for value in (None, "", "   "):
            assert (
                await service.validate_hierarchy_relationship_type_name(
                    value, self.model.name
                )
                is None
            )
        assert await service.validate_hierarchy_relationship_type_name(
            f" {HIERARCHY} ", self.model.name
        ) == HIERARCHY
        with self.assertRaises(ValidationError):
            await service.validate_hierarchy_relationship_type_name(
                "missing.relationship-type", self.model.name
            )
        created = await service.create_model_setting(
            {
                "ontology_model_name": self.model.name,
                "vertex_type_names": ["CourceDiscipline.vertex_types.Section"],
                "hierarchy_relationship_type_name": HIERARCHY,
            }
        )
        assert created["hierarchy_relationship_type_name"] == HIERARCHY
        updated = await service.update_model_setting(
            created["id"],
            {"hierarchy_relationship_type_name": None},
        )
        assert updated["hierarchy_relationship_type_name"] is None
        with self.assertRaises(ValidationError):
            await service.update_model_setting(
                created["id"],
                {"hierarchy_relationship_type_name": "missing.type"},
            )

    async def test_custom_relationship_type_settings_and_validation(self):
        created = await service.create_model_setting(
            {
                "ontology_model_name": self.model.name,
                "vertex_type_names": ["CourceDiscipline.vertex_types.Section"],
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
                {
                    "ontology_model_name": self.model.name,
                    "vertex_type_names": ["CourceDiscipline.vertex_types.Section"],
                }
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

    async def test_grids_count_in_settings_and_defaults(self):
        ontology = await structure_service.create_ontology(
            {
                "name": "SettingsCountCourse",
                "ontology_model_id": str(self.model.id),
                "is_public": True,
            },
            user_id=None,
        )
        await structure_service.create_element(
            ontology["id"], {"type": "section", "label": "S"}, user_id=None
        )
        await service.create_model_setting(
            {
                "ontology_model_name": self.model.name,
                "vertex_type_names": ["CourceDiscipline.vertex_types.Section"],
            }
        )
        await service.create_grid(ontology["id"], {}, user_id=None)
        settings = await service.list_model_settings()
        assert settings[0]["grids_count"] == 1
        defaults = await service.get_default_model_settings(self.model.name)
        assert defaults["grids_count"] == 1
        other_defaults = await service.get_default_model_settings("normative-types")
        assert other_defaults["grids_count"] == 0

    async def test_vertex_type_change_deletes_excluded_scores_and_marks_stale(
        self,
    ):
        ontology = await structure_service.create_ontology(
            {
                "name": "CleanupCourse",
                "ontology_model_id": str(self.model.id),
                "is_public": True,
            },
            user_id=None,
        )
        section = await structure_service.create_element(
            ontology["id"], {"type": "section", "label": "S"}, user_id=None
        )
        topic = await structure_service.create_element(
            ontology["id"], {"type": "topic", "label": "T"}, user_id=None
        )
        created = await service.create_model_setting(
            {
                "ontology_model_name": self.model.name,
                "vertex_type_names": [
                    "CourceDiscipline.vertex_types.Section",
                    "CourceDiscipline.vertex_types.Topic",
                ],
            }
        )
        grid = await service.create_grid(ontology["id"], {}, user_id=None)
        construct = await service.create_construct({"name": "CleanupK"})
        await service.save_scores(
            ontology["id"],
            grid["id"],
            {
                "scores": [
                    {
                        "construct_id": construct["id"],
                        "element_id": section["id"],
                        "value": 10,
                    },
                    {
                        "construct_id": construct["id"],
                        "element_id": topic["id"],
                        "value": 90,
                    },
                ]
            },
            user_id=None,
        )
        await GeneratedGridLink.objects.acreate(
            grid_id=grid["id"],
            source_element_id=section["id"],
            target_element_id=topic["id"],
            relationship_type_name="CourceDiscipline.relationship_types.Agregation",
            distance_percent=50.0,
            ontology_relationship_id=uuid.uuid4(),
        )
        await RepertoryGrid.objects.filter(pk=grid["id"]).aupdate(
            results_stale=False
        )
        updated = await service.update_model_setting(
            created["id"],
            {"vertex_type_names": ["CourceDiscipline.vertex_types.Section"]},
        )
        assert updated["vertex_type_names"] == [
            "CourceDiscipline.vertex_types.Section"
        ]
        remaining = [
            score
            async for score in ConstructScore.objects.filter(
                grid_id=grid["id"]
            )
        ]
        assert [str(score.element_id) for score in remaining] == [section["id"]]
        grid_obj = await RepertoryGrid.objects.aget(pk=grid["id"])
        assert grid_obj.results_stale is True
        detail = await service.get_grid(ontology["id"], grid["id"], user_id=None)
        assert [item["id"] for item in detail["elements"]] == [section["id"]]
        assert await GeneratedGridLink.objects.filter(
            grid_id=grid["id"]
        ).acount() == 1
        # Добавление типа обратно не восстанавливает удалённые оценки
        await service.update_model_setting(
            created["id"],
            {
                "vertex_type_names": [
                    "CourceDiscipline.vertex_types.Section",
                    "CourceDiscipline.vertex_types.Topic",
                ]
            },
        )
        assert await ConstructScore.objects.filter(
            grid_id=grid["id"]
        ).acount() == 1
        await RepertoryGrid.objects.filter(pk=grid["id"]).aupdate(
            results_stale=False
        )
        reordered = await service.update_model_setting(
            created["id"],
            {
                "vertex_type_names": [
                    "CourceDiscipline.vertex_types.Section",
                    "CourceDiscipline.vertex_types.Topic",
                ]
            },
        )
        assert reordered["vertex_type_names"] == [
            "CourceDiscipline.vertex_types.Section",
            "CourceDiscipline.vertex_types.Topic",
        ]
        await service.update_model_setting(
            created["id"],
            {
                "vertex_type_names": [
                    "CourceDiscipline.vertex_types.Topic",
                    "CourceDiscipline.vertex_types.Section",
                ]
            },
        )
        assert await ConstructScore.objects.filter(
            grid_id=grid["id"]
        ).acount() == 1
        assert (
            await RepertoryGrid.objects.aget(pk=grid["id"])
        ).results_stale is False

    async def test_interval_or_hierarchy_change_keeps_scores_and_stale(self):
        ontology = await structure_service.create_ontology(
            {
                "name": "KeepCourse",
                "ontology_model_id": str(self.model.id),
                "is_public": True,
            },
            user_id=None,
        )
        section = await structure_service.create_element(
            ontology["id"], {"type": "section", "label": "S"}, user_id=None
        )
        created = await service.create_model_setting(
            {
                "ontology_model_name": self.model.name,
                "vertex_type_names": ["CourceDiscipline.vertex_types.Section"],
            }
        )
        grid = await service.create_grid(ontology["id"], {}, user_id=None)
        construct = await service.create_construct({"name": "KeepK"})
        await service.save_scores(
            ontology["id"],
            grid["id"],
            {
                "scores": [
                    {
                        "construct_id": construct["id"],
                        "element_id": section["id"],
                        "value": 10,
                    }
                ]
            },
            user_id=None,
        )
        await RepertoryGrid.objects.filter(pk=grid["id"]).aupdate(
            results_stale=False
        )
        await service.update_model_setting(
            created["id"],
            {
                "intervals": [
                    {
                        "min": 0,
                        "max": 100,
                        "relationship_type_name": "CourceDiscipline.relationship_types.Weak",
                    }
                ]
            },
        )
        await service.update_model_setting(
            created["id"],
            {
                "hierarchy_relationship_type_name": "CourceDiscipline.relationship_types.Hierarchy"
            },
        )
        assert await ConstructScore.objects.filter(
            grid_id=grid["id"]
        ).acount() == 1
        assert (
            await RepertoryGrid.objects.aget(pk=grid["id"])
        ).results_stale is False
        await service.update_model_setting(
            created["id"],
            {
                "vertex_type_names": [
                    "CourceDiscipline.vertex_types.Section"
                ]
            },
        )
        assert (
            await RepertoryGrid.objects.aget(pk=grid["id"])
        ).results_stale is False

    async def test_create_settings_default_vertex_types_and_intervals(self):
        created = await service.create_model_setting(
            {
                "ontology_model_name": self.model.name,
                "vertex_type_names": ["CourceDiscipline.vertex_types.Section"],
            }
        )
        assert created["intervals"] == default_typed_intervals()
        assert created["vertex_type_names"] == [
            "CourceDiscipline.vertex_types.Section"
        ]
