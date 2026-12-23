"""Direction resolution layer for generated repertory-grid links.

IMPORTANT: the default ``WeightedScoreDirectionResolver`` implements a **test
version** heuristic for relation direction.  It is intentionally isolated from
ORM/API/service code so it can be replaced without touching storage, HTTP
contracts or the generation service.
"""

from collections.abc import Mapping
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

DIRECTION_HEURISTIC_IS_TEST_VERSION = True


@dataclass(frozen=True)
class DirectionRequest:
    element_a_id: str
    element_b_id: str
    profiles: Mapping[str, Mapping[str, float]]
    weights: Mapping[str, float]
    construct_ids: Sequence[str]


@dataclass(frozen=True)
class DirectionResult:
    source_element_id: str
    target_element_id: str
    uncertain: bool
    details: dict


class DirectionResolver(Protocol):
    def resolve(self, request: DirectionRequest) -> DirectionResult:
        ...


class WeightedScoreDirectionResolver:
    """Test-version heuristic: higher weighted score is the parent/source."""

    tie_epsilon = 1e-12

    def _score(self, element_id: str, request: DirectionRequest) -> float:
        profile = request.profiles.get(element_id, {})
        total = 0.0
        for construct_id in request.construct_ids:
            weight = float(request.weights.get(construct_id, 1.0))
            score = float(profile.get(construct_id, 0.0))
            total += weight * score
        return total

    def resolve(self, request: DirectionRequest) -> DirectionResult:
        score_a = self._score(request.element_a_id, request)
        score_b = self._score(request.element_b_id, request)
        margin = abs(score_a - score_b)

        if margin <= self.tie_epsilon:
            if request.element_a_id <= request.element_b_id:
                source_id, target_id = request.element_a_id, request.element_b_id
                source_score, target_score = score_a, score_b
            else:
                source_id, target_id = request.element_b_id, request.element_a_id
                source_score, target_score = score_b, score_a
            return DirectionResult(
                source_element_id=source_id,
                target_element_id=target_id,
                uncertain=True,
                details={
                    "source_score": source_score,
                    "target_score": target_score,
                    "margin": margin,
                    "reason": "tie",
                },
            )

        if score_a > score_b:
            source_id, target_id = request.element_a_id, request.element_b_id
            source_score, target_score = score_a, score_b
        else:
            source_id, target_id = request.element_b_id, request.element_a_id
            source_score, target_score = score_b, score_a

        return DirectionResult(
            source_element_id=source_id,
            target_element_id=target_id,
            uncertain=False,
            details={
                "source_score": source_score,
                "target_score": target_score,
                "margin": margin,
                "reason": "weighted_score",
            },
        )


default_resolver = WeightedScoreDirectionResolver()


def resolve_direction(
    request: DirectionRequest,
    resolver: DirectionResolver | None = None,
) -> DirectionResult:
    return (resolver or default_resolver).resolve(request)
