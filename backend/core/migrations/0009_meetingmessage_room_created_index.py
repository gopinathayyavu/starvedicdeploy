from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0008_course_archived"),
    ]

    operations = [
        migrations.AddIndex(
            model_name="meetingmessage",
            index=models.Index(
                fields=["room", "created_at"],
                name="meetmsg_room_created_idx",
            ),
        ),
    ]
