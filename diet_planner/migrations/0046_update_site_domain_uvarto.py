"""
Point the django.contrib.sites Site row at the new public domain uvarto.eu
(was eatalnicek.eu from migration 0024). The sitemap builds its URLs from it.
"""
from django.db import migrations


def forwards(apps, schema_editor):
    Site = apps.get_model("sites", "Site")
    Site.objects.update_or_create(id=1, defaults={"domain": "uvarto.eu", "name": "Uvařto"})


def backwards(apps, schema_editor):
    Site = apps.get_model("sites", "Site")
    Site.objects.filter(id=1).update(domain="eatalnicek.eu")


class Migration(migrations.Migration):

    dependencies = [
        ("diet_planner", "0045_goal_pinned_recipes"),
        ("sites", "0002_alter_domain_unique"),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
