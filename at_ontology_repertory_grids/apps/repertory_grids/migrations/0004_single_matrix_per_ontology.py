from django.db import migrations
from django.db import models


def merge_grids_per_ontology(apps, schema_editor):
    RepertoryGrid = apps.get_model("repertory_grids", "RepertoryGrid")
    ConstructScore = apps.get_model("repertory_grids", "ConstructScore")
    GeneratedGridLink = apps.get_model("repertory_grids", "GeneratedGridLink")

    ontology_ids = list(
        RepertoryGrid.objects.values_list("ontology_id", flat=True).distinct()
    )
    for ontology_id in ontology_ids:
        grids = list(
            RepertoryGrid.objects.filter(ontology_id=ontology_id).order_by(
                "created_at", "id"
            )
        )
        if not grids:
            continue
        canonical = next(
            (grid for grid in grids if grid.scope_element_id is None), grids[0]
        )
        changed = False
        for grid in grids:
            if grid.id == canonical.id:
                continue
            for score in ConstructScore.objects.filter(grid_id=grid.id):
                conflict = ConstructScore.objects.filter(
                    grid_id=canonical.id,
                    construct_id=score.construct_id,
                    element_id=score.element_id,
                ).exists()
                if conflict:
                    score.delete()
                else:
                    score.grid_id = canonical.id
                    score.save(update_fields=["grid_id"])
                    changed = True
            for link in GeneratedGridLink.objects.filter(grid_id=grid.id):
                conflict = GeneratedGridLink.objects.filter(
                    grid_id=canonical.id,
                    source_element_id=link.source_element_id,
                    target_element_id=link.target_element_id,
                ).exists() or GeneratedGridLink.objects.filter(
                    grid_id=canonical.id,
                    source_element_id=link.target_element_id,
                    target_element_id=link.source_element_id,
                ).exists()
                if conflict:
                    link.delete()
                else:
                    link.grid_id = canonical.id
                    link.save(update_fields=["grid_id"])
                    changed = True
            grid.delete()
        if changed:
            canonical.results_stale = True
            canonical.save(update_fields=["results_stale"])


class Migration(migrations.Migration):
    dependencies = [
        ("repertory_grids", "0003_full_ontology_grid"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="repertorygrid",
            name="unique_grid_per_scope",
        ),
        migrations.RemoveConstraint(
            model_name="repertorygrid",
            name="unique_full_grid_per_ontology",
        ),
        migrations.RunPython(merge_grids_per_ontology, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name="repertorygrid",
            name="scope_element_id",
        ),
        migrations.AddConstraint(
            model_name="repertorygrid",
            constraint=models.UniqueConstraint(
                fields=("ontology_id",), name="unique_grid_per_ontology"
            ),
        ),
    ]
