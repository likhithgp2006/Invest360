from django.urls import path

from .views import (
    CourseOverviewView,
    GlossaryListView,
    LessonDetailView,
    LessonProgressUpdateView,
    LessonQuizSubmitView,
)

urlpatterns = [
    path("course/", CourseOverviewView.as_view(), name="learn-course"),
    path("lessons/<str:lesson_id>/", LessonDetailView.as_view(), name="learn-lesson-detail"),
    path("lessons/<str:lesson_id>/progress/", LessonProgressUpdateView.as_view(), name="learn-lesson-progress"),
    path("lessons/<str:lesson_id>/quiz/", LessonQuizSubmitView.as_view(), name="learn-lesson-quiz"),
    path("glossary/", GlossaryListView.as_view(), name="learn-glossary"),
]
