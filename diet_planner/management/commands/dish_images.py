"""imageDevelopment pipeline — dish photos reviewed in Slack.

    python manage.py dish_images start kulajda segedinsky-gulas   # scene + v1, posted to Slack
    python manage.py dish_images poll                             # act on Slack replies once
    python manage.py dish_images poll --watch 60                  # keep polling every 60 s
    python manage.py dish_images status

In the dish's Slack thread reply "ok" to approve the latest version (written to
frontend/public/food-images/dishes/<slug>.webp — commit it, ships on deploy),
or write what to change and a new version is generated with the whole
session memory. Working files (versions, ingredient library, session_memory.json)
live in DISH_IMAGE_WORKDIR (default media/dish_images, git-ignored).

Needs the `google-genai` package (see requirements-dev.txt); runs on the dev box.
"""
import time
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from diet_planner.dish_images import pipeline
from diet_planner.dish_images.recipe_source import load_recipe
from diet_planner.dish_images.session import DishSession


def _workdir() -> Path:
    return Path(getattr(settings, 'DISH_IMAGE_WORKDIR', Path(settings.BASE_DIR) / 'media' / 'dish_images'))


def _output_dir() -> Path:
    return Path(settings.BASE_DIR) / 'frontend' / 'public' / 'food-images' / 'dishes'


class Command(BaseCommand):
    help = 'Generate dish photos with Nano Banana Pro and review them in a Slack thread.'

    def add_arguments(self, parser):
        sub = parser.add_subparsers(dest='action', required=True)
        start = sub.add_parser('start', help='Start a review session for these recipe slugs')
        start.add_argument('slugs', nargs='+')
        start.add_argument('--restart', action='store_true', help='Discard an existing session')
        poll = sub.add_parser('poll', help='Act on new Slack replies')
        poll.add_argument('--watch', type=int, default=0, metavar='SECONDS',
                          help='Keep polling every N seconds until all sessions are approved')
        sub.add_parser('status', help='List sessions')

    def _deps(self):
        if not settings.GEMINI_API_KEY:
            raise CommandError('GEMINI_API_KEY not set')
        if not (settings.SLACK_BOT_TOKEN and settings.SOCIAL_SLACK_CHANNEL):
            raise CommandError('SLACK_BOT_TOKEN / SOCIAL_SLACK_CHANNEL not set')
        try:
            from diet_planner.dish_images.gemini import GeminiImages
            gen = GeminiImages(settings.GEMINI_API_KEY)
        except ImportError as exc:
            raise CommandError('pip install google-genai (see requirements-dev.txt)') from exc
        from slack_sdk import WebClient

        from diet_planner.dish_images.review import SlackReview
        return gen, SlackReview(WebClient(token=settings.SLACK_BOT_TOKEN), settings.SOCIAL_SLACK_CHANNEL)

    def handle(self, *args, **opts):
        action = opts['action']
        if action == 'status':
            return self._status()
        gen, slack = self._deps()
        if action == 'start':
            return self._start(opts['slugs'], opts['restart'], gen, slack)
        return self._poll(opts['watch'], gen, slack)

    def _start(self, slugs, restart, gen, slack):
        workdir = _workdir()
        existing = {s.slug for s in DishSession.all(workdir)}
        for slug in slugs:
            if slug in existing and not restart:
                self.stdout.write(f'{slug}: session exists (use --restart to discard it)')
                continue
            recipe = load_recipe(slug)
            s = pipeline.start(recipe, gen=gen, slack=slack, workdir=workdir)
            v = s.latest
            self.stdout.write(self.style.SUCCESS(f'{slug}: v1 posted ({v["model"]}, usage {v["usage"]})'))

    def _poll(self, watch, gen, slack):
        workdir = _workdir()
        while True:
            open_sessions = [s for s in DishSession.all(workdir) if s.status != 'approved']
            for s in open_sessions:
                try:
                    result = pipeline.poll(s, gen=gen, slack=slack, workdir=workdir, output_dir=_output_dir())
                except Exception as exc:  # noqa: BLE001 - one bad dish must not stop the others
                    self.stderr.write(f'{s.slug}: {exc}')
                    continue
                if result != 'waiting':
                    self.stdout.write(f'{s.slug}: {result} (v{s.latest["n"]})')
            if not watch or not open_sessions:
                break
            time.sleep(watch)

    def _status(self):
        for s in DishSession.all(_workdir()):
            fb = sum(1 for v in s.versions if v.get('feedback'))
            self.stdout.write(f'{s.slug:45} {s.status:9} v{s.latest["n"] if s.versions else 0} '
                              f'feedback rounds: {fb}')
