from django.db import migrations, models

from waybills.dates import normalize_waybill_date


def tidy_dates(apps, schema_editor):
    """Store every waybill date as DD/MM/YY, without the time of day
    (e.g. "31/12/2026 0000" becomes "31/12/26")."""
    Waybill = apps.get_model('waybills', 'Waybill')
    for waybill in Waybill.objects.exclude(date='').only('pk', 'date'):
        tidy = normalize_waybill_date(waybill.date)
        if tidy != waybill.date:
            Waybill.objects.filter(pk=waybill.pk).update(date=tidy)


class Migration(migrations.Migration):

    dependencies = [
        ('waybills', '0002_waybill_status_default_in_transit'),
    ]

    operations = [
        migrations.AlterField(
            model_name='waybill',
            name='date',
            field=models.CharField(blank=True, help_text='DD/MM/YY, e.g. 31/12/26.', max_length=40, verbose_name='departure date'),
        ),
        migrations.RunPython(tidy_dates, migrations.RunPython.noop),
    ]
