from contextlib import contextmanager
from pathlib import Path
from unittest.mock import AsyncMock
from unittest.mock import patch

from asgiref.sync import async_to_sync
from django.core.management import call_command

from at_ontology import model_definitions
from at_ontology.apps.ontology_model.models import OntologyModel
from at_ontology_structure.apps.course_structure import service as structure_service

MODEL_DEFINITIONS = Path(model_definitions.__file__).resolve().parent


DEFAULT_COURSE_MODEL_NAME = "applied-course-discipline-types-v20_12_2026"
DEFAULT_COURSE_VERTEX_TYPE_NAMES = [
    "CourceDiscipline.vertex_types.Section",
    "CourceDiscipline.vertex_types.Subsection",
    "CourceDiscipline.vertex_types.Topic",
    "CourceDiscipline.vertex_types.Subtopic",
]
DEFAULT_HIERARCHY_TYPE_NAME = "CourceDiscipline.relationship_types.Hierarchy"


def load_test_models():
    call_command(
        "load_ontology_model", file=str(MODEL_DEFINITIONS / "normative-types.mdl.yaml")
    )
    call_command(
        "load_ontology_model",
        file=str(
            MODEL_DEFINITIONS / "applied-course-discipline-types-v20_12_2026.mdl.yaml"
        ),
    )
    return (
        OntologyModel.objects.get(name=DEFAULT_COURSE_MODEL_NAME),
        OntologyModel.objects.get(name="normative-types"),
    )


def create_test_model_settings(
    model_name: str = None,
    *,
    vertex_type_names=None,
    hierarchy_relationship_type_name=None,
    intervals=None,
):
    from at_ontology_repertory_grids.apps.repertory_grids import service

    data = {
        "ontology_model_name": model_name or DEFAULT_COURSE_MODEL_NAME,
        "vertex_type_names": (
            list(vertex_type_names)
            if vertex_type_names is not None
            else list(DEFAULT_COURSE_VERTEX_TYPE_NAMES)
        ),
        "hierarchy_relationship_type_name": hierarchy_relationship_type_name,
    }
    if intervals is not None:
        data["intervals"] = intervals
    return async_to_sync(service.create_model_setting)(data)


def create_test_ontology(name="Course", *, model=None, user_id=None, is_public=True):
    if model is None:
        model = OntologyModel.objects.get(
            name="applied-course-discipline-types-v20_12_2026"
        )
    return async_to_sync(structure_service.create_ontology)(
        {"name": name, "ontology_model_id": str(model.id), "is_public": is_public},
        user_id=user_id,
    )


def create_test_element(
    ontology_id, type_code="section", label=None, parent_id=None, user_id=1, name=None
):
    data = {"type": type_code, "label": label or type_code, "parent_id": parent_id}
    if name:
        data["name"] = name
    return async_to_sync(structure_service.create_element)(
        ontology_id, data, user_id=user_id
    )


@contextmanager
def auth_as(user_id: int, *, username: str = "test", is_superuser: bool = False):
    from at_ontology_repertory_grids.apps.repertory_grids import auth

    fake_component = object()
    user_data = {"id": user_id, "username": username, "is_superuser": is_superuser}
    with patch.object(
        auth, "get_component_from_request", return_value=fake_component
    ), patch.object(
        auth, "verify_token_with_component", new=AsyncMock(return_value=user_id)
    ), patch.object(
        auth,
        "get_user_data_with_component",
        new=AsyncMock(return_value=user_data),
    ):
        yield
