from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts_auth.mixins import UserScopedMixin
from apps.portfolio.models import Holding
from .models import Goal
from .serializers import GoalSerializer


class GoalListCreateView(UserScopedMixin, APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        goals = self.get_user_queryset(Goal)
        holdings = list(self.get_user_queryset(Holding))
        total_portfolio_value = round(sum(float(h.current_value) for h in holdings), 2)
        serializer = GoalSerializer(goals, many=True, context={"holdings": holdings})
        return Response(
            {
                "goals": serializer.data,
                "total_portfolio_value": total_portfolio_value,
            }
        )

    def post(self, request):
        holdings = list(self.get_user_queryset(Holding))
        serializer = GoalSerializer(data=request.data, context={"holdings": holdings})
        serializer.is_valid(raise_exception=True)
        goal = serializer.save(user=request.user)
        return Response(
            {"goal": GoalSerializer(goal, context={"holdings": holdings}).data},
            status=status.HTTP_201_CREATED,
        )


class GoalDetailView(UserScopedMixin, APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, goal_id: int):
        goal = self.get_user_object_or_404(Goal, id=goal_id)
        holdings = list(self.get_user_queryset(Holding))
        serializer = GoalSerializer(
            goal, data=request.data, partial=True, context={"holdings": holdings}
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response({"goal": serializer.data})

    def delete(self, request, goal_id: int):
        goal = self.get_user_object_or_404(Goal, id=goal_id)
        goal.delete()
        return Response({"detail": "Goal deleted."}, status=status.HTTP_200_OK)
