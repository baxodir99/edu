from django.apps import AppConfig


class LearningConfig(AppConfig):
    name = "apps.learning"
    verbose_name = "O'qish"

    def ready(self):
        from . import signals  # noqa: F401
