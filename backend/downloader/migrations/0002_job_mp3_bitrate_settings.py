from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("downloader", "0001_initial"),
    ]

    operations = [
        migrations.RenameField(
            model_name="job",
            old_name="mp3_bitrate",
            new_name="mp3_cbr_bitrate",
        ),
        migrations.AddField(
            model_name="job",
            name="mp3_bitrate_mode",
            field=models.CharField(default="vbr", max_length=10),
        ),
        migrations.AddField(
            model_name="job",
            name="mp3_vbr_quality",
            field=models.PositiveSmallIntegerField(default=2),
        ),
    ]
