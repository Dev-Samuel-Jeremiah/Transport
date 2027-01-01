from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('trucks', '0008_nigeria_positions_tagged'),
    ]

    operations = [
        migrations.AddField(
            model_name='truck',
            name='gps_address',
            field=models.CharField(blank=True, help_text='Address of the last GPS fix, from the GPS server.', max_length=255),
        ),
        migrations.AddField(
            model_name='truck',
            name='gps_speed_kmh',
            field=models.DecimalField(blank=True, decimal_places=1, max_digits=6, null=True),
        ),
    ]
