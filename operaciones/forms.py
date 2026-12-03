from django import forms
from django.forms import formset_factory

from .models import Cafe, Leche, Pedido


class CafeChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, cafe):
        return f'{cafe.nombre} — ${cafe.precio}'


class PedidoForm(forms.ModelForm):
    """Datos generales del pedido (los cafés van en ``LineasFormSet``)."""

    class Meta:
        model = Pedido
        fields = ['nombre_cliente']
        widgets = {
            'nombre_cliente': forms.TextInput(
                attrs={'class': 'input', 'placeholder': 'Escribe tu nombre'}
            ),
        }


class LineaForm(forms.Form):
    """Una línea del pedido: cafés iguales con la misma leche y azúcar.

    Para que dos tazas del mismo café sean distintas (una con leche y azúcar, otra sin nada)
    se agregan dos líneas del mismo café.
    """

    cafe = CafeChoiceField(
        label='Café',
        queryset=Cafe.objects.none(),
        empty_label='Selecciona un café',
        error_messages={'required': 'Selecciona un café.'},
        widget=forms.Select(attrs={'class': 'input'}),
    )
    cantidad = forms.IntegerField(
        label='Cantidad', min_value=1,
        error_messages={'required': 'Indica la cantidad.'},
        widget=forms.NumberInput(attrs={'class': 'input', 'min': 1, 'placeholder': '1'}),
    )
    leche = forms.ChoiceField(
        label='Leche', choices=Leche.choices, initial=Leche.NINGUNA, required=False,
        widget=forms.Select(attrs={'class': 'input'}),
    )
    azucar = forms.BooleanField(label='Con azúcar', required=False)
    DELETE = forms.BooleanField(label='Quitar', required=False)

    def __init__(self, *args, cafes=None, **kwargs):
        super().__init__(*args, **kwargs)
        if cafes is not None:
            self.fields['cafe'].queryset = cafes


LineasFormSet = formset_factory(
    LineaForm, extra=1, min_num=1, validate_min=True, can_delete=False,
)
LineasFormSet.default_error_messages = {
    **LineasFormSet.default_error_messages,
    'too_few_forms': 'Agrega al menos un café al pedido.',
}


def lineas_de(formset):
    """Líneas válidas del formset (sin las marcadas para quitar ni las vacías)."""
    return [
        {'cafe': f.cleaned_data['cafe'], 'cantidad': f.cleaned_data['cantidad'],
         'leche': f.cleaned_data.get('leche') or Leche.NINGUNA,
         'azucar': f.cleaned_data.get('azucar', False)}
        for f in formset.forms
        if f.cleaned_data and not f.cleaned_data.get('DELETE')
    ]
