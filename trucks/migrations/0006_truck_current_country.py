from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('trucks', '0004_truck_photo'),
    ]

    operations = [
        migrations.AddField(
            model_name='truck',
            name='current_country',
            field=models.CharField(
                blank=True,
                choices=[('NG', 'Nigeria'), ('CM', 'Cameroon'), ('TD', 'Chad')],
                help_text='Country the truck is in now, set from the Transits pages.',
                max_length=2,
            ),
        ),
    ]
