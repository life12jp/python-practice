from django.shortcuts import render

# Create your views here.
# core/views.py
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse

@login_required
def dashboard(request):
    return render(request, "dashboard.html")