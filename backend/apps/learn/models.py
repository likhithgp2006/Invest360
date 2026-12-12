from django.conf import settings
from django.db import models


class LessonProgress(models.Model):
    STATUS_CHOICES = [
        ("not_started", "Not Started"),
        ("in_progress", "In Progress"),
        ("completed", "Completed"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="lesson_progress",
        db_index=True,
    )
    lesson_id = models.CharField(max_length=80, db_index=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="not_started")
    best_score = models.IntegerField(default=0)
    completed_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "lesson_id"], name="uniq_user_lesson_progress")
        ]
        indexes = [models.Index(fields=["user", "status"])]


class QuizAttempt(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="quiz_attempts",
        db_index=True,
    )
    lesson_id = models.CharField(max_length=80, db_index=True)
    score = models.IntegerField()
    total_questions = models.IntegerField(default=4)
    passed = models.BooleanField(default=False)
    answers_json = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "lesson_id"])]


class UserBadge(models.Model):
    """Personal educational badges only — never shared or ranked."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="learn_badges",
        db_index=True,
    )
    badge_code = models.CharField(max_length=64)
    title = models.CharField(max_length=120)
    earned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "badge_code"], name="uniq_user_badge")
        ]
        ordering = ["-earned_at"]
