from django.db import migrations, models


class Migration(migrations.Migration):
    """Permite varias líneas del mismo café con distinta leche/azúcar en un pedido."""

    dependencies = [
        ('operaciones', '0007_leche_azucar_por_cafe'),
    ]

    operations = [
        migrations.RemoveConstraint(model_name='lineapedido', name='un_cafe_por_pedido'),
        migrations.AddConstraint(
            model_name='lineapedido',
            constraint=models.UniqueConstraint(
                fields=('pedido', 'cafe', 'leche', 'azucar'), name='una_linea_por_cafe_y_opciones'),
        ),
    ]
