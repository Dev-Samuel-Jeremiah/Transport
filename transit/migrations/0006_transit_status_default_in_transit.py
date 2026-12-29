from django.db import migrations, models


def open_trips_in_transit(apps, schema_editor):
    """In Transit is now the default status: move every open (Pending) trip
    to In Transit and put its truck on trip, as marking it In Transit on the
    Transits page does. Delivered and Cancelled trips keep their status; a
    delivered trip with no country recorded takes the new default, Nigeria."""
    Transit = apps.get_model('transit', 'Transit')
    Truck = apps.get_model('trucks', 'Truck')

    Transit.objects.filter(status='PENDING').update(status='IN_TRANSIT')

    on_road = Transit.objects.filter(status='IN_TRANSIT', is_archived=False).values_list('truck_id', flat=True)
    Truck.objects.filter(pk__in=list(on_road)).exclude(status='ON_TRIP').update(status='ON_TRIP')

    Transit.objects.filter(status='DELIVERED', delivered_country='').update(delivered_country='NG')


class Migration(migrations.Migration):

    dependencies = [
        ('transit', '0005_transit_delivered_country'),
        ('trucks', '0007_truck_country_default_nigeria'),
    ]

    operations = [
        migrations.AlterField(
            model_name='transit',
            name='status',
            field=models.CharField(
                choices=[
                    ('PENDING', 'Pending'),
                    ('IN_TRANSIT', 'In Transit'),
                    ('DELIVERED', 'Delivered'),
                    ('CANCELLED', 'Cancelled'),
                ],
                default='IN_TRANSIT',
                max_length=12,
            ),
        ),
        # One-way: which trips were Pending is not kept.
        migrations.RunPython(open_trips_in_transit, migrations.RunPython.noop),
    ]
