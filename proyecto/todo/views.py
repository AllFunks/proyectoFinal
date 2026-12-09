from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from .forms import TareaForm
from .models import Tarea


def home(request):
    tareas = Tarea.objects.all()
    consulta = request.GET.get('q', '').strip()
    if consulta:
        tareas = tareas.filter(tarea__icontains=consulta)

    context = {'tareas': tareas, 'consulta': consulta}
    return render(request, 'todo/home.html', context)


@login_required
def agregar(request):
    if request.method == "POST":
        form = TareaForm(request.POST)
        if form.is_valid():
            form.save()
            return redirect('home')
    else:
        form = TareaForm()

    context = {'form': form}
    return render(request, 'todo/agregar.html', context)


@login_required
@require_http_methods(["GET", "POST"])
def eliminar(request, tarea_id):
    tarea = get_object_or_404(Tarea, id=tarea_id)
    if request.method == "POST":
        tarea.delete()
        return redirect("home")
    # GET: solo muestra la página de confirmación, no borra nada.
    return render(request, 'todo/eliminar.html', {'tarea': tarea})


@login_required
def editar(request, tarea_id):
    tarea = get_object_or_404(Tarea, id=tarea_id)
    if request.method == "POST":
        form = TareaForm(request.POST, instance=tarea)
        if form.is_valid():
            form.save()
            return redirect("home")
    else:
        form = TareaForm(instance=tarea)
    context = {'form': form, 'tarea': tarea}
    return render(request, 'todo/editar.html', context)
