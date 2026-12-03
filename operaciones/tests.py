from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from .forms import LineaForm, LineasFormSet, PedidoForm
from .models import Cafe, Leche, LineaPedido, Pedido
from .servicios import ErrorNegocio, actualizar_pedido, crear_pedido, eliminar_pedido


def nuevo_pedido(nombre, cafe, cantidad, **extra):
    """Pedido de un solo café, directo en la base (sin pasar por inventario)."""
    p = Pedido.objects.create(nombre_cliente=nombre, **extra)
    LineaPedido.objects.create(pedido=p, cafe=cafe, cantidad=cantidad)
    return p


def datos_pedido(nombre, *lineas, iniciales=0):
    """POST del formulario del sitio: nombre + una fila por línea (café, cantidad[, leche, azúcar])."""
    d = {'nombre_cliente': nombre, 'form-TOTAL_FORMS': len(lineas), 'form-INITIAL_FORMS': iniciales,
         'form-MIN_NUM_FORMS': 1, 'form-MAX_NUM_FORMS': 1000}
    for i, (cafe, cantidad, *extra) in enumerate(lineas):
        d[f'form-{i}-cafe'] = cafe.pk if cafe else ''
        d[f'form-{i}-cantidad'] = cantidad
        d[f'form-{i}-leche'] = extra[0] if extra else 'ninguna'
        if len(extra) > 1 and extra[1]:
            d[f'form-{i}-azucar'] = 'on'
    return d


def crear_cafe(nombre='Café de prueba', precio='6.00', activo=True, stock=100):
    return Cafe.objects.create(
        nombre=nombre, precio=Decimal(precio), activo=activo, stock=stock
    )


class CafeInicialesTests(TestCase):
    def test_menu_inicial_tiene_los_cinco_cafes(self):
        nombres = set(Cafe.objects.filter(activo=True).values_list('nombre', flat=True))
        self.assertTrue(
            {'Mocha', 'Espresso', 'Americano', 'Capuchino', 'Ice Coffee'} <= nombres
        )


class PedidoModeloTests(TestCase):
    def setUp(self):
        self.cafe = crear_cafe()

    def test_totales_de_un_cafe(self):
        p = nuevo_pedido('Ana', self.cafe, 1)
        self.assertEqual(p.subtotal, Decimal('6.00'))
        self.assertEqual(p.impuesto_total, Decimal('0.96'))
        self.assertEqual(p.descuento_total, Decimal('0.60'))
        self.assertEqual(p.total, Decimal('6.36'))

    def test_totales_de_siete_cafes(self):
        p = nuevo_pedido('Ana', self.cafe, 7)
        self.assertEqual(p.total, Decimal('44.52'))

    def test_precio_depende_del_cafe(self):
        caro = crear_cafe('Caro', '10.00')
        p = nuevo_pedido('Ana', caro, 2)
        self.assertEqual(p.subtotal, Decimal('20.00'))
        self.assertEqual(p.impuesto_total, Decimal('3.20'))   # 16 % sin cambios
        self.assertEqual(p.descuento_total, Decimal('2.00'))  # 10 % sin cambios
        self.assertEqual(p.total, Decimal('21.20'))

    def test_mayorista_solo_si_mas_de_cinco(self):
        self.assertFalse(nuevo_pedido('A', self.cafe, 5).es_mayorista)
        self.assertTrue(nuevo_pedido('A', self.cafe, 6).es_mayorista)

    def test_totales_con_varios_cafes(self):
        otro = crear_cafe('Otro', '4.00')
        p = nuevo_pedido('Ana', self.cafe, 1)  # 6.00
        LineaPedido.objects.create(pedido=p, cafe=otro, cantidad=2)  # 8.00
        self.assertEqual(p.subtotal, Decimal('14.00'))
        self.assertEqual(p.total, Decimal('14.84'))  # +16 % -10 %
        self.assertEqual(p.cantidad, 3)

    def test_mayorista_cuenta_cafes_de_todas_las_lineas(self):
        otro = crear_cafe('Otro', '4.00')
        p = nuevo_pedido('Ana', self.cafe, 3)
        LineaPedido.objects.create(pedido=p, cafe=otro, cantidad=3)
        self.assertTrue(p.es_mayorista)

    def test_leche_y_azucar_por_defecto(self):
        l = nuevo_pedido('Ana', self.cafe, 1).lineas.get()
        self.assertEqual((l.leche, l.azucar), ('ninguna', False))

    def test_descripcion_de_linea_con_leche_y_azucar(self):
        p = nuevo_pedido('Ana', self.cafe, 2)
        p.lineas.update(leche='almendras', azucar=True)
        self.assertEqual(p.nombre_cafe, f'2 × {self.cafe.nombre} (de almendras, con azúcar)')

    def test_opciones_de_leche(self):
        self.assertEqual(
            {v for v, _ in Leche.choices},
            {'ninguna', 'deslactosada', 'entera', 'semidescremada', 'almendras'})

    def test_cambiar_precio_del_menu_no_altera_pedidos_anteriores(self):
        p = nuevo_pedido('Ana', self.cafe, 1)
        self.cafe.precio = Decimal('9.00')
        self.cafe.save()
        p.refresh_from_db()
        self.assertEqual(p.total, Decimal('6.36'))


