from django.shortcuts import render


def index(request):
    """Одностраничный интерфейс. Вся логика — в static/web/app.js, данные — из /api."""
    return render(request, "web/index.html")


# Реакция → поза, эффект и когда появляется. Совпадает с REACTIONS в static/web/app.js.
EMOTIONS = [
    ("calm", "calm", "", "", "Спокоен", "обычное состояние, ровное настроение"),
    ("happy", "happy", "", "", "Радость", "реакция happy от модели"),
    ("excited", "excited", "", "✨", "Восторг", "радость, когда настроение заметно выросло"),
    ("laugh", "laugh", "laugh", "✨", "Смех", "реакция laugh — смешная реплика"),
    ("surprised", "surprised", "surprised", "❗", "Удивление", "реакция surprised"),
    ("shocked", "shocked", "surprised", "", "Шок", "запасная поза для сильного удивления"),
    ("sad", "pensive", "sad", "💧", "Грусть", "реакция sad или низкая радость (временная поза + фильтр)"),
    ("annoyed", "skeptical", "annoyed", "💢", "Раздражение", "реакция annoyed или высокое раздражение"),
    ("tired", "calm", "tired", "💤", "Усталость", "низкая энергия (временная поза + фильтр)"),
    ("thinking", "thinking", "", "", "Думает", "пока печатает ответ"),
    ("confused", "confused", "confused", "❓", "Растерян", "ошибка сервиса или нет связи"),
    ("wave", "wave", "", "", "Привет", "когда пишет первым"),
    ("idea", "idea", "", "💡", "Идея", "ответ со ссылкой на новость"),
    ("ok", "ok", "", "", "Окей", "принял просьбу о стиле или сброс стиля"),
    ("proud", "proud", "", "", "Доволен собой", "запасная поза"),
    ("explain", "explain", "", "", "Объясняет", "запасная поза"),
]


def emotions(request):
    """Витрина всех эмоций аватара: позы, эффекты и когда они появляются."""
    items = [dict(zip(("key", "img", "cls", "fx", "title", "when"), e)) for e in EMOTIONS]
    return render(request, "web/emotions.html", {"items": items})
