from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('sales', '0003_discountusage_salepayment_and_more'),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name='salepayment',
            name='sale_payment_reference_valid',
        ),
        migrations.AlterField(
            model_name='salepayment',
            name='method',
            field=models.CharField(
                choices=[
                    ('cash', 'Cash'),
                    ('e_wallet', 'E-wallet'),
                    ('gcash', 'GCash'),
                    ('maya', 'Maya'),
                    ('card', 'Card'),
                ],
                max_length=12,
            ),
        ),
        migrations.AddConstraint(
            model_name='salepayment',
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(('method', 'cash'), ('reference', ''))
                    | models.Q(('method', 'e_wallet'), ('reference__gt', ''))
                    | models.Q(('method', 'gcash'), ('reference__gt', ''))
                    | models.Q(('method', 'maya'), ('reference__gt', ''))
                    | models.Q(('method', 'card'))
                ),
                name='sale_payment_reference_valid',
            ),
        ),
    ]
