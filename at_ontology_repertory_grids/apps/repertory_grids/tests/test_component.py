import asyncio
import json
from unittest.mock import AsyncMock
from unittest.mock import patch

from asgiref.sync import async_to_sync
from at_queue.core.session import ConnectionParameters
from django.test import TransactionTestCase
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.exceptions import NotAuthenticated
from rest_framework.exceptions import NotFound

from at_ontology_repertory_grids.apps.repertory_grids import service
from at_ontology_repertory_grids.apps.repertory_grids.exceptions import (
    MissingScoresConflict,
)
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
from at_ontology_repertory_grids.core.component import ATOntologyRepertoryGrids
from at_ontology_structure.apps.course_structure.exceptions import ServiceUnavailable


class ComponentMethodsTest(TransactionTestCase):
    databases = {"default", "ontology", "structure"}

    def setUp(self):
        self.model, _ = load_test_models()
        create_test_model_settings(
            self.model.name,
            hierarchy_relationship_type_name=DEFAULT_HIERARCHY_TYPE_NAME,
        )

    def _run(self, coro_fn):
        async def runner():
            component = ATOntologyRepertoryGrids(ConnectionParameters())
            return await coro_fn(component)

        return asyncio.run(runner())

    def test_public_methods_without_token(self):
        async def scenario(component):
            models = await component.list_ontology_models()
            assert any(
                item["name"] == "applied-course-discipline-types-v20_12_2026"
                for item in models
            )
            result = await component.list_ontologies(
                model_names=["applied-course-discipline-types-v20_12_2026"]
            )
            assert result == {"public": [], "personal": []}

        self._run(scenario)

    def test_grid_flow_and_json_serializable(self):
        ontology = create_test_ontology("CompPublic")
        root = create_test_element(
            ontology["id"], "section", "Section", name="comp_root"
        )
        sub = create_test_element(
            ontology["id"],
            "subsection",
            "Sub",
            parent_id=root["id"],
            name="comp_sub",
        )
        t1 = create_test_element(
            ontology["id"], "topic", "T1", parent_id=sub["id"], name="comp_t1"
        )
        t2 = create_test_element(
            ontology["id"], "topic", "T2", parent_id=sub["id"], name="comp_t2"
        )

        async def scenario(component):
            created_grid = await component.create_grid(ontology["id"], {})
            assert [item["id"] for item in created_grid["elements"]] == [
                root["id"],
                sub["id"],
                t1["id"],
                t2["id"],
            ]
            assert [g["id"] for g in await component.list_grids(ontology["id"])] == [
                created_grid["id"]
            ]
            k1 = await component.create_construct({"name": "K1"})
            k2 = await component.create_construct({"name": "K2"})
            assert await component.list_constructs() == [k1, k2]
            assert (await component.get_construct(k1["id"]))["id"] == k1["id"]
            updated = await component.update_construct(
                k1["id"],
                {"name": "K1-new", "weight": 2},
            )
            assert updated["name"] == "K1-new"
            assert updated["weight"] == 2.0
            saved = await component.save_scores(
                ontology["id"],
                created_grid["id"],
                {
                    "scores": [
                        {
                            "construct_id": k1["id"],
                            "element_id": t1["id"],
                            "value": 0,
                        },
                        {
                            "construct_id": k1["id"],
                            "element_id": t2["id"],
                            "value": 100,
                        },
                    ]
                },
            )
            assert len(saved) == 2
            json.dumps(saved)
            with self.assertRaises(MissingScoresConflict):
                await component.generate_links(ontology["id"], created_grid["id"])
            generated = await component.generate_links(
                ontology["id"],
                created_grid["id"],
                {"construct_ids": [k1["id"], k2["id"]], "confirm_missing": True},
            )
            json.dumps(generated)
            assert generated["missing_filled"] == 6
            assert generated["links"] == await component.get_generated_links(
                ontology["id"], created_grid["id"]
            )
            grid_detail = await component.get_grid(
                ontology["id"], created_grid["id"]
            )
            json.dumps(grid_detail)
            assert grid_detail["results_stale"] is False
            assert grid_detail["links"] == generated["links"]
            await component.delete_construct(k2["id"])
            await component.delete_grid(ontology["id"], created_grid["id"])
            with self.assertRaises(NotFound):
                await component.get_grid(ontology["id"], created_grid["id"])

        self._run(scenario)

    def test_token_verification_and_personal_access(self):
        personal = create_test_ontology(
            "CompPersonal", user_id=42, is_public=False
        )
        section = create_test_element(
            personal["id"], "section", "PSec", user_id=42
        )
        topic = create_test_element(
            personal["id"],
            "topic",
            "PTopic",
            parent_id=section["id"],
            user_id=42,
        )
        grid = async_to_sync(service.create_grid)(
            personal["id"], {}, user_id=42
        )

        async def scenario(component):
            with self.assertRaises(NotFound):
                await component.get_grid(personal["id"], grid["id"])
            with self.assertRaises(NotAuthenticated):
                await component.create_grid(personal["id"], {})
            with patch.object(
                component,
                "check_external_registered",
                new=AsyncMock(return_value=True),
            ), patch.object(
                component, "exec_external_method", new=AsyncMock(return_value=42)
            ) as exec_mock:
                listed = await component.list_ontologies(auth_token="tok")
                assert [item["id"] for item in listed["personal"]] == [personal["id"]]
                tree = await component.get_course_structure(
                    personal["id"], auth_token="tok"
                )
                assert tree[0]["id"] == section["id"]
                detail = await component.get_grid(
                    personal["id"], grid["id"], auth_token="tok"
                )
                assert [item["id"] for item in detail["elements"]] == [
                    section["id"],
                    topic["id"],
                ]
                verify_calls = [
                    call
                    for call in exec_mock.await_args_list
                    if call.kwargs.get("methode_name") == "verify_token"
                ]
                assert verify_calls and verify_calls[0].kwargs == {
                    "reciever": "AuthWorker",
                    "methode_name": "verify_token",
                    "method_args": {"token": "tok"},
                }
            with patch.object(
                component,
                "check_external_registered",
                new=AsyncMock(return_value=True),
            ), patch.object(
                component, "exec_external_method", new=AsyncMock(return_value=7)
            ):
                with self.assertRaises(NotFound):
                    await component.get_grid(
                        personal["id"], grid["id"], auth_token="tok7"
                    )
                with self.assertRaises(NotFound):
                    await component.generate_links(
                        personal["id"], grid["id"], auth_token="tok7"
                    )

        self._run(scenario)

    def test_invalid_token_and_unavailable_auth_worker(self):
        async def scenario(component):
            with patch.object(
                component,
                "check_external_registered",
                new=AsyncMock(return_value=True),
            ), patch.object(
                component,
                "exec_external_method",
                new=AsyncMock(side_effect=Exception("Invalid token")),
            ):
                with self.assertRaises(AuthenticationFailed):
                    await component.list_ontologies(auth_token="bad")
                with self.assertRaises(AuthenticationFailed):
                    await component.list_ontology_models(auth_token="bad")
            with patch.object(
                component,
                "check_external_registered",
                new=AsyncMock(return_value=False),
            ):
                with self.assertRaises(ServiceUnavailable):
                    await component.list_ontologies(auth_token="tok")

        self._run(scenario)
