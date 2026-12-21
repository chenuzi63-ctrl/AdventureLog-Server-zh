from django.apps import AppConfig


class ChinaExtConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'china_ext'
    verbose_name = 'China Edition Extensions'

    def ready(self):
        from .footprints import signals  # noqa: F401