class PedidoFormTests(TestCase):
    def setUp(self):
        self.cafe = crear_cafe()
        self.inactivo = crear_cafe('Descontinuado', '5.00', activo=False)
        self.disponibles = Cafe.objects.filter(activo=True)

    def linea(self, **datos):
        return LineaForm(datos, cafes=self.disponibles)

    def test_solo_ofrece_cafes_disponibles(self):
        opciones = LineaForm(cafes=self.disponibles).fields['cafe'].queryset
        self.assertIn(self.cafe, opciones)
        self.assertNotIn(self.inactivo, opciones)

    def test_rechaza_cafe_no_disponible(self):
        self.assertFalse(self.linea(cafe=self.inactivo.pk, cantidad=1).is_valid())

    def test_cafe_es_obligatorio(self):
        f = self.linea(cantidad=1)
        self.assertFalse(f.is_valid())
        self.assertIn('cafe', f.errors)

    def test_leche_invalida_se_rechaza(self):
        self.assertFalse(self.linea(cafe=self.cafe.pk, cantidad=1, leche='soya').is_valid())

    def test_pedido_sin_ninguna_linea_es_invalido(self):
        fs = LineasFormSet(datos_pedido('Ana') | {'form-TOTAL_FORMS': 0},
                           form_kwargs={'cafes': self.disponibles})
        self.assertFalse(fs.is_valid())


