from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("pagos", "0001_initial"),
    ]

    operations = [
        migrations.RenameField(
            model_name="pedido",
            old_name="mp_preference_id",
            new_name="mp_order_id",
        ),
    ]
