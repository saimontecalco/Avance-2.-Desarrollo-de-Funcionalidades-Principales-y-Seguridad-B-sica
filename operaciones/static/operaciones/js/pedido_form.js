// Agrega filas de café al formulario del pedido (formset de Django).
(function () {
  var boton = document.getElementById('agregar-fila');
  var plantilla = document.getElementById('plantilla-fila');
  var contenedor = document.getElementById('filas-lineas');
  var total = document.getElementById('id_form-TOTAL_FORMS');
  if (!boton || !plantilla || !contenedor || !total) return;

  boton.addEventListener('click', function () {
    var indice = parseInt(total.value, 10);
    var html = plantilla.innerHTML.replace(/__prefix__/g, indice);
    contenedor.insertAdjacentHTML('beforeend', html);
    total.value = indice + 1;
    var select = contenedor.lastElementChild.querySelector('select');
    if (select) select.focus();
  });
})();
