from django.db import migrations
from django.db import models
import django.db.models.deletion
import uuid


def copy_score_grids(apps, schema_editor):
    Construct = apps.get_model("repertory_grids", "Construct")
    ConstructScore = apps.get_model("repertory_grids", "ConstructScore")
    for score in ConstructScore.objects.select_related("construct"):
        construct = Construct.objects.get(pk=score.construct_id)
        if getattr(construct, "grid_id", None) and score.grid_id is None:
            score.grid_id = construct.grid_id
            score.save(update_fields=["grid_id"])


def deduplicate_construct_names(apps, schema_editor):
    Construct = apps.get_model("repertory_grids", "Construct")
    seen = {}
    for construct in Construct.objects.order_by("created_at", "id"):
        base = construct.name
        count = seen.get(base, 0)
        if count:
            construct.name = f"{base} ({count + 1})"
            construct.save(update_fields=["name"])
        seen[base] = count + 1


def reverse_noop(apps, schema_editor):
    pass


class Migration(migrations.Migration):
    dependencies = [
        ("repertory_grids", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="constructscore",
            name="grid",
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="scores",
                to="repertory_grids.repertorygrid",
                verbose_name="grid",
            ),
        ),
        migrations.RunPython(copy_score_grids, reverse_noop),
        migrations.RemoveConstraint(
            model_name="constructscore",
            name="unique_score_per_construct_element",
        ),
        migrations.AlterField(
            model_name="constructscore",
            name="grid",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="scores",
                to="repertory_grids.repertorygrid",
                verbose_name="grid",
            ),
        ),
        migrations.RemoveConstraint(
            model_name="construct",
            name="unique_construct_name_in_grid",
        ),
        migrations.RemoveField(
            model_name="construct",
            name="grid",
        ),
        migrations.RunPython(
            deduplicate_construct_names, migrations.RunPython.noop
        ),
        migrations.AddConstraint(
            model_name="construct",
            constraint=models.UniqueConstraint(
                fields=("name",), name="unique_construct_name"
            ),
        ),
        migrations.AddConstraint(
            model_name="constructscore",
            constraint=models.UniqueConstraint(
                fields=("grid", "construct", "element_id"),
                name="unique_score_per_grid_construct_element",
            ),
        ),
    ]
