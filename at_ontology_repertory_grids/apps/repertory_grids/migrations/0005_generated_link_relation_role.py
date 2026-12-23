from django.db import migrations
from django.db import models


class Migration(migrations.Migration):
    dependencies = [
        ("repertory_grids", "0004_single_matrix_per_ontology"),
    ]

    operations = [
        migrations.AlterField(
            model_name="generatedgridlink",
            name="relation_role",
            field=models.CharField(
                blank=True,
                default="",
                max_length=255,
                verbose_name="relation_role",
            ),
        ),
    ]
