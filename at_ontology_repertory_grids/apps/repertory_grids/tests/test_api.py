from django.test import TestCase
from rest_framework.test import APIClient

from at_ontology_structure.apps.course_structure import service as structure_service
from at_ontology_repertory_grids.apps.repertory_grids.tests.helpers import (
    DEFAULT_HIERARCHY_TYPE_NAME,
)
from at_ontology_repertory_grids.apps.repertory_grids.tests.helpers import (
    create_test_element,
)
from at_ontology_repertory_grids.apps.repertory_grids.tests.helpers import (
    auth_as,
)
from at_ontology_repertory_grids.apps.repertory_grids.tests.helpers import (
    create_test_model_settings,
)
from at_ontology_repertory_grids.apps.repertory_grids.tests.helpers import (
    create_test_ontology,
)
from at_ontology_repertory_grids.apps.repertory_grids.models import (
    RepertoryGridModelSettings,
)
from at_ontology_repertory_grids.apps.repertory_grids.tests.helpers import (
    load_test_models,
)


class APITestCase(TestCase):
    databases = {"default", "ontology", "structure"}

    @classmethod
    def setUpTestData(cls):
        cls.model, cls.normative_model = load_test_models()

    def setUp(self):
        self.client = APIClient()
        self.ontology = create_test_ontology("ApiCourse")
        self.ontology_id = self.ontology["id"]
        self.root = create_test_element(
            self.ontology_id, "section", "Section", name="api_root"
        )
        self.sub1 = create_test_element(
            self.ontology_id,
            "subsection",
            "Sub1",
            parent_id=self.root["id"],
            name="api_sub1",
        )
        self.t1 = create_test_element(
            self.ontology_id,
            "topic",
            "T1",
            parent_id=self.sub1["id"],
            name="api_t1",
        )
        self.t2 = create_test_element(
            self.ontology_id,
            "topic",
            "T2",
            parent_id=self.sub1["id"],
            name="api_t2",
        )
        create_test_model_settings(
            self.model.name,
            hierarchy_relationship_type_name=DEFAULT_HIERARCHY_TYPE_NAME,
        )

    def test_schema_endpoints(self):
        response = self.client.get("/api/schema/")
        assert response.status_code == 200
        assert self.client.get("/api/swagger/").status_code == 200
        assert self.client.get("/api/redoc/").status_code == 200

    def test_models_and_ontologies_read_endpoints(self):
        response = self.client.get("/api/ontology-models/")
        assert response.status_code == 200
        by_name = {item["name"]: item for item in response.json()}
        assert by_name[self.model.name]["compatible"] is True
        assert by_name["normative-types"]["compatible"] is False
        response = self.client.get("/api/ontology-models/?compatible=true")
        assert response.status_code == 200
        names = [item["name"] for item in response.json()]
        assert self.model.name in names
        assert "normative-types" not in names

        response = self.client.get(
            f"/api/ontology-models/{self.model.id}/vertex-types/"
        )
        assert response.status_code == 200
        assert "CourceDiscipline.vertex_types.Section" in response.json()
        response = self.client.get(
            f"/api/ontology-models/{self.model.id}/relationship-types/"
        )
        assert response.status_code == 200
        assert (
            "CourceDiscipline.relationship_types.Agregation"
            in response.json()
        )
        response = self.client.get(
            f"/api/ontology-models/{self.model.id}/properties/",
            {"type_name": "CourceDiscipline.vertex_types.CourseElement"},
        )
        assert response.status_code == 200
        assert response.json() == ["questions"]
        assert (
            self.client.get(
                f"/api/ontology-models/{self.model.id}/properties/"
            ).status_code
            == 400
        )

        response = self.client.get("/api/ontologies/")
        assert response.status_code == 200
        body = response.json()
        assert [item["id"] for item in body["public"]] == [self.ontology_id]
        assert body["personal"] == []
        response = self.client.get(
            f"/api/ontologies/?models={self.model.name},normative-types"
        )
        assert response.status_code == 200
        assert [item["id"] for item in response.json()["public"]] == [
            self.ontology_id
        ]
        assert (
            self.client.get("/api/ontologies/?models=missing-model").status_code
            == 400
        )
        response = self.client.get(f"/api/ontologies/{self.ontology_id}/")
        assert response.status_code == 200
        assert response.json()["id"] == self.ontology_id
        response = self.client.get(
            f"/api/ontologies/{self.ontology_id}/tree/"
        )
        assert response.status_code == 200
        assert response.json()["tree"][0]["id"] == self.root["id"]

    def test_full_ontology_grid_flow(self):
        response = self.client.post(
            f"/api/ontologies/{self.ontology_id}/grids/",
            {},
            format="json",
        )
        assert response.status_code == 201
        grid = response.json()
        assert "scope_element_id" not in grid
        assert "scope_element" not in grid
        assert [item["id"] for item in grid["elements"]] == [
            self.root["id"],
            self.sub1["id"],
            self.t1["id"],
            self.t2["id"],
        ]
        grid_id = grid["id"]
        assert (
            self.client.post(
                f"/api/ontologies/{self.ontology_id}/grids/",
                {},
                format="json",
            ).status_code
            == 409
        )
        response = self.client.get(f"/api/ontologies/{self.ontology_id}/grids/")
        assert response.status_code == 200
        by_id = {item["id"]: item for item in response.json()}
        assert "scope_element_id" not in by_id[grid_id]
        assert "scope_element" not in by_id[grid_id]
        construct = self.client.post(
            "/api/constructs/", {"name": "FullAPIK"}, format="json"
        )
        assert construct.status_code == 201
        construct_id = construct.json()["id"]
        response = self.client.post(
            f"/api/ontologies/{self.ontology_id}/grids/{grid_id}/scores/",
            {
                "scores": [
                    {
                        "construct_id": construct_id,
                        "element_id": self.root["id"],
                        "value": 10,
                    }
                ]
            },
            format="json",
        )
        assert response.status_code == 200
        assert response.json()[0]["element_id"] == self.root["id"]

    def test_settings_vertex_types_patch_removes_excluded_scores(self):
        grid = self.client.post(
            f"/api/ontologies/{self.ontology_id}/grids/",
            {},
            format="json",
        ).json()
        construct = self.client.post(
            "/api/constructs/", {"name": "PatchCleanupK"}, format="json"
        ).json()
        response = self.client.post(
            f"/api/ontologies/{self.ontology_id}/grids/{grid['id']}/scores/",
            {
                "scores": [
                    {
                        "construct_id": construct["id"],
                        "element_id": self.root["id"],
                        "value": 10,
                    },
                    {
                        "construct_id": construct["id"],
                        "element_id": self.t1["id"],
                        "value": 90,
                    },
                ]
            },
            format="json",
        )
        assert response.status_code == 200
        settings = RepertoryGridModelSettings.objects.get(
            ontology_model_name=self.model.name
        )
        with auth_as(42, is_superuser=True):
            response = self.client.patch(
                f"/api/repertory-grid-model-settings/{settings.id}/",
                {
                    "vertex_type_names": [
                        "CourceDiscipline.vertex_types.Section"
                    ]
                },
                format="json",
                HTTP_AUTHORIZATION="Token tok",
            )
        assert response.status_code == 200
        assert response.json()["vertex_type_names"] == [
            "CourceDiscipline.vertex_types.Section"
        ]
        detail = self.client.get(
            f"/api/ontologies/{self.ontology_id}/grids/{grid['id']}/"
        )
        assert detail.status_code == 200
        body = detail.json()
        assert [item["id"] for item in body["elements"]] == [self.root["id"]]
        assert [item["element_id"] for item in body["scores"]] == [
            self.root["id"]
        ]
        assert body["results_stale"] is True

    def test_grid_operations_require_settings(self):
        response = self.client.post(
            f"/api/ontologies/{self.ontology_id}/grids/",
            {},
            format="json",
        )
        assert response.status_code == 201
        grid_id = response.json()["id"]
        RepertoryGridModelSettings.objects.all().delete()
        response = self.client.get(f"/api/ontologies/{self.ontology_id}/")
        assert response.status_code == 200
        body = response.json()
        assert body["ontology_model_name"] == self.model.name
        assert body["settings_configured"] is False
        assert body["elements_count"] == 4
        response = self.client.post(
            f"/api/ontologies/{self.ontology_id}/grids/",
            {},
            format="json",
        )
        assert response.status_code == 409
        assert response.json()["code"] == "model_settings_required"
        base = f"/api/ontologies/{self.ontology_id}/grids/{grid_id}"
        response = self.client.get(f"{base}/")
        assert response.status_code == 409
        assert response.json()["code"] == "model_settings_required"
        response = self.client.post(f"{base}/scores/", {"scores": []}, format="json")
        assert response.status_code == 409
        assert response.json()["code"] == "model_settings_required"
        response = self.client.post(f"{base}/generate/", {}, format="json")
        assert response.status_code == 409
        assert response.json()["code"] == "model_settings_required"
        assert (
            self.client.get(f"/api/ontologies/{self.ontology_id}/grids/").status_code
            == 200
        )
        assert self.client.delete(f"{base}/").status_code == 204

    def test_grid_operations_invalid_stored_settings(self):
        response = self.client.post(
            f"/api/ontologies/{self.ontology_id}/grids/",
            {},
            format="json",
        )
        grid_id = response.json()["id"]
        RepertoryGridModelSettings.objects.all().update(
            vertex_type_names=["missing.vertex-type"]
        )
        response = self.client.get(
            f"/api/ontologies/{self.ontology_id}/grids/{grid_id}/"
        )
        assert response.status_code == 409
        assert response.json()["code"] == "model_settings_invalid"

    def test_grid_construct_score_generate_and_delete_flow(self):
        response = self.client.post(
            f"/api/ontologies/{self.ontology_id}/grids/",
            {},
            format="json",
        )
        assert response.status_code == 201
        grid = response.json()
        assert [item["id"] for item in grid["elements"]] == [
            self.root["id"],
            self.sub1["id"],
            self.t1["id"],
            self.t2["id"],
        ]
        assert grid["results_stale"] is False
        grid_id = grid["id"]
        grid_url = f"/api/ontologies/{self.ontology_id}/grids/{grid_id}/"

        assert (
            self.client.post(
                f"/api/ontologies/{self.ontology_id}/grids/",
                {},
                format="json",
            ).status_code
            == 409
        )
        response = self.client.get(f"/api/ontologies/{self.ontology_id}/grids/")
        assert response.status_code == 200
        assert [item["id"] for item in response.json()] == [grid_id]
        assert "scope_element_id" not in response.json()[0]
        assert self.client.get(grid_url).status_code == 200

        constructs_url = "/api/constructs/"
        response = self.client.post(
            constructs_url,
            {"name": "K1", "weight": 2, "description": "First"},
            format="json",
        )
        assert response.status_code == 201
        construct = response.json()
        assert construct["name"] == "K1"
        assert construct["weight"] == 2.0
        assert construct["description"] == "First"
        response = self.client.post(
            constructs_url,
            {"name": "K2"},
            format="json",
        )
        assert response.status_code == 201
        construct2 = response.json()
        assert construct2["weight"] == 1.0
        assert (
            self.client.post(
                constructs_url, {"name": "K1"}, format="json"
            ).status_code
            == 409
        )
        assert (
            self.client.post(
                constructs_url, {"name": " "}, format="json"
            ).status_code
            == 400
        )
        assert (
            self.client.post(
                constructs_url, {"name": "K3", "weight": 0}, format="json"
            ).status_code
            == 400
        )
        response = self.client.get(constructs_url)
        assert response.status_code == 200
        assert [item["id"] for item in response.json()] == [
            construct["id"],
            construct2["id"],
        ]
        construct_url = f"{constructs_url}{construct['id']}/"
        response = self.client.patch(
            construct_url, {"weight": 3, "name": "K1-new"}, format="json"
        )
        assert response.status_code == 200
        assert response.json()["weight"] == 3.0
        assert response.json()["name"] == "K1-new"
        assert (
            self.client.put(
                construct_url, {"name": "K1-put"}, format="json"
            ).status_code
            == 405
        )

        scores_url = f"{grid_url}scores/"
        scores_payload = {
            "scores": [
                {
                    "construct_id": construct["id"],
                    "element_id": self.t1["id"],
                    "value": 50,
                },
                {
                    "construct_id": construct2["id"],
                    "element_id": self.t1["id"],
                    "value": 100,
                },
            ]
        }
        response = self.client.post(scores_url, scores_payload, format="json")
        assert response.status_code == 200
        saved_scores = response.json()
        assert len(saved_scores) == 2
        assert (
            self.client.post(
                scores_url,
                {
                    "scores": [
                        {
                            "construct_id": construct["id"],
                            "element_id": self.t1["id"],
                            "value": 101,
                        }
                    ]
                },
                format="json",
            ).status_code
            == 400
        )
        assert (
            self.client.post(
                scores_url, {"scores": "bad"}, format="json"
            ).status_code
            == 400
        )
        response = self.client.get(scores_url)
        assert response.status_code == 200
        assert len(response.json()) == 2
        score_url = f"{scores_url}{saved_scores[0]['id']}/"
        assert self.client.delete(score_url).status_code == 204
        assert self.client.delete(score_url).status_code == 404

        generate_url = f"{grid_url}generate/"
        response = self.client.post(
            generate_url,
            {"construct_ids": [construct["id"], construct2["id"]]},
            format="json",
        )
        assert response.status_code == 409
        body = response.json()
        assert body["code"] == "missing_scores"
        assert body["missing_count"] == 7
        assert body["missing"] == [
            {"construct_id": construct["id"], "element_id": self.root["id"]},
            {"construct_id": construct["id"], "element_id": self.sub1["id"]},
            {"construct_id": construct["id"], "element_id": self.t1["id"]},
            {"construct_id": construct["id"], "element_id": self.t2["id"]},
            {"construct_id": construct2["id"], "element_id": self.root["id"]},
            {"construct_id": construct2["id"], "element_id": self.sub1["id"]},
            {"construct_id": construct2["id"], "element_id": self.t2["id"]},
        ]
        response = self.client.post(
            generate_url,
            {
                "construct_ids": [construct["id"], construct2["id"]],
                "confirm_missing": True,
                "default_value": 25,
            },
            format="json",
        )
        assert response.status_code == 200
        generated = response.json()
        assert generated["construct_ids"] == [construct["id"], construct2["id"]]
        assert generated["pairs_total"] == 1
        assert generated["links_count"] == 1
        assert generated["missing_filled"] == 7
        assert generated["links"][0]["source_element_id"] == self.t1["id"]
        assert generated["links"][0]["target_element_id"] == self.t2["id"]
        assert generated["links"][0]["relation_role"] == "weak"
        assert (
            self.client.get(f"{grid_url}links/").json()
            == generated["links"]
        )
        assert self.client.put(generate_url, {}, format="json").status_code == 405
        assert (
            self.client.patch(
                grid_url, {"results_stale": False}, format="json"
            ).status_code
            == 405
        )
        assert (
            self.client.delete(construct_url).status_code == 204
        )
        assert self.client.delete(grid_url).status_code == 204
        assert self.client.get(grid_url).status_code == 404
