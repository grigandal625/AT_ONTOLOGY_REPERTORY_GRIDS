from asgiref.sync import async_to_sync
from unittest.mock import AsyncMock
from unittest.mock import patch

from django.test import TestCase
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.test import APIClient

from at_ontology_repertory_grids.apps.repertory_grids import service
from at_ontology_repertory_grids.apps.repertory_grids.tests.helpers import auth_as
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
from at_ontology_structure.apps.course_structure.exceptions import ServiceUnavailable


class APIAuthTest(TestCase):
    databases = {"default", "ontology", "structure"}

    @classmethod
    def setUpTestData(cls):
        cls.model, _ = load_test_models()

    def setUp(self):
        self.client = APIClient()
        self.public = create_test_ontology("AuthApiPublic")
        self.public_section = create_test_element(
            self.public["id"], "section", "PublicSection", user_id=1
        )
        self.public_topic = create_test_element(
            self.public["id"],
            "topic",
            "PublicTopic",
            parent_id=self.public_section["id"],
            user_id=1,
        )
        self.personal = create_test_ontology(
            "AuthApiPersonal", user_id=42, is_public=False
        )
        self.personal_section = create_test_element(
            self.personal["id"],
            "section",
            "PersonalSection",
            user_id=42,
        )
        self.personal_topic1 = create_test_element(
            self.personal["id"],
            "topic",
            "PersonalTopic1",
            parent_id=self.personal_section["id"],
            user_id=42,
        )
        self.personal_topic2 = create_test_element(
            self.personal["id"],
            "topic",
            "PersonalTopic2",
            parent_id=self.personal_section["id"],
            user_id=42,
        )
        create_test_model_settings(
            self.model.name,
            hierarchy_relationship_type_name=DEFAULT_HIERARCHY_TYPE_NAME,
        )
        self.personal_grid = async_to_sync(service.create_grid)(
            self.personal["id"],
            {},
            user_id=42,
        )
        self.personal_construct = async_to_sync(service.create_construct)(
            {"name": "PersonalK"}
        )

    def test_invalid_token_401_and_authworker_unavailable_503(self):
        with patch(
            "at_ontology_repertory_grids.apps.repertory_grids.auth.get_component_from_request",
            return_value=object(),
        ), patch(
            "at_ontology_repertory_grids.apps.repertory_grids.auth.verify_token_with_component",
            new=AsyncMock(side_effect=AuthenticationFailed("bad")),
        ):
            response = self.client.get(
                "/api/ontologies/", HTTP_AUTHORIZATION="Token bad"
            )
        assert response.status_code == 401
        with patch(
            "at_ontology_repertory_grids.apps.repertory_grids.auth.get_component_from_request",
            return_value=object(),
        ), patch(
            "at_ontology_repertory_grids.apps.repertory_grids.auth.verify_token_with_component",
            new=AsyncMock(side_effect=ServiceUnavailable("down")),
        ):
            response = self.client.get(
                "/api/ontologies/", HTTP_AUTHORIZATION="Token tok"
            )
        assert response.status_code == 503
        with patch(
            "at_ontology_repertory_grids.apps.repertory_grids.auth.get_component_from_request",
            side_effect=ServiceUnavailable("missing component"),
        ):
            response = self.client.get(
                "/api/ontologies/", HTTP_AUTHORIZATION="Token tok"
            )
        assert response.status_code == 503

    def test_personal_ontology_access_boundary_for_grid_endpoints(self):
        base = f"/api/ontologies/{self.personal['id']}"
        grid_url = f"{base}/grids/{self.personal_grid['id']}/"
        anonymous_gets = [
            f"{base}/",
            f"{base}/tree/",
            f"{base}/grids/",
            grid_url,
            f"{grid_url}links/",
            f"{grid_url}scores/",
        ]
        for url in anonymous_gets:
            assert self.client.get(url).status_code == 404, url
        anonymous_writes = [
            self.client.post(
                f"{base}/grids/",
                {},
                format="json",
            ),
            self.client.post(
                f"{grid_url}scores/",
                {
                    "scores": [
                        {
                            "construct_id": self.personal_construct["id"],
                            "element_id": self.personal_topic1["id"],
                            "value": 1,
                        }
                    ]
                },
                format="json",
            ),
            self.client.post(f"{grid_url}generate/", {}, format="json"),
            self.client.delete(grid_url),
        ]
        for response in anonymous_writes:
            assert response.status_code == 401, response.content

        with auth_as(7):
            for url in anonymous_gets:
                response = self.client.get(url, HTTP_AUTHORIZATION="Token tok")
                assert response.status_code == 404, url
            for response in [
                self.client.post(
                    f"{base}/grids/",
                    {},
                    format="json",
                    HTTP_AUTHORIZATION="Token tok",
                ),
                self.client.post(
                    f"{grid_url}scores/",
                    {
                        "scores": [
                            {
                                "construct_id": self.personal_construct["id"],
                                "element_id": self.personal_topic1["id"],
                                "value": 1,
                            }
                        ]
                    },
                    format="json",
                    HTTP_AUTHORIZATION="Token tok",
                ),
                self.client.post(
                    f"{grid_url}generate/",
                    {},
                    format="json",
                    HTTP_AUTHORIZATION="Token tok",
                ),
                self.client.delete(grid_url, HTTP_AUTHORIZATION="Token tok"),
            ]:
                assert response.status_code == 404, response.content

        with auth_as(42):
            assert (
                self.client.get(f"{base}/", HTTP_AUTHORIZATION="Token tok").status_code
                == 200
            )
            assert self.client.get(f"{base}/grids/", HTTP_AUTHORIZATION="Token tok").status_code == 200
            response = self.client.post(
                f"{grid_url}scores/",
                {
                    "scores": [
                        {
                            "construct_id": self.personal_construct["id"],
                            "element_id": self.personal_section["id"],
                            "value": 0,
                        },
                        {
                            "construct_id": self.personal_construct["id"],
                            "element_id": self.personal_topic1["id"],
                            "value": 0,
                        },
                        {
                            "construct_id": self.personal_construct["id"],
                            "element_id": self.personal_topic2["id"],
                            "value": 100,
                        },
                    ]
                },
                format="json",
                HTTP_AUTHORIZATION="Token tok",
            )
            assert response.status_code == 200
            assert (
                self.client.post(
                    f"{grid_url}generate/",
                    {"construct_ids": [self.personal_construct["id"]]},
                    format="json",
                    HTTP_AUTHORIZATION="Token tok",
                ).status_code
                == 200
            )
            assert self.client.get(
                f"{base}/tree/", HTTP_AUTHORIZATION="Token tok"
            ).status_code == 200
            response = self.client.get(
                "/api/ontologies/", HTTP_AUTHORIZATION="Token tok"
            )
            assert response.status_code == 200
            assert [item["id"] for item in response.json()["personal"]] == [
                self.personal["id"]
            ]

    def test_public_ontology_grid_accessible_anonymously(self):
        response = self.client.post(
            f"/api/ontologies/{self.public['id']}/grids/",
            {},
            format="json",
        )
        assert response.status_code == 201
        grid_id = response.json()["id"]
        assert (
            self.client.get(
                f"/api/ontologies/{self.public['id']}/grids/{grid_id}/"
            ).status_code
            == 200
        )
        response = self.client.get("/api/constructs/")
        assert response.status_code == 200
        assert [item["id"] for item in response.json()] == [
            self.personal_construct["id"]
        ]
        response = self.client.post(
            "/api/constructs/", {"name": "PublicK"}, format="json"
        )
        assert response.status_code == 201
        construct_url = f"/api/constructs/{response.json()['id']}/"
        assert self.client.patch(
            construct_url, {"weight": 2}, format="json"
        ).status_code == 200
        assert self.client.delete(construct_url).status_code == 204
        construct = self.client.post(
            f"/api/ontologies/{self.public['id']}/grids/{grid_id}/scores/",
            {
                "scores": [
                    {
                        "construct_id": self.personal_construct["id"],
                        "element_id": self.public_topic["id"],
                        "value": 10,
                    }
                ]
            },
            format="json",
        )
        assert construct.status_code == 200
