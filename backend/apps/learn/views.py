import json
from pathlib import Path
from django.conf import settings
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts_auth.mixins import UserScopedMixin
from .models import LessonProgress, QuizAttempt, UserBadge

CONTENT_DIR = Path(settings.PROJECT_ROOT) / "content"


def _load_course() -> dict:
    return json.loads((CONTENT_DIR / "course.json").read_text(encoding="utf-8"))


def _load_lesson(lesson_id: str) -> dict | None:
    safe_id = Path(lesson_id).name
    path = CONTENT_DIR / "lessons" / f"{safe_id}.json"
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _load_glossary() -> list[dict]:
    return json.loads((CONTENT_DIR / "glossary.json").read_text(encoding="utf-8"))


def _award_level_badges_if_earned(user):
    course = _load_course()
    completed_ids = set(
        LessonProgress.objects.filter(user=user, status="completed").values_list("lesson_id", flat=True)
    )
    for lvl in course.get("levels", []):
        lesson_ids = lvl.get("lessons", [])
        if lesson_ids and all(lid in completed_ids for lid in lesson_ids):
            UserBadge.objects.get_or_create(
                user=user,
                badge_code=f"level_{lvl['level']}_complete",
                defaults={"title": f"Completed {lvl['title']}"},
            )


class CourseOverviewView(UserScopedMixin, APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        course = _load_course()
        progress_map = {
            p.lesson_id: p
            for p in self.get_user_queryset(LessonProgress)
        }
        badges = [
            {"badge_code": b.badge_code, "title": b.title, "earned_at": b.earned_at.isoformat()}
            for b in self.get_user_queryset(UserBadge)
        ]

        next_lesson = None
        levels_out = []
        for lvl in course.get("levels", []):
            lessons_out = []
            completed_count = 0
            for lid in lvl.get("lessons", []):
                meta = _load_lesson(lid)
                if not meta:
                    continue
                prog = progress_map.get(lid)
                st = prog.status if prog else "not_started"
                if st == "completed":
                    completed_count += 1
                elif next_lesson is None:
                    next_lesson = {
                        "id": lid,
                        "title": meta["title"],
                        "level": lvl["level"],
                        "estimatedMinutes": meta.get("estimatedMinutes", 5),
                    }
                lessons_out.append(
                    {
                        "id": lid,
                        "title": meta["title"],
                        "summary": meta.get("summary", ""),
                        "estimatedMinutes": meta.get("estimatedMinutes", 5),
                        "status": st,
                        "best_score": prog.best_score if prog else 0,
                        "reviewed": meta.get("reviewed", False),
                    }
                )
            total_in_lvl = len(lessons_out)
            levels_out.append(
                {
                    "level": lvl["level"],
                    "title": lvl["title"],
                    "description": lvl["description"],
                    "completed_count": completed_count,
                    "total_count": total_in_lvl,
                    "progress_pct": round((completed_count / total_in_lvl) * 100) if total_in_lvl else 0,
                    "lessons": lessons_out,
                }
            )

        return Response(
            {
                "levels": levels_out,
                "next_lesson": next_lesson,
                "badges": badges,
            }
        )


class LessonDetailView(UserScopedMixin, APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, lesson_id: str):
        lesson = _load_lesson(lesson_id)
        if not lesson:
            return Response({"detail": "Lesson not found."}, status=status.HTTP_404_NOT_FOUND)

        course = _load_course()
        flat_ids = [lid for lvl in course.get("levels", []) for lid in lvl.get("lessons", [])]
        idx = flat_ids.index(lesson_id) if lesson_id in flat_ids else -1
        prev_id = flat_ids[idx - 1] if idx > 0 else None
        next_id = flat_ids[idx + 1] if 0 <= idx < len(flat_ids) - 1 else None

        prog = self.get_user_queryset(LessonProgress).filter(lesson_id=lesson_id).first()
        return Response(
            {
                "lesson": lesson,
                "progress": {
                    "status": prog.status if prog else "not_started",
                    "best_score": prog.best_score if prog else 0,
                    "completed_at": prog.completed_at.isoformat() if prog and prog.completed_at else None,
                },
                "prev_lesson_id": prev_id,
                "next_lesson_id": next_id,
            }
        )


class LessonProgressUpdateView(UserScopedMixin, APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, lesson_id: str):
        if not _load_lesson(lesson_id):
            return Response({"detail": "Lesson not found."}, status=status.HTTP_404_NOT_FOUND)

        new_status = (request.data.get("status") or "completed").strip()
        if new_status not in ("not_started", "in_progress", "completed"):
            return Response({"detail": "Invalid status."}, status=status.HTTP_400_BAD_REQUEST)

        prog, _ = LessonProgress.objects.get_or_create(
            user=request.user, lesson_id=lesson_id
        )
        prog.status = new_status
        if new_status == "completed" and not prog.completed_at:
            prog.completed_at = timezone.now()
        prog.save()

        if new_status == "completed":
            _award_level_badges_if_earned(request.user)

        return Response({"lesson_id": lesson_id, "status": prog.status})


class LessonQuizSubmitView(UserScopedMixin, APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, lesson_id: str):
        lesson = _load_lesson(lesson_id)
        if not lesson:
            return Response({"detail": "Lesson not found."}, status=status.HTTP_404_NOT_FOUND)

        answers = request.data.get("answers", [])
        quiz = lesson.get("quiz", [])
        if not isinstance(answers, list) or len(answers) != len(quiz):
            return Response(
                {"detail": f"Expected {len(quiz)} answers."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        score = 0
        results = []
        for idx, q in enumerate(quiz):
            chosen = answers[idx]
            correct_idx = q.get("correctIndex")
            is_correct = chosen == correct_idx
            if is_correct:
                score += 1
            results.append(
                {
                    "question_index": idx,
                    "chosen": chosen,
                    "correctIndex": correct_idx,
                    "is_correct": is_correct,
                    "explanation": q.get("explanation", ""),
                }
            )

        passed = score >= 3
        QuizAttempt.objects.create(
            user=request.user,
            lesson_id=lesson_id,
            score=score,
            total_questions=len(quiz),
            passed=passed,
            answers_json=answers,
        )

        prog, _ = LessonProgress.objects.get_or_create(user=request.user, lesson_id=lesson_id)
        if score > prog.best_score:
            prog.best_score = score
        if passed:
            prog.status = "completed"
            if not prog.completed_at:
                prog.completed_at = timezone.now()
        elif prog.status == "not_started":
            prog.status = "in_progress"
        prog.save()

        if passed:
            _award_level_badges_if_earned(request.user)

        return Response(
            {
                "score": score,
                "total": len(quiz),
                "passed": passed,
                "results": results,
                "status": prog.status,
            }
        )


class GlossaryListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        terms = _load_glossary()
        q = (request.query_params.get("q") or "").strip().lower()
        if q:
            terms = [
                t
                for t in terms
                if q in t["term"].lower() or q in t["short"].lower() or q in t["long"].lower()
            ]
        return Response({"terms": terms})
