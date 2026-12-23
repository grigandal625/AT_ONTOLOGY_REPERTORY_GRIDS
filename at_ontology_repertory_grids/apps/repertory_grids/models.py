import uuid

from django.db import models
from django.utils.translation import gettext_lazy as _

from at_ontology_repertory_grids.apps.repertory_grids.enums import DEFAULT_INTERVALS
from at_ontology_repertory_grids.apps.repertory_grids.enums import (
    RELATION_ROLE_AGREGATION,
)
from at_ontology_repertory_grids.apps.repertory_grids.enums import (
    RELATION_ROLE_ASSOCIATION,
)
from at_ontology_repertory_grids.apps.repertory_grids.enums import (
    RELATION_ROLE_WEAK,
)


def default_intervals():
    return [dict(rule) for rule in DEFAULT_INTERVALS]


class RepertoryGrid(models.Model):
    id = models.UUIDField(
        primary_key=True, default=uuid.uuid4, editable=False, verbose_name=_("id")
    )
    ontology_id = models.UUIDField(db_index=True, verbose_name=_("ontology_id"))
    generated_at = models.DateTimeField(
        null=True, blank=True, verbose_name=_("generated_at")
    )
    results_stale = models.BooleanField(default=False, verbose_name=_("results_stale"))
    created_at = models.DateTimeField(auto_now_add=True, verbose_name=_("created_at"))
    updated_at = models.DateTimeField(auto_now=True, verbose_name=_("updated_at"))

    class Meta:
        verbose_name = _("repertory_grid")
        verbose_name_plural = _("repertory_grids")
        ordering = ["created_at", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["ontology_id"],
                name="unique_grid_per_ontology",
            )
        ]

    def __str__(self):
        return str(self.id)


class Construct(models.Model):
    id = models.UUIDField(
        primary_key=True, default=uuid.uuid4, editable=False, verbose_name=_("id")
    )
    name = models.CharField(max_length=255, verbose_name=_("name"))
    description = models.TextField(blank=True, default="", verbose_name=_("description"))
    weight = models.FloatField(default=1.0, verbose_name=_("weight"))
    created_at = models.DateTimeField(auto_now_add=True, verbose_name=_("created_at"))
    updated_at = models.DateTimeField(auto_now=True, verbose_name=_("updated_at"))

    class Meta:
        verbose_name = _("construct")
        verbose_name_plural = _("constructs")
        ordering = ["created_at", "id"]
        constraints = [
            models.UniqueConstraint(fields=["name"], name="unique_construct_name")
        ]

    def __str__(self):
        return self.name


class ConstructScore(models.Model):
    id = models.UUIDField(
        primary_key=True, default=uuid.uuid4, editable=False, verbose_name=_("id")
    )
    grid = models.ForeignKey(
        RepertoryGrid,
        on_delete=models.CASCADE,
        related_name="scores",
        verbose_name=_("grid"),
    )
    construct = models.ForeignKey(
        Construct,
        on_delete=models.CASCADE,
        related_name="scores",
        verbose_name=_("construct"),
    )
    element_id = models.UUIDField(db_index=True, verbose_name=_("element_id"))
    value = models.FloatField(verbose_name=_("value"))
    created_at = models.DateTimeField(auto_now_add=True, verbose_name=_("created_at"))
    updated_at = models.DateTimeField(auto_now=True, verbose_name=_("updated_at"))

    class Meta:
        verbose_name = _("construct_score")
        verbose_name_plural = _("construct_scores")
        ordering = ["created_at", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["grid", "construct", "element_id"],
                name="unique_score_per_grid_construct_element",
            )
        ]

    def __str__(self):
        return f"{self.grid_id} {self.construct_id} x {self.element_id}: {self.value}"


class GeneratedGridLink(models.Model):
    id = models.UUIDField(
        primary_key=True, default=uuid.uuid4, editable=False, verbose_name=_("id")
    )
    grid = models.ForeignKey(
        RepertoryGrid,
        on_delete=models.CASCADE,
        related_name="links",
        verbose_name=_("grid"),
    )
    source_element_id = models.UUIDField(
        db_index=True, verbose_name=_("source_element_id")
    )
    target_element_id = models.UUIDField(
        db_index=True, verbose_name=_("target_element_id")
    )
    relation_role = models.CharField(
        max_length=255,
        blank=True,
        default="",
        verbose_name=_("relation_role"),
    )
    relationship_type_name = models.CharField(
        max_length=255, verbose_name=_("relationship_type_name")
    )
    distance_percent = models.FloatField(verbose_name=_("distance_percent"))
    direction_uncertain = models.BooleanField(
        default=False, verbose_name=_("direction_uncertain")
    )
    ontology_relationship_id = models.UUIDField(
        db_index=True, verbose_name=_("ontology_relationship_id")
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name=_("created_at"))
    updated_at = models.DateTimeField(auto_now=True, verbose_name=_("updated_at"))

    class Meta:
        verbose_name = _("generated_grid_link")
        verbose_name_plural = _("generated_grid_links")
        ordering = ["created_at", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["grid", "source_element_id", "target_element_id"],
                name="unique_generated_link_pair",
            )
        ]

    def __str__(self):
        return f"{self.source_element_id} -> {self.target_element_id}"


class RepertoryGridModelSettings(models.Model):
    id = models.UUIDField(
        primary_key=True, default=uuid.uuid4, editable=False, verbose_name=_("id")
    )
    ontology_model_name = models.CharField(
        max_length=255, unique=True, verbose_name=_("ontology_model_name")
    )
    vertex_type_names = models.JSONField(
        default=list, verbose_name=_("vertex_type_names")
    )
    hierarchy_relationship_type_name = models.CharField(
        max_length=255,
        null=True,
        blank=True,
        default=None,
        verbose_name=_("hierarchy_relationship_type_name"),
    )
    intervals = models.JSONField(default=default_intervals, verbose_name=_("intervals"))
    created_at = models.DateTimeField(auto_now_add=True, verbose_name=_("created_at"))
    updated_at = models.DateTimeField(auto_now=True, verbose_name=_("updated_at"))

    class Meta:
        verbose_name = _("repertory_grid_model_settings")
        verbose_name_plural = _("repertory_grid_model_settings")
        ordering = ["ontology_model_name"]

    def __str__(self):
        return self.ontology_model_name
