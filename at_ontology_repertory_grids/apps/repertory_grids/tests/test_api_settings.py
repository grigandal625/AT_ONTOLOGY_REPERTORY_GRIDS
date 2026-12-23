from django.test import TestCase
from rest_framework.test import APIClient

from at_ontology_repertory_grids.apps.repertory_grids.models import (
    RepertoryGridModelSettings,
)
from at_ontology_repertory_grids.apps.repertory_grids.tests.helpers import auth_as
from at_ontology_repertory_grids.apps.repertory_grids.tests.helpers import (
    load_test_models,
)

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


class ModelSettingsAPITest(TestCase):
    databases = {"default", "ontology", "structure"}

    @classmethod
    def setUpTestData(cls):
        cls.model, _ = load_test_models()

    def setUp(self):
        self.client = APIClient()
        self.url = "/api/repertory-grid-model-settings/"
        self.payload = {
            "ontology_model_name": self.model.name,
            "vertex_type_names": [
                "CourceDiscipline.vertex_types.Section",
                "CourceDiscipline.vertex_types.Topic",
            ],
            "hierarchy_relationship_type_name": HIERARCHY,
            "intervals": [
                {"min": 0, "max": 50, "relationship_type_name": HIERARCHY},
                {"min": 50, "max": 100, "relationship_type_name": WEAK},
            ],
        }

    def test_selectable_relationship_types_endpoint(self):
        response = self.client.get(
            f"/api/ontology-models/{self.model.id}/selectable-relationship-types/"
        )
        assert response.status_code == 200
        by_name = {item["name"]: item for item in response.json()}
        assert AG in by_name
        assert HIERARCHY in by_name
        assert COMPETENCE_TO_ELEMENT not in by_name
        assert by_name[AG]["label"]

    def test_defaults_endpoint(self):
        response = self.client.get(f"{self.url}defaults/")
        assert response.status_code == 200
        body = response.json()
        assert body["intervals"] == default_typed_intervals()
        assert body["hierarchy_relationship_type_name"] is None
        assert body["grids_count"] == 0
        assert "CourceDiscipline.vertex_types.Section" in body["vertex_type_names"]
        response = self.client.get(
            f"{self.url}defaults/", {"ontology_model_name": self.model.name}
        )
        assert response.status_code == 200
        body = response.json()
        assert body["vertex_type_names"] == [
            "CourceDiscipline.vertex_types.Section",
            "CourceDiscipline.vertex_types.Subsection",
            "CourceDiscipline.vertex_types.Topic",
            "CourceDiscipline.vertex_types.Subtopic",
        ]
        assert body["hierarchy_relationship_type_name"] is None
        intervals = body["intervals"]
        assert intervals[0]["relationship_type_name"] == AG
        assert intervals[1]["relationship_type_name"] == ASSOC
        assert intervals[2]["relationship_type_name"] == WEAK

    def test_settings_crud_requires_superuser(self):
        response = self.client.get(self.url)
        assert response.status_code == 200
        assert response.json() == []
        response = self.client.post(self.url, self.payload, format="json")
        assert response.status_code == 401
        with auth_as(42, is_superuser=False):
            response = self.client.post(
                self.url,
                self.payload,
                format="json",
                HTTP_AUTHORIZATION="Token tok",
            )
        assert response.status_code == 403
        with auth_as(42, is_superuser=True):
            response = self.client.post(
                self.url,
                self.payload,
                format="json",
                HTTP_AUTHORIZATION="Token tok",
            )
        assert response.status_code == 201
        settings = response.json()
        assert settings["ontology_model_name"] == self.model.name
        assert settings["vertex_type_names"] == self.payload["vertex_type_names"]
        assert settings["hierarchy_relationship_type_name"] == HIERARCHY
        assert settings["grids_count"] == 0
        assert settings["intervals"][0]["relationship_type_name"] == HIERARCHY
        settings_id = settings["id"]
        response = self.client.get(f"{self.url}{settings_id}/")
        assert response.status_code == 200
        assert response.json()["id"] == settings_id
        response = self.client.get(self.url)
        assert response.status_code == 200
        assert [item["id"] for item in response.json()] == [settings_id]

        with auth_as(42, is_superuser=True):
            response = self.client.put(
                f"{self.url}{settings_id}/",
                self.payload,
                format="json",
                HTTP_AUTHORIZATION="Token tok",
            )
        assert response.status_code == 405
        unauth_patch = self.client.patch(
            f"{self.url}{settings_id}/",
            {"intervals": self.payload["intervals"]},
            format="json",
        )
        assert unauth_patch.status_code == 401, unauth_patch.content
        with auth_as(42, is_superuser=False):
            assert (
                self.client.patch(
                    f"{self.url}{settings_id}/",
                    {"intervals": self.payload["intervals"]},
                    format="json",
                    HTTP_AUTHORIZATION="Token tok",
                ).status_code
                == 403
            )
        with auth_as(42, is_superuser=True):
            response = self.client.patch(
                f"{self.url}{settings_id}/",
                {
                    "intervals": [
                        {"min": 0, "max": 100, "relationship_type_name": WEAK}
                    ]
                },
                format="json",
                HTTP_AUTHORIZATION="Token tok",
            )
        assert response.status_code == 200
        assert response.json()["intervals"] == [
            {"min": 0.0, "max": 100.0, "relationship_type_name": WEAK}
        ]
        assert (
            self.client.delete(f"{self.url}{settings_id}/").status_code == 401
        )
        with auth_as(42, is_superuser=False):
            assert (
                self.client.delete(
                    f"{self.url}{settings_id}/",
                    HTTP_AUTHORIZATION="Token tok",
                ).status_code
                == 403
            )
        with auth_as(42, is_superuser=True):
            response = self.client.delete(
                f"{self.url}{settings_id}/", HTTP_AUTHORIZATION="Token tok"
            )
        assert response.status_code == 204
        assert RepertoryGridModelSettings.objects.count() == 0

    def test_settings_validation_and_duplicate(self):
        with auth_as(42, is_superuser=True):
            bad_intervals = [
                {"min": 0, "max": 80, "relationship_type_name": WEAK},
                {"min": 50, "max": 100, "relationship_type_name": WEAK},
            ]
            response = self.client.post(
                self.url,
                {
                    "ontology_model_name": "bad-model",
                    "vertex_type_names": ["AnyType"],
                    "intervals": bad_intervals,
                },
                format="json",
                HTTP_AUTHORIZATION="Token tok",
            )
            assert response.status_code == 400
            assert (
                self.client.post(
                    self.url,
                    {
                        "ontology_model_name": "bad-model",
                        "vertex_type_names": ["AnyType"],
                        "intervals": [],
                    },
                    format="json",
                    HTTP_AUTHORIZATION="Token tok",
                ).status_code
                == 400
            )
            response = self.client.post(
                self.url,
                {
                    "ontology_model_name": self.model.name,
                    "vertex_type_names": [
                        "CourceDiscipline.vertex_types.Section"
                    ],
                    "intervals": [
                        {
                            "min": 0,
                            "max": 100,
                            "relationship_type_name": COMPETENCE_TO_ELEMENT,
                        }
                    ],
                },
                format="json",
                HTTP_AUTHORIZATION="Token tok",
            )
            assert response.status_code == 400
            response = self.client.post(
                self.url,
                {
                    "ontology_model_name": self.model.name,
                    "vertex_type_names": ["missing.vertex-type"],
                    "intervals": self.payload["intervals"],
                },
                format="json",
                HTTP_AUTHORIZATION="Token tok",
            )
            assert response.status_code == 400
            response = self.client.post(
                self.url,
                {
                    "ontology_model_name": self.model.name,
                    "intervals": self.payload["intervals"],
                },
                format="json",
                HTTP_AUTHORIZATION="Token tok",
            )
            assert response.status_code == 400
            response = self.client.post(
                self.url,
                self.payload,
                format="json",
                HTTP_AUTHORIZATION="Token tok",
            )
            assert response.status_code == 201
            response = self.client.post(
                self.url,
                self.payload,
                format="json",
                HTTP_AUTHORIZATION="Token tok",
            )
            assert response.status_code == 409
