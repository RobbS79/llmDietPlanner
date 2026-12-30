"""Delete plans made without an account once they are 30 days old.

They can hold allergies (health data). Plans linked to an account are never
touched. Run daily (DO scheduled job), like the other housekeeping jobs.
"""
from django.core.management.base import BaseCommand

from diet_planner.services.plan_v1 import GUEST_DAYS, purge_guest_plans


class Command(BaseCommand):
    help = f'Delete guest plans older than {GUEST_DAYS} days.'

    def handle(self, *args, **options):
        count = purge_guest_plans()
        if options.get('verbosity', 1):
            self.stdout.write(f'deleted {count} guest plan(s) older than {GUEST_DAYS} days')
