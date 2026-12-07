from django.shortcuts import render


def csrf_failure(request, reason=""):
    return render(request, "403.html", {"csrf_problem": True}, status=403)