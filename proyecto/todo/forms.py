from django import forms 
from .models import Tarea 

class TareaForm(forms.ModelForm):

    class Meta:
        model = Tarea
        fields = ['tarea']
        labels = {'tarea': 'Producto'}
        widgets = {
            'tarea': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Escribe el nombre del producto',
            }),
        }
        widgets = {
            'tarea': forms.TextInput(attrs={'class': 'form-control'})
        }
