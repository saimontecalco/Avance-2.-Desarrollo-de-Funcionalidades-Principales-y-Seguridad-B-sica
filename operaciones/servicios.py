"""Lógica de negocio de inventario y pedidos.

Todo cambio de existencias pasa por aquí, dentro de una transacción y con el
café bloqueado (``select_for_update``), para que el stock nunca quede negativo
ni inconsistente, ya sea que el pedido venga del sitio web o de la API.
"""
from django.db import transaction
from django.db.models import F

from .models import Cafe, Leche, LineaPedido, Pedido


class ErrorNegocio(Exception):
    """Regla de negocio incumplida; ``campo`` indica a qué dato se refiere."""

    def __init__(self, campo, mensaje):
        super().__init__(mensaje)
        self.campo = campo
        self.mensaje = mensaje


def _unir_lineas(lineas):
    """Agrupa por (café, leche, azúcar): ``{clave: {'cafe', 'cantidad', 'leche', 'azucar'}}``.

    Un mismo café puede aparecer en varias líneas con opciones distintas (p. ej. un americano
    con leche entera y azúcar y otro sin nada). Las líneas con las mismas opciones se suman.
    """
    unidas = {}
    for l in lineas:
        leche = l.get('leche') or Leche.NINGUNA
        azucar = bool(l.get('azucar'))
        clave = (l['cafe'].pk, leche, azucar)
        if clave in unidas:
            unidas[clave]['cantidad'] += l['cantidad']
        else:
            unidas[clave] = {'cafe': l['cafe'], 'cantidad': l['cantidad'],
                             'leche': leche, 'azucar': azucar}
    if not unidas:
        raise ErrorNegocio('lineas', 'Elige al menos un café.')
    return unidas


def _por_cafe(unidas):
    """Total de tazas por café: ``{cafe_pk: cantidad}`` (el inventario es por café)."""
    totales = {}
    for (pk, _, _), l in unidas.items():
        totales[pk] = totales.get(pk, 0) + l['cantidad']
    return totales


def _bloquear_cafes(pks):
    """Bloquea los cafés en orden de pk (evita interbloqueos entre pedidos)."""
    cafes = Cafe.objects.select_for_update().filter(pk__in=pks).order_by('pk')
    return {c.pk: c for c in cafes}


def _validar_linea(cafe, cantidad, disponible, *, exigir_activo):
    if exigir_activo and not cafe.activo:
        raise ErrorNegocio('lineas', f'{cafe.nombre} no está disponible.')
    if cantidad > disponible:
        raise ErrorNegocio(
            'lineas',
            f'Existencias insuficientes de {cafe.nombre}: quedan {disponible}.',
        )


@transaction.atomic
def crear_pedido(*, nombre_cliente, lineas, usuario=None):
    """``lineas``: lista de ``{'cafe': Cafe, 'cantidad': int, 'leche': str, 'azucar': bool}``.

    Cada taza puede llevar su propia leche y azúcar: basta con repetir el café en líneas
    con opciones distintas. Sin indicarlas, es sin leche y sin azúcar.
    """
    unidas = _unir_lineas(lineas)
    totales = _por_cafe(unidas)
    bloqueados = _bloquear_cafes(totales)
    for pk, cantidad in totales.items():
        _validar_linea(bloqueados[pk], cantidad, bloqueados[pk].stock, exigir_activo=True)

    pedido = Pedido.objects.create(nombre_cliente=nombre_cliente, usuario=usuario)
    for pk, cantidad in totales.items():
        Cafe.objects.filter(pk=pk).update(stock=F('stock') - cantidad)
    for l in unidas.values():
        cafe = bloqueados[l['cafe'].pk]
        LineaPedido.objects.create(
            pedido=pedido, cafe=cafe, cantidad=l['cantidad'], precio_unitario=cafe.precio,
            leche=l['leche'], azucar=l['azucar'])
    return pedido


@transaction.atomic
def actualizar_pedido(pedido, *, nombre_cliente=None, lineas=None):
    """Actualiza un pedido; si se envían ``lineas``, reemplazan a las anteriores
    y las existencias se reajustan por diferencia."""
    pedido = Pedido.objects.select_for_update().get(pk=pedido.pk)

    if lineas is not None:
        nuevas = _unir_lineas(lineas)
        totales = _por_cafe(nuevas)
        previas = list(pedido.lineas.all())
        antes = {}
        precio_previo = {}
        for l in previas:
            antes[l.cafe_id] = antes.get(l.cafe_id, 0) + l.cantidad
            precio_previo.setdefault(l.cafe_id, l.precio_unitario)
        bloqueados = _bloquear_cafes(set(totales) | set(antes))

        for pk, cantidad in totales.items():
            cafe = bloqueados[pk]
            # Lo apartado por este pedido vuelve a estar libre. Un café que ya estaba en el
            # pedido puede conservarse aunque se haya desactivado.
            _validar_linea(cafe, cantidad, cafe.stock + antes.get(pk, 0), exigir_activo=pk not in antes)

        for pk in set(totales) | set(antes):
            diferencia = antes.get(pk, 0) - totales.get(pk, 0)
            if diferencia:
                Cafe.objects.filter(pk=pk).update(stock=F('stock') + diferencia)

        pedido.lineas.all().delete()
        for l in nuevas.values():
            pk = l['cafe'].pk
            LineaPedido.objects.create(  # conserva el precio con el que se pidió ese café
                pedido=pedido, cafe=bloqueados[pk], cantidad=l['cantidad'],
                precio_unitario=precio_previo.get(pk, bloqueados[pk].precio),
                leche=l['leche'], azucar=l['azucar'])

    if nombre_cliente is not None:
        pedido.nombre_cliente = nombre_cliente
    pedido.save()
    return pedido


@transaction.atomic
def eliminar_pedido(pedido):
    """Borra el pedido y devuelve sus unidades al inventario."""
    pedido = Pedido.objects.select_for_update().get(pk=pedido.pk)
    lineas = list(pedido.lineas.order_by('cafe_id'))
    _bloquear_cafes([l.cafe_id for l in lineas])
    for l in lineas:
        Cafe.objects.filter(pk=l.cafe_id).update(stock=F('stock') + l.cantidad)
    pedido.delete()
