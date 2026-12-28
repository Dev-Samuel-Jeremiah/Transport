from django.db import migrations, models


def fill_from_truck(apps, schema_editor):
    """Give delivered trips the truck's country where it can only be from that
    delivery: the trip is the truck's latest one, so no later trip has moved
    the truck since."""
    Transit = apps.get_model('transit', 'Transit')
    latest = {}
    for pk, truck_id in Transit.objects.order_by('created_at', 'pk').values_list('pk', 'truck_id'):
        latest[truck_id] = pk
    for transit in Transit.objects.filter(
        pk__in=latest.values(), status='DELIVERED', delivered_country='',
    ).select_related('truck'):
        if transit.truck.current_country:
            transit.delivered_country = transit.truck.current_country
            transit.save(update_fields=['delivered_country'])


class Migration(migrations.Migration):

    dependencies = [
        ('transit', '0003_transit_archived_at_transit_archived_by_and_more'),
        ('trucks', '0006_truck_current_country'),
    ]

    operations = [
        migrations.AddField(
            model_name='transit',
            name='delivered_country',
            field=models.CharField(
                blank=True,
                choices=[('NG', 'Nigeria'), ('CM', 'Cameroon'), ('TD', 'Chad')],
                help_text="The truck's country when this trip was marked Delivered.",
                max_length=2,
            ),
        ),
        migrations.RunPython(fill_from_truck, migrations.RunPython.noop),
    ]
