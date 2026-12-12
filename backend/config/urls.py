from pathlib import Path
from django.conf import settings
from django.contrib import admin
from django.http import FileResponse, Http404
from django.shortcuts import redirect
from django.urls import include, path


def serve_frontend_file(request, sub_path: str):
    frontend_root = Path(settings.FRONTEND_DIR).resolve()
    target = (frontend_root / sub_path).resolve()
    if not str(target).startswith(str(frontend_root)) or not target.is_file():
        raise Http404("Frontend asset not found")
    return FileResponse(open(target, "rb"))


def frontend_root_redirect(request):
    return redirect("/pages/dashboard.html")


urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/auth/", include("apps.accounts_auth.urls")),
    path("api/brokers/", include("apps.brokers.urls")),
    path("api/portfolio/", include("apps.portfolio.urls")),
    path("api/goals/", include("apps.goals.urls")),
    path("api/reports/", include("apps.reports.urls")),
    path("api/learn/", include("apps.learn.urls")),
    path("api/lab/", include("apps.lab.urls")),
    # Serve plain HTML/CSS/JS frontend from the same origin for seamless OAuth redirects
    path("", frontend_root_redirect, name="frontend-root"),
    path("pages/<path:sub_path>", lambda req, sub_path: serve_frontend_file(req, f"pages/{sub_path}")),
    path("css/<path:sub_path>", lambda req, sub_path: serve_frontend_file(req, f"css/{sub_path}")),
    path("js/<path:sub_path>", lambda req, sub_path: serve_frontend_file(req, f"js/{sub_path}")),
    path("components/<path:sub_path>", lambda req, sub_path: serve_frontend_file(req, f"components/{sub_path}")),
    path("assets/<path:sub_path>", lambda req, sub_path: serve_frontend_file(req, f"assets/{sub_path}")),
]
