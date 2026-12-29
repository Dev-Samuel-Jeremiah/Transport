from django.db import migrations, models


def every_truck_in_nigeria(apps, schema_editor):
    """Nigeria is now the default country: put every existing truck there."""
    Truck = apps.get_model('trucks', 'Truck')
    Truck.objects.exclude(current_country='NG').update(current_country='NG')


class Migration(migrations.Migration):

    dependencies = [
        ('trucks', '0006_truck_current_country'),
    ]

    operations = [
        migrations.AlterField(
            model_name='truck',
            name='current_country',
            field=models.CharField(
                blank=True,
                choices=[('NG', 'Nigeria'), ('CM', 'Cameroon'), ('TD', 'Chad')],
                default='NG',
                help_text='Country the truck is in now, set from the Transits pages.',
                max_length=2,
            ),
        ),
        # One-way: the countries replaced here are not kept.
        migrations.RunPython(every_truck_in_nigeria, migrations.RunPython.noop),
    ]
