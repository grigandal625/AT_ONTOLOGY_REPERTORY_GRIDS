import django.db.models.deletion
from django.db import migrations
from django.db import models


class Migration(migrations.Migration):
    dependencies = [
        ("repertory_grids", "0002_constructs_global_scores_grid"),
    ]

    operations = [
        migrations.AlterField(
            model_name="repertorygrid",
            name="scope_element_id",
            field=models.UUIDField(
                blank=True,
                db_index=True,
                null=True,
                verbose_name="scope_element_id",
            ),
        ),
        migrations.AddConstraint(
            model_name="repertorygrid",
            constraint=models.UniqueConstraint(
                condition=models.Q(("scope_element_id__isnull", True)),
                fields=("ontology_id",),
                name="unique_full_grid_per_ontology",
            ),
        ),
    ]
