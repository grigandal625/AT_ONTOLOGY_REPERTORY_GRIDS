import math
import uuid
from unittest.mock import AsyncMock
from unittest.mock import patch

from django.test import TestCase
from rest_framework.exceptions import NotAuthenticated
from rest_framework.exceptions import NotFound
from rest_framework.exceptions import ValidationError

from at_ontology.apps.ontology.models import Relationship
from at_ontology.apps.ontology_model.models import RelationshipType
from at_ontology_structure.apps.course_structure import service as structure_service
from at_ontology_structure.apps.course_structure.enums import DEFAULT_MODEL_SETTINGS
from at_ontology_structure.apps.course_structure.exceptions import Conflict
from at_ontology_structure.apps.course_structure.models import OntologyModelSettings
from at_ontology_repertory_grids.apps.repertory_grids import service
from at_ontology_repertory_grids.apps.repertory_grids.enums import DEFAULT_INTERVALS
from at_ontology_repertory_grids.apps.repertory_grids.exceptions import (
    MissingScoresConflict,
)
from at_ontology_repertory_grids.apps.repertory_grids.models import ConstructScore
from at_ontology_repertory_grids.apps.repertory_grids.models import GeneratedGridLink
from at_ontology_repertory_grids.apps.repertory_grids.models import RepertoryGrid
from at_ontology_repertory_grids.apps.repertory_grids.models import (
    RepertoryGridModelSettings,
)
from at_ontology_repertory_grids.apps.repertory_grids.tests.helpers import (
    create_test_element,
)
from at_ontology_repertory_grids.apps.repertory_grids.tests.helpers import (
    DEFAULT_COURSE_VERTEX_TYPE_NAMES,
    DEFAULT_HIERARCHY_TYPE_NAME,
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


class GenerationHelpersTest(TestCase):
    def test_are_in_different_branches(self):
        ancestors = {
            "root": set(),
            "sub1": {"root"},
            "sub2": {"root"},
            "t1": {"root", "sub1"},
            "t2": {"root", "sub1"},
            "t3": {"root", "sub2"},
        }
        assert service.are_in_different_branches(ancestors, "t1", "t2") is True
        assert service.are_in_different_branches(ancestors, "t1", "t3") is True
        assert service.are_in_different_branches(ancestors, "sub1", "sub2") is True
        assert service.are_in_different_branches(ancestors, "sub1", "t1") is False
        assert service.are_in_different_branches(ancestors, "t1", "sub1") is False
        assert service.are_in_different_branches(ancestors, "t1", "t1") is False
        assert service.are_in_different_branches(ancestors, "root", "t1") is False

    def test_match_interval_boundaries_and_gaps(self):
        intervals = [
            {"min": 0, "max": 30, "relationship_type_name": "T1"},
            {"min": 30, "max": 45, "relationship_type_name": "T2"},
            {"min": 45, "max": 100, "relationship_type_name": "T3"},
        ]
        assert service.match_interval(intervals, 0)["relationship_type_name"] == "T1"
        assert (
            service.match_interval(intervals, 29.999)["relationship_type_name"]
            == "T1"
        )
        assert service.match_interval(intervals, 30)["relationship_type_name"] == "T2"
        assert (
            service.match_interval(intervals, 44.999)["relationship_type_name"]
            == "T2"
        )
        assert service.match_interval(intervals, 45)["relationship_type_name"] == "T3"
        assert service.match_interval(intervals, 100)["relationship_type_name"] == "T3"
        assert service.match_interval(intervals, 100.1) is None
        gap_intervals = [
            {"min": 0, "max": 10, "relationship_type_name": "T1"},
            {"min": 20, "max": 100, "relationship_type_name": "T2"},
        ]
        assert service.match_interval(gap_intervals, 15) is None
        assert (
            service.match_interval(gap_intervals, 20)["relationship_type_name"]
            == "T2"
        )

    def test_calculate_distance_percent(self):
        profiles = {
            "a": {"k1": 35, "k2": 80, "k3": 30, "k4": 10},
            "b": {"k1": 45, "k2": 85, "k3": 20, "k4": 10},
        }
        value = service.calculate_distance_percent(
            profiles, ["k1", "k2", "k3", "k4"], "a", "b"
        )
        self.assertAlmostEqual(value, 7.5)
        selected = service.calculate_distance_percent(profiles, ["k1"], "a", "b")
        self.assertAlmostEqual(selected, 10.0)


class GenerationServiceTest(TestCase):
    databases = {"default", "ontology", "structure"}

    @classmethod
    def setUpTestData(cls):
        cls.model, cls.normative_model = load_test_models()

    def setUp(self):
        self.ontology = create_test_ontology("GenCourse")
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
            self.ontology_id,
            "topic",
            "T1",
            parent_id=self.sub1["id"],
            name="t1",
        )
        self.t2 = create_test_element(
            self.ontology_id,
            "topic",
            "T2",
            parent_id=self.sub1["id"],
            name="t2",
        )
        self.sub2 = create_test_element(
            self.ontology_id,
            "subsection",
            "Sub2",
            parent_id=self.root["id"],
            name="sub2",
        )
        self.t3 = create_test_element(
            self.ontology_id,
            "topic",
            "T3",
            parent_id=self.sub2["id"],
            name="t3",
        )
        self.t4 = create_test_element(
            self.ontology_id,
            "topic",
            "T4",
            parent_id=self.sub2["id"],
            name="t4",
        )
        self.personal = create_test_ontology(
            "PersonalGen", user_id=42, is_public=False
        )
        self.p_section = create_test_element(
            self.personal["id"], "section", "PSec", user_id=42
        )
        self.p_topic = create_test_element(
            self.personal["id"],
            "topic",
            "PTopic",
            parent_id=self.p_section["id"],
            user_id=42,
        )
        self.settings = create_test_model_settings(
            self.model.name,
            hierarchy_relationship_type_name=DEFAULT_HIERARCHY_TYPE_NAME,
        )

    async def _make_grid(self, _scope_id=None, user_id=None):
        grid = await service.create_grid(self.ontology_id, {}, user_id=user_id)
        return grid

    async def _create_two_topic_ontology(self, suffix):
        ontology = await structure_service.create_ontology(
            {
                "name": f"Compact-{suffix}",
                "ontology_model_id": str(self.model.id),
                "is_public": True,
            },
            user_id=None,
        )
        t1 = await structure_service.create_element(
            ontology["id"],
            {"type": "topic", "label": "T1", "name": f"ct1_{suffix}"},
            user_id=1,
        )
        t2 = await structure_service.create_element(
            ontology["id"],
            {"type": "topic", "label": "T2", "name": f"ct2_{suffix}"},
            user_id=1,
        )
        return ontology["id"], t1, t2

    async def test_generation_filters_ancestor_pairs_and_counters(self):
        grid = await self._make_grid(self.root["id"])
        construct = await service.create_construct({"name": "K1"})
        candidate_ids = [item["id"] for item in grid["elements"]]
        await service.save_scores(
            self.ontology_id,
            grid["id"],
            {
                "scores": [
                    {
                        "construct_id": construct["id"],
                        "element_id": element_id,
                        "value": 50,
                    }
                    for element_id in candidate_ids
                ]
            },
            user_id=None,
        )
        result = await service.generate_grid_links(
            self.ontology_id, grid["id"], user_id=None
        )
        assert result["pairs_total"] == 11
        assert result["links_count"] == 11
        assert result["skipped_pairs"] == 0
        assert result["missing_filled"] == 0
        assert result["construct_ids"] == [construct["id"]]
        excluded = {
            frozenset([self.sub1["id"], self.t1["id"]]),
            frozenset([self.sub1["id"], self.t2["id"]]),
            frozenset([self.sub2["id"], self.t3["id"]]),
            frozenset([self.sub2["id"], self.t4["id"]]),
        }
        for link in result["links"]:
            pair = frozenset(
                [link["source_element_id"], link["target_element_id"]]
            )
            assert pair not in excluded
            assert link["relation_role"] == "agregation"
            assert link["direction_uncertain"] is True
        assert await GeneratedGridLink.objects.filter(grid_id=grid["id"]).acount() == 11
        relationships = Relationship.objects.filter(
            ontology_id=self.ontology_id, name__startswith="amrr_link_"
        )
        assert await relationships.acount() == 11
        refreshed = await service.get_grid(self.ontology_id, grid["id"], user_id=None)
        assert refreshed["results_stale"] is False
        assert refreshed["generated_at"] is not None

    async def test_selected_constructs_missing_confirmation_and_validation(self):
        ontology_id, t1, t2 = await self._create_two_topic_ontology("selected")
        grid = await service.create_grid(ontology_id, {}, user_id=None)
        k1 = await service.create_construct({"name": "K1"})
        k2 = await service.create_construct({"name": "K2"})
        await service.save_scores(
            ontology_id,
            grid["id"],
            {
                "scores": [
                    {
                        "construct_id": k1["id"],
                        "element_id": t1["id"],
                        "value": 50,
                    },
                    {
                        "construct_id": k1["id"],
                        "element_id": t2["id"],
                        "value": 50,
                    },
                    {
                        "construct_id": k2["id"],
                        "element_id": t1["id"],
                        "value": 100,
                    },
                ]
            },
            user_id=None,
        )
        selected = await service.generate_grid_links(
            ontology_id,
            grid["id"],
            user_id=None,
            data={"construct_ids": [k1["id"]]},
        )
        assert selected["construct_ids"] == [k1["id"]]
        assert selected["pairs_total"] == 1
        assert selected["links_count"] == 1
        assert selected["links"][0]["relation_role"] == "agregation"
        assert selected["links"][0]["direction_uncertain"] is True
        assert await ConstructScore.objects.filter(
            construct_id=k2["id"], element_id=t2["id"]
        ).acount() == 0
        previous_generated_at = selected["generated_at"]
        with self.assertRaises(MissingScoresConflict) as exc:
            await service.generate_grid_links(
                ontology_id,
                grid["id"],
                user_id=None,
                data={"construct_ids": [k1["id"], k2["id"]]},
            )
        detail = exc.exception.detail
        assert detail["code"] == "missing_scores"
        assert detail["missing_count"] == 1
        assert detail["missing"] == [
            {"construct_id": k2["id"], "element_id": t2["id"]}
        ]
        assert exc.exception.missing_count == 1
        assert await ConstructScore.objects.filter(
            construct_id=k2["id"], element_id=t2["id"]
        ).acount() == 0
        current = await service.get_grid(ontology_id, grid["id"], user_id=None)
        assert current["generated_at"] == previous_generated_at
        for invalid_default in [True, -1, 101, float("nan"), "x"]:
            with self.assertRaises(ValidationError):
                await service.generate_grid_links(
                    ontology_id,
                    grid["id"],
                    user_id=None,
                    data={
                        "construct_ids": [k1["id"], k2["id"]],
                        "confirm_missing": True,
                        "default_value": invalid_default,
                    },
                )
        assert await ConstructScore.objects.filter(
            construct_id=k2["id"], element_id=t2["id"]
        ).acount() == 0
        for bad_ids in [[], [str(uuid.uuid4())], "not-a-list"]:
            with self.assertRaises(ValidationError):
                await service.generate_grid_links(
                    ontology_id,
                    grid["id"],
                    user_id=None,
                    data={"construct_ids": bad_ids},
                )
        confirmed = await service.generate_grid_links(
            ontology_id,
            grid["id"],
            user_id=None,
            data={
                "construct_ids": [k1["id"], k2["id"]],
                "confirm_missing": True,
                "default_value": 25,
            },
        )
        assert confirmed["missing_filled"] == 1
        assert confirmed["construct_ids"] == [k1["id"], k2["id"]]
        score = await ConstructScore.objects.filter(
            construct_id=k2["id"], element_id=t2["id"]
        ).aget()
        assert score.value == 25.0
        link = confirmed["links"][0]
        assert link["source_element_id"] == t1["id"]
        assert link["target_element_id"] == t2["id"]
        assert link["relation_role"] == "weak"
        self.assertAlmostEqual(link["distance_percent"], 75 / math.sqrt(2))
        refreshed = await service.get_grid(ontology_id, grid["id"], user_id=None)
        assert refreshed["results_stale"] is False

    async def test_missing_default_zero(self):
        ontology_id, t1, t2 = await self._create_two_topic_ontology("missing")
        grid = await service.create_grid(ontology_id, {}, user_id=None)
        k1 = await service.create_construct({"name": "K1"})
        await service.save_scores(
            ontology_id,
            grid["id"],
            {
                "scores": [
                    {
                        "construct_id": k1["id"],
                        "element_id": t1["id"],
                        "value": 100,
                    }
                ]
            },
            user_id=None,
        )
        result = await service.generate_grid_links(
            ontology_id,
            grid["id"],
            user_id=None,
            data={"confirm_missing": True},
        )
        assert result["missing_filled"] == 1
        score = await ConstructScore.objects.filter(
            construct_id=k1["id"], element_id=t2["id"]
        ).aget()
        assert score.value == 0.0

    async def test_reconciliation_updates_in_place_and_removes_disappeared(self):
        ontology_id, t1, t2 = await self._create_two_topic_ontology("reconciliation")
        grid = await service.create_grid(ontology_id, {}, user_id=None)
        construct = await service.create_construct({"name": "K1"})
        await service.save_scores(
            ontology_id,
            grid["id"],
            {
                "scores": [
                    {
                        "construct_id": construct["id"],
                        "element_id": t1["id"],
                        "value": 0,
                    },
                    {
                        "construct_id": construct["id"],
                        "element_id": t2["id"],
                        "value": 100,
                    },
                ]
            },
            user_id=None,
        )
        agregation_type = await RelationshipType.objects.aget(
            ontology_model_id=self.model.id,
            name="CourceDiscipline.relationship_types.Agregation",
        )
        first = await service.generate_grid_links(
            ontology_id, grid["id"], user_id=None
        )
        assert first["links"][0]["relation_role"] == "weak"
        link_id = first["links"][0]["id"]
        relation_id = first["links"][0]["ontology_relationship_id"]
        manual = await Relationship.objects.acreate(
            name="manual_unrelated",
            ontology_id=ontology_id,
            type=agregation_type,
            source_id=t1["id"],
            target_id=t2["id"],
        )
        await service.save_scores(
            ontology_id,
            grid["id"],
            {
                "scores": [
                    {
                        "construct_id": construct["id"],
                        "element_id": t2["id"],
                        "value": 10,
                    }
                ]
            },
            user_id=None,
        )
        second = await service.generate_grid_links(
            ontology_id, grid["id"], user_id=None
        )
        assert second["links_count"] == 1
        second_link = second["links"][0]
        assert second_link["id"] == link_id
        assert second_link["ontology_relationship_id"] == relation_id
        assert second_link["relation_role"] == "agregation"
        self.assertAlmostEqual(second_link["distance_percent"], 10.0)
        relation = await Relationship.objects.aget(pk=relation_id)
        assert relation.type_id == agregation_type.id
        assert await Relationship.objects.filter(pk=manual.id).aexists()
        await structure_service.move_element(
            ontology_id, t2["id"], t1["id"], user_id=1
        )
        third = await service.generate_grid_links(
            ontology_id, grid["id"], user_id=None
        )
        assert third["pairs_total"] == 0
        assert third["links_count"] == 0
        assert await GeneratedGridLink.objects.filter(grid_id=grid["id"]).acount() == 0
        assert not await Relationship.objects.filter(pk=relation_id).aexists()
        assert await Relationship.objects.filter(pk=manual.id).aexists()

    async def test_delete_grid_removes_owned_links_only(self):
        ontology_id, t1, t2 = await self._create_two_topic_ontology("delete")
        grid = await service.create_grid(ontology_id, {}, user_id=None)
        construct = await service.create_construct({"name": "K1"})
        await service.save_scores(
            ontology_id,
            grid["id"],
            {
                "scores": [
                    {
                        "construct_id": construct["id"],
                        "element_id": t1["id"],
                        "value": 100,
                    },
                    {
                        "construct_id": construct["id"],
                        "element_id": t2["id"],
                        "value": 0,
                    },
                ]
            },
            user_id=None,
        )
        generated = await service.generate_grid_links(
            ontology_id, grid["id"], user_id=None
        )
        owned_relation_id = generated["links"][0]["ontology_relationship_id"]
        weak_type = await RelationshipType.objects.aget(
            ontology_model_id=self.model.id,
            name="CourceDiscipline.relationship_types.Weak",
        )
        manual = await Relationship.objects.acreate(
            name="manual_delete_test",
            ontology_id=ontology_id,
            type=weak_type,
            source_id=t1["id"],
            target_id=t2["id"],
        )
        await service.delete_grid(ontology_id, grid["id"], user_id=None)
        assert not await RepertoryGrid.objects.filter(pk=grid["id"]).aexists()
        assert not await Relationship.objects.filter(pk=owned_relation_id).aexists()
        assert await Relationship.objects.filter(pk=manual.id).aexists()

    async def test_failure_compensation_and_retry(self):
        grid = await self._make_grid(self.root["id"])
        construct = await service.create_construct({"name": "K1"})
        candidate_ids = [item["id"] for item in grid["elements"]]
        await service.save_scores(
            self.ontology_id,
            grid["id"],
            {
                "scores": [
                    {
                        "construct_id": construct["id"],
                        "element_id": element_id,
                        "value": 50,
                    }
                    for element_id in candidate_ids
                ]
            },
            user_id=None,
        )
        original = service._persist_generated_link
        calls = 0

        async def failing_persist(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls >= 2:
                raise RuntimeError("boom")
            return await original(*args, **kwargs)

        with patch.object(service, "_persist_generated_link", side_effect=failing_persist):
            with self.assertRaises(RuntimeError):
                await service.generate_grid_links(
                    self.ontology_id, grid["id"], user_id=None
                )
        assert (
            await Relationship.objects.filter(
                ontology_id=self.ontology_id, name__startswith="amrr_link_"
            ).acount()
            == 0
        )
        assert await GeneratedGridLink.objects.filter(grid_id=grid["id"]).acount() == 0
        grid_obj = await RepertoryGrid.objects.aget(pk=grid["id"])
        assert grid_obj.generated_at is None
        assert grid_obj.results_stale is True
        retried = await service.generate_grid_links(
            self.ontology_id, grid["id"], user_id=None
        )
        assert retried["links_count"] == 11
        grid_obj = await RepertoryGrid.objects.aget(pk=grid["id"])
        assert grid_obj.generated_at is not None
        assert grid_obj.results_stale is False

    async def test_interval_settings_skip_and_type_mapping(self):
        hierarchy_type = "CourceDiscipline.relationship_types.Hierarchy"
        await RepertoryGridModelSettings.objects.filter(
            ontology_model_name=self.model.name
        ).aupdate(
            intervals=[
                {"min": 0, "max": 10, "relationship_type_name": hierarchy_type}
            ]
        )
        ontology_id, t1, t2 = await self._create_two_topic_ontology("interval")
        grid = await service.create_grid(ontology_id, {}, user_id=None)
        construct = await service.create_construct({"name": "K1"})
        await service.save_scores(
            ontology_id,
            grid["id"],
            {
                "scores": [
                    {
                        "construct_id": construct["id"],
                        "element_id": t1["id"],
                        "value": 0,
                    },
                    {
                        "construct_id": construct["id"],
                        "element_id": t2["id"],
                        "value": 100,
                    },
                ]
            },
            user_id=None,
        )
        skipped = await service.generate_grid_links(
            ontology_id, grid["id"], user_id=None
        )
        assert skipped["pairs_total"] == 1
        assert skipped["skipped_pairs"] == 1
        assert skipped["links_count"] == 0
        await RepertoryGridModelSettings.objects.filter(
            ontology_model_name=self.model.name
        ).aupdate(
            intervals=[
                {"min": 0, "max": 100, "relationship_type_name": hierarchy_type}
            ]
        )
        mapped = await service.generate_grid_links(
            ontology_id, grid["id"], user_id=None
        )
        assert mapped["links_count"] == 1
        assert mapped["links"][0]["relation_role"] == ""
        assert mapped["links"][0]["relationship_type_name"] == hierarchy_type
        await RepertoryGridModelSettings.objects.filter(
            ontology_model_name=self.model.name
        ).aupdate(
            intervals=[
                {
                    "min": 0,
                    "max": 100,
                    "relationship_type_name": "Missing.Type",
                }
            ]
        )
        with self.assertRaises(Conflict):
            await service.generate_grid_links(
                ontology_id, grid["id"], user_id=None
            )

    async def test_personal_ontology_generation_access(self):
        grid = await service.create_grid(
            self.personal["id"], {}, user_id=42
        )
        with self.assertRaises(NotAuthenticated):
            await service.generate_grid_links(
                self.personal["id"], grid["id"], user_id=None
            )
        with self.assertRaises(NotFound):
            await service.generate_grid_links(
                self.personal["id"], grid["id"], user_id=7
            )
        with self.assertRaises(NotFound):
            await service.get_generated_links(
                self.personal["id"], grid["id"], user_id=None
            )
        with self.assertRaises(NotFound):
            await service.get_generated_links(
                self.personal["id"], grid["id"], user_id=7
            )
        assert (
            await service.get_generated_links(
                self.personal["id"], grid["id"], user_id=42
            )
            == []
        )


    async def test_generation_without_hierarchy_includes_all_pairs(self):
        await RepertoryGridModelSettings.objects.filter(
            ontology_model_name=self.model.name
        ).aupdate(hierarchy_relationship_type_name=None)
        ontology = await structure_service.create_ontology(
            {
                "name": "NoHierarchyGen",
                "ontology_model_id": str(self.model.id),
                "is_public": True,
            },
            user_id=None,
        )
        root = await structure_service.create_element(
            ontology["id"], {"type": "section", "label": "Root"}, user_id=None
        )
        child = await structure_service.create_element(
            ontology["id"],
            {
                "type": "topic",
                "label": "Child",
                "parent_id": root["id"],
            },
            user_id=None,
        )
        grid = await service.create_grid(ontology["id"], {}, user_id=None)
        assert {item["id"] for item in grid["elements"]} == {
            root["id"],
            child["id"],
        }
        construct = await service.create_construct({"name": "NoHierK"})
        await service.save_scores(
            ontology["id"],
            grid["id"],
            {
                "scores": [
                    {
                        "construct_id": construct["id"],
                        "element_id": root["id"],
                        "value": 0,
                    },
                    {
                        "construct_id": construct["id"],
                        "element_id": child["id"],
                        "value": 100,
                    },
                ]
            },
            user_id=None,
        )
        result = await service.generate_grid_links(
            ontology["id"], grid["id"], user_id=None
        )
        assert result["pairs_total"] == 1
        assert result["links_count"] == 1
        pair = {
            result["links"][0]["source_element_id"],
            result["links"][0]["target_element_id"],
        }
        assert pair == {root["id"], child["id"]}


class ExampleGenerationTest(TestCase):
    databases = {"default", "ontology", "structure"}

    @classmethod
    def setUpTestData(cls):
        cls.model, _ = load_test_models()

    def setUp(self):
        self.ontology = create_test_ontology("ExampleCourse")
        self.ontology_id = self.ontology["id"]
        self.root = create_test_element(
            self.ontology_id, "section", "Section", name="example_root"
        )
        self.elements = {}
        for index in range(1, 7):
            element = create_test_element(
                self.ontology_id,
                "topic",
                f"T{index}",
                parent_id=self.root["id"],
                name=f"t{index}",
            )
            self.elements[f"T{index}"] = element
        create_test_model_settings(
            self.model.name,
            hierarchy_relationship_type_name=DEFAULT_HIERARCHY_TYPE_NAME,
        )

    async def test_spec_example_links_match_expected(self):
        grid = await service.create_grid(self.ontology_id, {}, user_id=None)
        matrix = {
            "T1": [90, 25, 10, 5],
            "T2": [45, 85, 20, 10],
            "T3": [35, 80, 30, 10],
            "T4": [15, 40, 90, 30],
            "T5": [10, 25, 60, 85],
            "T6": [40, 70, 75, 90],
        }
        weights = [1.0, 2.0, 4.0, 4.0]
        constructs = []
        for index in range(4):
            construct = await service.create_construct(
                {"name": f"K{index + 1}", "weight": weights[index]}
            )
            constructs.append(construct)
        scores = []
        for index, construct in enumerate(constructs):
            scores.append(
                {
                    "construct_id": construct["id"],
                    "element_id": self.root["id"],
                    "value": 0,
                }
            )
        for label, values in matrix.items():
            for index, construct in enumerate(constructs):
                scores.append(
                    {
                        "construct_id": construct["id"],
                        "element_id": self.elements[label]["id"],
                        "value": values[index],
                    }
                )
        await service.save_scores(
            self.ontology_id, grid["id"], {"scores": scores}, user_id=None
        )
        result = await service.generate_grid_links(
            self.ontology_id, grid["id"], user_id=None
        )
        assert result["pairs_total"] == 15
        assert result["links_count"] == 15
        assert result["skipped_pairs"] == 0
        assert result["missing_filled"] == 0
        assert result["construct_ids"] == [item["id"] for item in constructs]
        by_pair = {
            frozenset([link["source_element_id"], link["target_element_id"]]): link
            for link in result["links"]
        }

        def check(source_label, target_label, role, expected_distance):
            source_id = self.elements[source_label]["id"]
            target_id = self.elements[target_label]["id"]
            link = by_pair[frozenset([source_id, target_id])]
            assert link["source_element_id"] == source_id
            assert link["target_element_id"] == target_id
            assert link["relation_role"] == role
            self.assertAlmostEqual(link["distance_percent"], expected_distance, places=1)

        check("T3", "T2", "agregation", 7.5)
        check("T6", "T5", "agregation", 28.2)
        check("T5", "T4", "association", 32.3)
        check("T6", "T4", "association", 36.6)
        assert await Relationship.objects.filter(
            ontology_id=self.ontology_id, name__startswith="amrr_link_"
        ).acount() == 15
        assert await GeneratedGridLink.objects.filter(grid_id=grid["id"]).acount() == 15
