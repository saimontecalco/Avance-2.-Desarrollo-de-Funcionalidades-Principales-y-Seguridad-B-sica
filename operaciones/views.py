from django.contrib import messages
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from .forms import LineasFormSet, PedidoForm, lineas_de
from .models import PORCENTAJE_DESCUENTO, PORCENTAJE_IMPUESTO, Cafe, Pedido
from .servicios import ErrorNegocio, actualizar_pedido, crear_pedido, eliminar_pedido

INFO_PRECIOS = {
    'porcentaje_impuesto': PORCENTAJE_IMPUESTO,
    'porcentaje_descuento': PORCENTAJE_DESCUENTO,
}


def lista(request):
    """READ: listado de pedidos."""
    return render(request, 'operaciones/pedido_lista.html',
                  {'pedidos': Pedido.objects.prefetch_related('lineas__cafe')})


def detalle(request, pk):
    """READ: ticket de un pedido."""
    pedido = get_object_or_404(Pedido.objects.prefetch_related('lineas__cafe'), pk=pk)
    return render(request, 'operaciones/pedido_detalle.html', {'pedido': pedido})


def _cafes_ofrecidos(pedido=None):
    """Cafés disponibles; al editar, también los que el pedido ya tenía."""
    filtro = Q(activo=True)
    if pedido is not None:
        filtro |= Q(pk__in=pedido.lineas.values_list('cafe_id', flat=True))
    return Cafe.objects.filter(filtro)


def _formulario_pedido(request, pedido, titulo):
    """CREATE / UPDATE: datos del pedido + una fila por cada café (varios a la vez)."""
    form = PedidoForm(request.POST or None, instance=pedido)
    iniciales = [
        {'cafe': l.cafe_id, 'cantidad': l.cantidad, 'leche': l.leche, 'azucar': l.azucar}
        for l in pedido.lineas.all()
    ] if pedido else []
    formset = LineasFormSet(request.POST or None, initial=iniciales,
                            form_kwargs={'cafes': _cafes_ofrecidos(pedido)})
    error_general = ''
    if request.method == 'POST' and form.is_valid() and formset.is_valid():
        lineas = lineas_de(formset)
        try:
            if pedido is None:
                guardado = crear_pedido(nombre_cliente=form.cleaned_data['nombre_cliente'], lineas=lineas)
                messages.success(request, f'Pedido #{guardado.pk} realizado con éxito')
            else:
                guardado = actualizar_pedido(
                    pedido, nombre_cliente=form.cleaned_data['nombre_cliente'], lineas=lineas)
                messages.success(request, f'Pedido #{guardado.pk} actualizado')
        except ErrorNegocio as e:
            error_general = e.mensaje
        else:
            return redirect('lista')
    return render(request, 'operaciones/pedido_form.html', {
        'form': form, 'formset': formset, 'titulo': titulo,
        'errores_formset': formset.non_form_errors() if request.method == 'POST' else [],
        'error_general': error_general, **INFO_PRECIOS})


def crear(request):
    """CREATE"""
    return _formulario_pedido(request, None, 'Nuevo pedido')


def editar(request, pk):
    """UPDATE: permite cambiar el nombre y todos los cafés del pedido."""
    pedido = get_object_or_404(Pedido.objects.prefetch_related('lineas'), pk=pk)
    return _formulario_pedido(request, pedido, f'Editar pedido #{pedido.pk}')


def eliminar(request, pk):
    """DELETE (pide confirmación y borra solo con POST)"""
    pedido = get_object_or_404(Pedido, pk=pk)
    if request.method == 'POST':
        eliminar_pedido(pedido)
        messages.success(request, f'Pedido #{pk} eliminado')
        return redirect('lista')
    return render(request, 'operaciones/pedido_eliminar.html', {'pedido': pedido})
