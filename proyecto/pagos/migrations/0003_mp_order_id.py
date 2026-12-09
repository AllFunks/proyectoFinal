from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("pagos", "0002_pedido_conflicto_stock_pedido_reserva_vence_and_more"),
    ]

    operations = [
        migrations.RenameField(
            model_name="pedido",
            old_name="mp_preference_id",
            new_name="mp_order_id",
        ),
    ]
