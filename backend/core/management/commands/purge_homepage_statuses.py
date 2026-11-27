from datetime import datetime
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand
from django.utils import timezone
from core.models import SiteSetting


class Command(BaseCommand):
    help = "Permanently delete homepage status video files after their 24-hour expiry."

    def handle(self, *args, **options):
        setting = SiteSetting.objects.filter(key="homepage_statuses").first()
        if not setting or not isinstance(setting.value, dict):
            self.stdout.write("No homepage statuses to purge.")
            return
        now = timezone.now()
        active, deleted = [], 0
        for item in setting.value.get("items", []):
            try:
                expires = datetime.fromisoformat(item.get("expires_at", ""))
                if timezone.is_naive(expires):
                    expires = timezone.make_aware(expires, timezone.get_current_timezone())
            except (TypeError, ValueError):
                expires = now
            if expires <= now:
                if item.get("storage_name"):
                    default_storage.delete(item["storage_name"])
                deleted += 1
            else:
                active.append(item)
        setting.value = {"items": active}
        setting.save(update_fields=["value", "updated_at"])
        self.stdout.write(self.style.SUCCESS(f"Purged {deleted} expired homepage status video(s)."))