class PedidoCrudTests(TestCase):
    def setUp(self):
        self.cafe = crear_cafe()
        self.pedido = nuevo_pedido('Luis', self.cafe, 2)

    # READ
    def test_lista_muestra_pedidos_y_su_cafe(self):
        r = self.client.get(reverse('lista'))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Luis')
        self.assertContains(r, 'Café de prueba')

    def test_lista_vacia(self):
        Pedido.objects.all().delete()
        r = self.client.get(reverse('lista'))
        self.assertContains(r, 'Todavía no hay pedidos')

    def test_detalle(self):
        r = self.client.get(reverse('detalle', args=[self.pedido.pk]))
        self.assertContains(r, 'Total a pagar')
        self.assertContains(r, 'Café de prueba')
        self.assertContains(r, '12.72')

    def test_detalle_inexistente_da_404(self):
        self.assertEqual(self.client.get(reverse('detalle', args=[999])).status_code, 404)

    # CREATE
    def test_formulario_muestra_selector_con_los_cafes_y_precios(self):
        r = self.client.get(reverse('crear'))
        self.assertContains(r, '<select')
        self.assertContains(r, 'Mocha — $7.50')
        self.assertContains(r, 'Espresso — $4.00')
        self.assertContains(r, 'Americano — $4.50')
        self.assertContains(r, 'Capuchino — $6.00')
        self.assertContains(r, 'Ice Coffee — $6.50')
        self.assertContains(r, 'Impuesto: 16%')
        self.assertContains(r, 'Descuento: 10%')

    def test_crear_valido_guarda_cafe_y_precio(self):
        mocha = Cafe.objects.get(nombre='Mocha')
        r = self.client.post(reverse('crear'), datos_pedido('Ana', (mocha, 3)))
        self.assertRedirects(r, reverse('lista'))
        nuevo = Pedido.objects.get(nombre_cliente='Ana')
        linea = nuevo.lineas.get()
        self.assertEqual((linea.cafe, linea.precio_unitario), (mocha, Decimal('7.50')))
        self.assertEqual(nuevo.subtotal, Decimal('22.50'))

    def test_crear_con_varios_cafes_cada_uno_con_su_leche_y_azucar(self):
        mocha = Cafe.objects.get(nombre='Mocha'); espresso = Cafe.objects.get(nombre='Espresso')
        stock = mocha.stock
        r = self.client.post(reverse('crear'), datos_pedido(
            'Ana', (mocha, 2, 'almendras', True), (espresso, 1), (mocha, 1, 'entera')))
        self.assertRedirects(r, reverse('lista'))
        p = Pedido.objects.get(nombre_cliente='Ana')
        self.assertEqual(
            [(l.cafe.nombre, l.cantidad, l.leche, l.azucar) for l in p.lineas.order_by('id')],
            [('Mocha', 2, 'almendras', True), ('Espresso', 1, 'ninguna', False), ('Mocha', 1, 'entera', False)])
        mocha.refresh_from_db()
        self.assertEqual(mocha.stock, stock - 3)

    def test_crear_rechaza_cantidad_cero_negativa_nombre_vacio_y_sin_cafe(self):
        for datos in (datos_pedido('Ana', (self.cafe, 0)),
                      datos_pedido('Ana', (self.cafe, -2)),
                      datos_pedido('   ', (self.cafe, 2)),
                      datos_pedido('Ana', (None, 2))):
            r = self.client.post(reverse('crear'), datos)
            self.assertEqual(r.status_code, 200)
        self.assertEqual(Pedido.objects.count(), 1)

    def test_crear_sin_existencias_muestra_el_error_y_no_guarda(self):
        self.cafe.stock = 1; self.cafe.save()
        r = self.client.post(reverse('crear'), datos_pedido('Ana', (self.cafe, 2)))
        self.assertContains(r, 'Existencias insuficientes')
        self.assertEqual(Pedido.objects.count(), 1)

    def test_formulario_ofrece_agregar_mas_cafes_y_leche(self):
        r = self.client.get(reverse('crear'))
        self.assertContains(r, 'Agregar otro café')
        self.assertContains(r, 'Deslactosada')
        self.assertContains(r, 'Con azúcar')

    # UPDATE
    def test_editar(self):
        r = self.client.post(reverse('editar', args=[self.pedido.pk]),
                             datos_pedido('Luis M.', (self.cafe, 8), iniciales=1))
        self.assertRedirects(r, reverse('lista'))
        self.pedido.refresh_from_db()
        self.assertEqual((self.pedido.nombre_cliente, self.pedido.cantidad), ('Luis M.', 8))

    def test_editar_muestra_las_lineas_actuales(self):
        otro = crear_cafe('Otro', '4.00')
        LineaPedido.objects.create(pedido=self.pedido, cafe=otro, cantidad=1, leche='entera', azucar=True)
        r = self.client.get(reverse('editar', args=[self.pedido.pk]))
        self.assertEqual(r.context['formset'].initial_form_count(), 2)
        self.assertContains(r, 'Café de prueba')

    def test_editar_pedido_de_varios_cafes_permite_cambiar_cafes_y_opciones(self):
        otro = crear_cafe('Otro', '4.00', stock=10)
        LineaPedido.objects.create(pedido=self.pedido, cafe=otro, cantidad=1)
        stock_inicial = self.cafe.stock
        r = self.client.post(reverse('editar', args=[self.pedido.pk]), datos_pedido(
            'Luis M.', (self.cafe, 1, 'almendras', True), (self.cafe, 1), (otro, 3, 'entera'), iniciales=2))
        self.assertRedirects(r, reverse('lista'))
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.nombre_cliente, 'Luis M.')
        self.assertEqual(
            [(l.cafe.nombre, l.cantidad, l.leche, l.azucar) for l in self.pedido.lineas.order_by('id')],
            [('Café de prueba', 1, 'almendras', True), ('Café de prueba', 1, 'ninguna', False),
             ('Otro', 3, 'entera', False)])
        self.cafe.refresh_from_db(); otro.refresh_from_db()
        self.assertEqual(self.cafe.stock, stock_inicial)  # 2 tazas antes y 2 ahora
        self.assertEqual(otro.stock, 10 + 1 - 3)  # tenía 1 apartado y ahora pide 3

    def test_editar_quitando_un_cafe_repone_su_stock(self):
        otro = crear_cafe('Otro', '4.00', stock=10)
        LineaPedido.objects.create(pedido=self.pedido, cafe=otro, cantidad=2)
        otro.stock = 8; otro.save()
        datos = datos_pedido('Luis', (self.cafe, 2), (otro, 2), iniciales=2)
        datos['form-1-DELETE'] = 'on'  # "Quitar" en la segunda fila
        self.client.post(reverse('editar', args=[self.pedido.pk]), datos)
        otro.refresh_from_db()
        self.assertEqual((self.pedido.lineas.count(), otro.stock), (1, 10))

    def test_editar_cambiando_de_cafe_actualiza_el_precio(self):
        espresso = Cafe.objects.get(nombre='Espresso')
        self.client.post(reverse('editar', args=[self.pedido.pk]),
                         datos_pedido('Luis', (espresso, 2), iniciales=1))
        self.pedido.refresh_from_db()
        linea = self.pedido.lineas.get()
        self.assertEqual((linea.cafe, linea.precio_unitario), (espresso, Decimal('4.00')))

    def test_editar_sin_cambiar_cafe_conserva_precio_original(self):
        self.cafe.precio = Decimal('9.00')
        self.cafe.save()
        self.client.post(reverse('editar', args=[self.pedido.pk]),
                         datos_pedido('Luis', (self.cafe, 3), iniciales=1))
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.lineas.get().precio_unitario, Decimal('6.00'))

    def test_editar_invalido_no_guarda(self):
        self.client.post(reverse('editar', args=[self.pedido.pk]),
                         datos_pedido('Luis', (self.cafe, 0), iniciales=1))
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.cantidad, 2)

    def test_editar_se_conserva_el_cafe_aunque_ya_no_este_disponible(self):
        self.cafe.activo = False; self.cafe.save()
        r = self.client.post(reverse('editar', args=[self.pedido.pk]),
                             datos_pedido('Luis', (self.cafe, 3), iniciales=1))
        self.assertRedirects(r, reverse('lista'))

    def test_lista_muestra_cada_cafe_en_su_propia_linea(self):
        otro = crear_cafe('Otro', '4.00')
        LineaPedido.objects.create(pedido=self.pedido, cafe=otro, cantidad=1, leche='entera', azucar=True)
        r = self.client.get(reverse('lista'))
        self.assertContains(r, '<li><strong>2 × Café de prueba</strong>', html=False)
        self.assertContains(r, '1 × Otro')
        self.assertContains(r, 'Entera · con azúcar')

    # DELETE
    def test_eliminar_pide_confirmacion_y_no_borra_con_get(self):
        r = self.client.get(reverse('eliminar', args=[self.pedido.pk]))
        self.assertContains(r, 'Sí, eliminar')
        self.assertEqual(Pedido.objects.count(), 1)

    def test_eliminar_con_post(self):
        r = self.client.post(reverse('eliminar', args=[self.pedido.pk]))
        self.assertRedirects(r, reverse('lista'))
        self.assertEqual(Pedido.objects.count(), 0)


