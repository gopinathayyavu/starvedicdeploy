from django.db import migrations, models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies = [("core", "0001_initial")]
    operations = [
        migrations.AlterField(
            model_name="review", name="course",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name="reviews", to="core.course"),
        ),
        migrations.AddField(
            model_name="review", name="review_type",
            field=models.CharField(choices=[("course", "Course"), ("academy", "Academy")], db_index=True, default="course", max_length=12),
        ),
        migrations.AddField(
            model_name="review", name="status",
            field=models.CharField(choices=[("PENDING", "Pending"), ("APPROVED", "Approved"), ("REJECTED", "Rejected"), ("HIDDEN", "Hidden")], db_index=True, default="PENDING", max_length=12),
        ),
    ]
