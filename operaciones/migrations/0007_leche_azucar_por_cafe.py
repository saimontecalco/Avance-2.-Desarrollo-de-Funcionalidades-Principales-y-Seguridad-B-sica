from django.db import migrations, models


def copiar_a_lineas(apps, schema_editor):
    """La leche y el azúcar del pedido pasan a cada una de sus líneas."""
    Pedido = apps.get_model('operaciones', 'Pedido')
    Linea = apps.get_model('operaciones', 'LineaPedido')
    for p in Pedido.objects.all():
        Linea.objects.filter(pedido_id=p.pk).update(leche=p.leche, azucar=p.azucar)


def copiar_a_pedidos(apps, schema_editor):
    """Reversa: el pedido conserva lo de su primera línea."""
    Pedido = apps.get_model('operaciones', 'Pedido')
    Linea = apps.get_model('operaciones', 'LineaPedido')
    for p in Pedido.objects.all():
        l = Linea.objects.filter(pedido_id=p.pk).order_by('id').first()
        if l:
            Pedido.objects.filter(pk=p.pk).update(leche=l.leche, azucar=l.azucar)


class Migration(migrations.Migration):

    dependencies = [
        ('operaciones', '0006_pedido_varios_cafes_leche_azucar'),
    ]

    operations = [
        migrations.AddField(
            model_name='lineapedido', name='leche',
            field=models.CharField(
                choices=[('ninguna', 'Sin leche'), ('deslactosada', 'Deslactosada'),
                         ('entera', 'Entera'), ('semidescremada', 'Semidescremada'),
                         ('almendras', 'De almendras')],
                default='ninguna', max_length=20, verbose_name='Leche'),
        ),
        migrations.AddField(
            model_name='lineapedido', name='azucar',
            field=models.BooleanField(default=False, verbose_name='Con azúcar'),
        ),
        migrations.RunPython(copiar_a_lineas, copiar_a_pedidos),
        migrations.RemoveField(model_name='pedido', name='leche'),
        migrations.RemoveField(model_name='pedido', name='azucar'),
    ]
