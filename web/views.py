from django.shortcuts import render


def index(request):
    """Одностраничный интерфейс. Вся логика — в static/web/app.js, данные — из /api."""
    return render(request, "web/index.html")
