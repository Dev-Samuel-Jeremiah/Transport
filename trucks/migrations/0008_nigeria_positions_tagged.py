"""The Nigeria position list now reads "In Maiduguri (Nigeria)" and so on.
Trucks saved with an old list value move to the new one, so the Edit window
on the Transits pages still finds it in the list."""

from django.db import migrations

OLD_PLACES = (
    'In Zaria', 'In Kano', 'In Potiskum', 'In Damaturu', 'In Benisheik',
    'In Maiduguri', 'In Bama', 'In Darul Damal', 'In Banki',
)
TAG = ' (Nigeria)'


def tag_old_places(apps, schema_editor):
    Truck = apps.get_model('trucks', 'Truck')
    for place in OLD_PLACES:
        Truck.objects.filter(last_known_location=place).update(last_known_location=place + TAG)


def untag_old_places(apps, schema_editor):
    Truck = apps.get_model('trucks', 'Truck')
    for place in OLD_PLACES:
        Truck.objects.filter(last_known_location=place + TAG).update(last_known_location=place)


class Migration(migrations.Migration):

    dependencies = [
        ('trucks', '0007_truck_country_default_nigeria'),
    ]

    operations = [
        migrations.RunPython(tag_old_places, untag_old_places),
    ]
