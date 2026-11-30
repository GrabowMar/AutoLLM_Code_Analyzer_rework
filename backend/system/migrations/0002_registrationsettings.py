import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('system', '0001_initial'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='RegistrationSettings',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('registration_open', models.BooleanField(blank=True, default=None, help_text='Empty = follow DJANGO_ACCOUNT_ALLOW_REGISTRATION from the environment', null=True, verbose_name='registration open')),
                ('allowed_emails', models.TextField(blank=True, default='', help_text='One per line: a full address (ana@uni.edu) or a whole domain (@uni.edu). Empty = any address', verbose_name='allowed emails')),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('updated_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'verbose_name': 'registration settings',
                'verbose_name_plural': 'registration settings',
            },
        ),
    ]
