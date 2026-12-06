from django.db import migrations, models


def backfill_unit_snapshots(apps, schema_editor):
    SaleLine = apps.get_model('sales', 'SaleLine')
    database = schema_editor.connection.alias
    for line in SaleLine.objects.using(database).select_related(
        'product_unit__product'
    ).iterator():
        line.base_unit = line.product_unit.product.base_unit
        line.unit_factor = line.product_unit.factor
        line.save(update_fields=['base_unit', 'unit_factor'])


class Migration(migrations.Migration):

    dependencies = [
        ('sales', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='saleline',
            name='base_unit',
            field=models.CharField(max_length=10, null=True),
        ),
        migrations.AddField(
            model_name='saleline',
            name='unit_factor',
            field=models.DecimalField(decimal_places=3, max_digits=12, null=True),
        ),
        migrations.RunPython(backfill_unit_snapshots, migrations.RunPython.noop),
        migrations.AlterField(
            model_name='saleline',
            name='base_unit',
            field=models.CharField(max_length=10),
        ),
        migrations.AlterField(
            model_name='saleline',
            name='unit_factor',
            field=models.DecimalField(decimal_places=3, max_digits=12),
        ),
    ]
