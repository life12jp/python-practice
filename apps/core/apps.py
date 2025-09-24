from django.apps import AppConfig

class CoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.core"     # ← ここを変更
    label = "core"         # ← 任意（アプリラベルは据え置き）
