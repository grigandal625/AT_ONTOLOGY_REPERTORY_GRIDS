from adrf.routers import DefaultRouter
from django.urls import include
from django.urls import path

from at_ontology_repertory_grids.apps.repertory_grids.views import ConstructViewSet
from at_ontology_repertory_grids.apps.repertory_grids.views import (
    OntologyModelViewSet,
)
from at_ontology_repertory_grids.apps.repertory_grids.views import OntologyViewSet
from at_ontology_repertory_grids.apps.repertory_grids.views import (
    RepertoryGridModelSettingsViewSet,
)
from at_ontology_repertory_grids.apps.repertory_grids.views import (
    RepertoryGridViewSet,
)
from at_ontology_repertory_grids.apps.repertory_grids.views import ScoreViewSet

router = DefaultRouter()
router.register(r"ontology-models", OntologyModelViewSet, basename="ontology-models")
router.register(r"ontologies", OntologyViewSet, basename="ontologies")
router.register(r"constructs", ConstructViewSet, basename="constructs")
router.register(
    r"repertory-grid-model-settings",
    RepertoryGridModelSettingsViewSet,
    basename="repertory-grid-model-settings",
)

grid_list_view = RepertoryGridViewSet.as_view(
    {"get": "alist", "post": "acreate"}
)
grid_detail_view = RepertoryGridViewSet.as_view(
    {"get": "aretrieve", "delete": "adestroy"}
)
grid_generate_view = RepertoryGridViewSet.as_view({"post": "generate"})
grid_links_view = RepertoryGridViewSet.as_view({"get": "links"})

score_list_view = ScoreViewSet.as_view({"get": "alist", "post": "bulk_upsert"})
score_detail_view = ScoreViewSet.as_view({"delete": "adestroy"})

urlpatterns = [
    path(
        "ontologies/<uuid:ontology_pk>/grids/",
        grid_list_view,
        name="grid-list",
    ),
    path(
        "ontologies/<uuid:ontology_pk>/grids/<uuid:pk>/",
        grid_detail_view,
        name="grid-detail",
    ),
    path(
        "ontologies/<uuid:ontology_pk>/grids/<uuid:pk>/generate/",
        grid_generate_view,
        name="grid-generate",
    ),
    path(
        "ontologies/<uuid:ontology_pk>/grids/<uuid:pk>/links/",
        grid_links_view,
        name="grid-links",
    ),
    path(
        "ontologies/<uuid:ontology_pk>/grids/<uuid:grid_pk>/scores/",
        score_list_view,
        name="score-list",
    ),
    path(
        "ontologies/<uuid:ontology_pk>/grids/<uuid:grid_pk>/scores/<uuid:pk>/",
        score_detail_view,
        name="score-detail",
    ),
    path("", include(router.urls)),
]
