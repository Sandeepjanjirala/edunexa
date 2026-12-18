import uuid

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("demo", "0001_demo_marker")]
    operations = [
        migrations.AddField(model_name="demomarker", name="public_instance", field=models.CharField(blank=True, max_length=36)),
        migrations.AddField(model_name="demomarker", name="generation", field=models.UUIDField(default=uuid.uuid4, editable=False)),
    ]
