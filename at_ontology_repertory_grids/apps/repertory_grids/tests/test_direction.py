from django.test import SimpleTestCase

from at_ontology_repertory_grids.apps.repertory_grids.direction import (
    DirectionRequest,
    DirectionResult,
    WeightedScoreDirectionResolver,
    resolve_direction,
)


def _request(construct_ids, profiles, weights=None):
    return DirectionRequest(
        element_a_id="11111111-1111-1111-1111-111111111111",
        element_b_id="22222222-2222-2222-2222-222222222222",
        profiles=profiles,
        weights=weights or {construct_id: 1.0 for construct_id in construct_ids},
        construct_ids=construct_ids,
    )


class DirectionTest(SimpleTestCase):
    def test_weighted_score_selects_source_and_reports_details(self):
        construct_ids = ["k1", "k2", "k3", "k4"]
        profiles = {
            "11111111-1111-1111-1111-111111111111": {
                "k1": 35,
                "k2": 80,
                "k3": 30,
                "k4": 10,
            },
            "22222222-2222-2222-2222-222222222222": {
                "k1": 45,
                "k2": 85,
                "k3": 20,
                "k4": 10,
            },
        }
        weights = {"k1": 1.0, "k2": 2.0, "k3": 4.0, "k4": 4.0}
        result = resolve_direction(_request(construct_ids, profiles, weights))
        assert isinstance(result, DirectionResult)
        assert result.source_element_id == "11111111-1111-1111-1111-111111111111"
        assert result.target_element_id == "22222222-2222-2222-2222-222222222222"
        assert result.uncertain is False
        assert result.details == {
            "source_score": 355.0,
            "target_score": 335.0,
            "margin": 20.0,
            "reason": "weighted_score",
        }

    def test_weights_change_direction(self):
        construct_ids = ["k1", "k2"]
        profiles = {
            "11111111-1111-1111-1111-111111111111": {"k1": 100, "k2": 0},
            "22222222-2222-2222-2222-222222222222": {"k1": 0, "k2": 100},
        }
        first = resolve_direction(
            _request(construct_ids, profiles, {"k1": 1.0, "k2": 2.0})
        )
        second = resolve_direction(
            _request(construct_ids, profiles, {"k1": 2.0, "k2": 1.0})
        )
        assert first.source_element_id == "22222222-2222-2222-2222-222222222222"
        assert second.source_element_id == "11111111-1111-1111-1111-111111111111"

    def test_only_selected_constructs_affect_direction(self):
        profiles = {
            "11111111-1111-1111-1111-111111111111": {"k1": 60, "k2": 0},
            "22222222-2222-2222-2222-222222222222": {"k1": 40, "k2": 100},
        }
        selected = resolve_direction(_request(["k1"], profiles))
        all_constructs = resolve_direction(_request(["k2"], profiles))
        assert selected.source_element_id == "11111111-1111-1111-1111-111111111111"
        assert all_constructs.source_element_id == "22222222-2222-2222-2222-222222222222"

    def test_tie_uses_lexicographic_fallback_and_marks_uncertain(self):
        profiles = {
            "22222222-2222-2222-2222-222222222222": {"k1": 50},
            "11111111-1111-1111-1111-111111111111": {"k1": 50},
        }
        result = resolve_direction(_request(["k1"], profiles))
        assert result.source_element_id == "11111111-1111-1111-1111-111111111111"
        assert result.target_element_id == "22222222-2222-2222-2222-222222222222"
        assert result.uncertain is True
        assert result.details["reason"] == "tie"
        assert result.details["margin"] == 0.0

    def test_custom_resolver_can_replace_default(self):
        class StubResolver:
            def resolve(self, request):
                return DirectionResult(
                    source_element_id=request.element_b_id,
                    target_element_id=request.element_a_id,
                    uncertain=True,
                    details={"reason": "stub"},
                )

        profiles = {
            "11111111-1111-1111-1111-111111111111": {"k1": 100},
            "22222222-2222-2222-2222-222222222222": {"k1": 0},
        }
        result = resolve_direction(_request(["k1"], profiles), resolver=StubResolver())
        assert result.source_element_id == "22222222-2222-2222-2222-222222222222"
        assert result.details["reason"] == "stub"
        assert isinstance(WeightedScoreDirectionResolver(), WeightedScoreDirectionResolver)
