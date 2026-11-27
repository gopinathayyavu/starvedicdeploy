from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0007_galleryitem"),
    ]

    operations = [
        migrations.AddField(
            model_name="course",
            name="archived",
            field=models.BooleanField(db_index=True, default=False),
        ),
    ]
