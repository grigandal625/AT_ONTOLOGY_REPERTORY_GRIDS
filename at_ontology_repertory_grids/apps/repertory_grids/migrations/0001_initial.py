# Generated manually for RepertoryGrids initial schema

import uuid

import django.db.models.deletion
from django.db import migrations
from django.db import models

from at_ontology_repertory_grids.apps.repertory_grids.models import default_intervals


class Migration(migrations.Migration):
    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="RepertoryGrid",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                        verbose_name="id",
                    ),
                ),
                ("ontology_id", models.UUIDField(db_index=True, verbose_name="ontology_id")),
                (
                    "scope_element_id",
                    models.UUIDField(db_index=True, verbose_name="scope_element_id"),
                ),
                (
                    "generated_at",
                    models.DateTimeField(blank=True, null=True, verbose_name="generated_at"),
                ),
                (
                    "results_stale",
                    models.BooleanField(default=False, verbose_name="results_stale"),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="created_at")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="updated_at")),
            ],
            options={
                "verbose_name": "repertory_grid",
                "verbose_name_plural": "repertory_grids",
                "ordering": ["created_at", "id"],
            },
        ),
        migrations.CreateModel(
            name="RepertoryGridModelSettings",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                        verbose_name="id",
                    ),
                ),
                (
                    "ontology_model_name",
                    models.CharField(
                        max_length=255, unique=True, verbose_name="ontology_model_name"
                    ),
                ),
                (
                    "intervals",
                    models.JSONField(default=default_intervals, verbose_name="intervals"),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="created_at")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="updated_at")),
            ],
            options={
                "verbose_name": "repertory_grid_model_settings",
                "verbose_name_plural": "repertory_grid_model_settings",
                "ordering": ["ontology_model_name"],
            },
        ),
        migrations.CreateModel(
            name="Construct",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                        verbose_name="id",
                    ),
                ),
                ("name", models.CharField(max_length=255, verbose_name="name")),
                (
                    "description",
                    models.TextField(blank=True, default="", verbose_name="description"),
                ),
                ("weight", models.FloatField(default=1.0, verbose_name="weight")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="created_at")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="updated_at")),
                (
                    "grid",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="constructs",
                        to="repertory_grids.repertorygrid",
                        verbose_name="grid",
                    ),
                ),
            ],
            options={
                "verbose_name": "construct",
                "verbose_name_plural": "constructs",
                "ordering": ["created_at", "id"],
            },
        ),
        migrations.CreateModel(
            name="ConstructScore",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                        verbose_name="id",
                    ),
                ),
                (
                    "element_id",
                    models.UUIDField(db_index=True, verbose_name="element_id"),
                ),
                ("value", models.FloatField(verbose_name="value")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="created_at")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="updated_at")),
                (
                    "construct",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="scores",
                        to="repertory_grids.construct",
                        verbose_name="construct",
                    ),
                ),
            ],
            options={
                "verbose_name": "construct_score",
                "verbose_name_plural": "construct_scores",
                "ordering": ["created_at", "id"],
            },
        ),
        migrations.CreateModel(
            name="GeneratedGridLink",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                        verbose_name="id",
                    ),
                ),
                (
                    "source_element_id",
                    models.UUIDField(db_index=True, verbose_name="source_element_id"),
                ),
                (
                    "target_element_id",
                    models.UUIDField(db_index=True, verbose_name="target_element_id"),
                ),
                (
                    "relation_role",
                    models.CharField(
                        choices=[
                            ("agregation", "agregation"),
                            ("association", "association"),
                            ("weak", "weak"),
                        ],
                        max_length=32,
                        verbose_name="relation_role",
                    ),
                ),
                (
                    "relationship_type_name",
                    models.CharField(max_length=255, verbose_name="relationship_type_name"),
                ),
                ("distance_percent", models.FloatField(verbose_name="distance_percent")),
                (
                    "direction_uncertain",
                    models.BooleanField(default=False, verbose_name="direction_uncertain"),
                ),
                (
                    "ontology_relationship_id",
                    models.UUIDField(db_index=True, verbose_name="ontology_relationship_id"),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="created_at")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="updated_at")),
                (
                    "grid",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="links",
                        to="repertory_grids.repertorygrid",
                        verbose_name="grid",
                    ),
                ),
            ],
            options={
                "verbose_name": "generated_grid_link",
                "verbose_name_plural": "generated_grid_links",
                "ordering": ["created_at", "id"],
            },
        ),
        migrations.AddConstraint(
            model_name="repertorygrid",
            constraint=models.UniqueConstraint(
                fields=("ontology_id", "scope_element_id"),
                name="unique_grid_per_scope",
            ),
        ),
        migrations.AddConstraint(
            model_name="construct",
            constraint=models.UniqueConstraint(
                fields=("grid", "name"),
                name="unique_construct_name_in_grid",
            ),
        ),
        migrations.AddConstraint(
            model_name="constructscore",
            constraint=models.UniqueConstraint(
                fields=("construct", "element_id"),
                name="unique_score_per_construct_element",
            ),
        ),
        migrations.AddConstraint(
            model_name="generatedgridlink",
            constraint=models.UniqueConstraint(
                fields=("grid", "source_element_id", "target_element_id"),
                name="unique_generated_link_pair",
            ),
        ),
    ]