class ServiciosVariosCafesTests(TestCase):
    def setUp(self):
        self.a = crear_cafe('A', '10.00', stock=10)
        self.b = crear_cafe('B', '4.00', stock=10)

    def lineas(self, qa, qb, **extra_a):
        return [{'cafe': self.a, 'cantidad': qa, **extra_a}, {'cafe': self.b, 'cantidad': qb}]

    def stock(self):
        self.a.refresh_from_db(); self.b.refresh_from_db()
        return self.a.stock, self.b.stock

    def test_crear_descuenta_cada_cafe(self):
        p = crear_pedido(nombre_cliente='Ana', lineas=self.lineas(2, 3, leche='entera', azucar=True))
        self.assertEqual(self.stock(), (8, 7))
        self.assertEqual(p.subtotal, Decimal('32.00'))
        # Cada café lleva sus propias opciones: A con leche y azúcar, B sin nada.
        a, b = p.lineas.order_by('cafe__nombre')
        self.assertEqual((a.leche, a.azucar, b.leche, b.azucar), ('entera', True, 'ninguna', False))

    def test_cafe_repetido_se_suma(self):
        p = crear_pedido(nombre_cliente='Ana', lineas=[{'cafe': self.a, 'cantidad': 1},
                                                       {'cafe': self.a, 'cantidad': 2}])
        self.assertEqual(p.lineas.get().cantidad, 3)
        self.assertEqual(self.stock(), (7, 10))

    def test_sin_lineas_se_rechaza(self):
        with self.assertRaises(ErrorNegocio):
            crear_pedido(nombre_cliente='Ana', lineas=[])

    def test_si_un_cafe_no_alcanza_no_se_descuenta_ninguno(self):
        with self.assertRaises(ErrorNegocio):
            crear_pedido(nombre_cliente='Ana', lineas=self.lineas(2, 11))
        self.assertEqual(self.stock(), (10, 10))
        self.assertEqual(Pedido.objects.count(), 0)

    def test_actualizar_reajusta_agrega_y_quita_lineas(self):
        p = crear_pedido(nombre_cliente='Ana', lineas=self.lineas(2, 3))
        actualizar_pedido(p, lineas=[{'cafe': self.a, 'cantidad': 5}])  # +3 de A, B se repone
        self.assertEqual(self.stock(), (5, 10))
        self.assertEqual(p.lineas.count(), 1)
        actualizar_pedido(p, lineas=self.lineas(1, 4))
        self.assertEqual(self.stock(), (9, 6))

    def test_actualizar_cambia_opciones_de_un_solo_cafe(self):
        p = crear_pedido(nombre_cliente='Ana', lineas=self.lineas(2, 3, leche='entera'))
        actualizar_pedido(p, lineas=[{'cafe': self.a, 'cantidad': 2, 'leche': 'almendras', 'azucar': True},
                                     {'cafe': self.b, 'cantidad': 3}])  # B: sin indicar → se conserva
        a, b = p.lineas.order_by('cafe__nombre')
        self.assertEqual((a.leche, a.azucar, b.leche, b.azucar), ('almendras', True, 'ninguna', False))
        self.assertEqual(self.stock(), (8, 7))

    def test_el_mismo_cafe_con_opciones_distintas_son_lineas_separadas(self):
        p = crear_pedido(nombre_cliente='Ana', lineas=[
            {'cafe': self.a, 'cantidad': 1, 'leche': 'entera', 'azucar': True},
            {'cafe': self.a, 'cantidad': 1}])  # el otro, sin leche y sin azúcar
        self.assertEqual(self.stock(), (8, 10))  # el inventario sigue siendo por café
        self.assertEqual(
            [(l.cantidad, l.leche, l.azucar) for l in p.lineas.order_by('id')],
            [(1, 'entera', True), (1, 'ninguna', False)])
        self.assertEqual(p.subtotal, Decimal('20.00'))
        self.assertEqual(p.cantidad, 2)

    def test_mismas_opciones_se_suman_en_una_linea(self):
        p = crear_pedido(nombre_cliente='Ana', lineas=[
            {'cafe': self.a, 'cantidad': 1, 'leche': 'entera'},
            {'cafe': self.a, 'cantidad': 2, 'leche': 'entera'}])
        self.assertEqual([(l.cantidad, l.leche) for l in p.lineas.all()], [(3, 'entera')])

    def test_existencias_se_validan_con_el_total_del_cafe(self):
        with self.assertRaises(ErrorNegocio):
            crear_pedido(nombre_cliente='Ana', lineas=[
                {'cafe': self.a, 'cantidad': 6, 'leche': 'entera'},
                {'cafe': self.a, 'cantidad': 5}])  # 11 > 10, aunque cada línea cabe sola
        self.assertEqual((self.stock(), Pedido.objects.count()), ((10, 10), 0))

    def test_actualizar_reemplaza_las_lineas_y_ajusta_por_cafe(self):
        p = crear_pedido(nombre_cliente='Ana', lineas=[
            {'cafe': self.a, 'cantidad': 2, 'leche': 'entera'}, {'cafe': self.b, 'cantidad': 1}])
        actualizar_pedido(p, lineas=[
            {'cafe': self.a, 'cantidad': 1, 'leche': 'entera', 'azucar': True},
            {'cafe': self.a, 'cantidad': 2}])
        self.assertEqual(self.stock(), (7, 10))  # A: 3 en total; B se repone
        self.assertEqual(p.lineas.count(), 2)

    def test_actualizar_conserva_el_precio_original_del_cafe(self):
        p = crear_pedido(nombre_cliente='Ana', lineas=self.lineas(1, 1))
        self.a.precio = Decimal('99.00'); self.a.save()
        actualizar_pedido(p, lineas=[{'cafe': self.a, 'cantidad': 1, 'leche': 'entera'},
                                     {'cafe': self.a, 'cantidad': 1}])
        self.assertEqual({l.precio_unitario for l in p.lineas.all()}, {Decimal('10.00')})

    def test_eliminar_repone_todos_los_cafes(self):
        p = crear_pedido(nombre_cliente='Ana', lineas=self.lineas(2, 3))
        eliminar_pedido(p)
        self.assertEqual(self.stock(), (10, 10))
