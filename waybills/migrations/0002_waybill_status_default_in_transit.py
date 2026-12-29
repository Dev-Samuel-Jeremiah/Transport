from django.db import migrations, models


def pending_waybills_in_transit(apps, schema_editor):
    """In Transit is now the default status: move Pending waybills to In
    Transit. Offloaded and Cancelled waybills keep their status."""
    Waybill = apps.get_model('waybills', 'Waybill')
    Waybill.objects.filter(status='PENDING').update(status='IN_TRANSIT')


class Migration(migrations.Migration):

    dependencies = [
        ('waybills', '0001_initial'),
    ]

    operations = [
        migrations.AlterField(
            model_name='waybill',
            name='status',
            field=models.CharField(
                choices=[
                    ('PENDING', 'Pending'),
                    ('IN_TRANSIT', 'In Transit'),
                    ('OFFLOADED', 'Offloaded'),
                    ('CANCELLED', 'Cancelled'),
                ],
                default='IN_TRANSIT',
                max_length=12,
            ),
        ),
        # One-way: which waybills were Pending is not kept.
        migrations.RunPython(pending_waybills_in_transit, migrations.RunPython.noop),
    ]
