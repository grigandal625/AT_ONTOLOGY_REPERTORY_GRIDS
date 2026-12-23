from django.test import SimpleTestCase
from rest_framework.exceptions import APIException

from at_ontology_repertory_grids.utils.mixins import ComponentMixin


class ComponentMixinTest(SimpleTestCase):
    def test_component_resolved_by_name_and_first(self):
        component = object()
        view = ComponentMixin()
        view.request = type(
            "Request",
            (),
            {"scope": {"components": {"ATOntologyRepertoryGrids": component}}},
        )()
        view.component_name = "ATOntologyRepertoryGrids"
        assert view.component is component
        view.component_name = None
        assert view.component is component

    def test_missing_component_raises_api_exception(self):
        view = ComponentMixin()
        view.request = type("Request", (), {"scope": {"components": {}}})()
        with self.assertRaises(APIException):
            _ = view.component
