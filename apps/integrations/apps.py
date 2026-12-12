from django.apps import AppConfig


class IntegrationsConfig(AppConfig):
    name = "apps.integrations"
    verbose_name = "Tashqi tizimlar"

    def ready(self):
        from . import checks  # noqa: F401
