from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("materials", "0001_initial")]

    operations = [
        migrations.AddField(
            model_name="material",
            name="academic_year",
            field=models.CharField(blank=True, help_text="Например, 2025/26.", max_length=16, verbose_name="Учебный год"),
        ),
    ]
