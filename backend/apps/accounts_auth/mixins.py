"""
Multi-tenant access control mixins.
Every API view dealing with user-owned records MUST inherit UserScopedMixin
so queryset filtering by request.user cannot be accidentally omitted.
"""
from django.http import Http404


class UserScopedMixin:
    """Enforces strict per-user queryset filtering and 404 on cross-user object access."""

    def get_user_queryset(self, model_or_qs):
        user = getattr(self.request, "user", None)
        if not user or not user.is_authenticated:
            raise Http404("Authentication required.")
        if hasattr(model_or_qs, "objects"):
            return model_or_qs.objects.filter(user=user)
        return model_or_qs.filter(user=user)

    def get_user_object_or_404(self, model_or_qs, **lookup):
        qs = self.get_user_queryset(model_or_qs)
        obj = qs.filter(**lookup).first()
        if obj is None:
            raise Http404("Record not found.")
        return obj
