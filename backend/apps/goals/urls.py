from django.urls import path

from .views import GoalDetailView, GoalListCreateView

urlpatterns = [
    path("", GoalListCreateView.as_view(), name="goals-list-create"),
    path("<int:goal_id>/", GoalDetailView.as_view(), name="goals-detail"),
]
