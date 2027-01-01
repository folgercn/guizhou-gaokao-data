from django.shortcuts import render

DISCLAIMER_VERSION = "2026-01"


def disclaimer_page(request):
    return render(request, "admissions/disclaimer.html")

