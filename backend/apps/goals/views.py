from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.portfolio.models import Holding
from .models import Goal
from .serializers import GoalSerializer


class GoalListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        goals = Goal.objects.filter(user=request.user)
        holdings = list(Holding.objects.filter(user=request.user))
        total_portfolio_value = round(sum(float(h.current_value) for h in holdings), 2)
        serializer = GoalSerializer(goals, many=True, context={"holdings": holdings})
        return Response(
            {
                "goals": serializer.data,
                "total_portfolio_value": total_portfolio_value,
            }
        )

    def post(self, request):
        holdings = list(Holding.objects.filter(user=request.user))
        serializer = GoalSerializer(data=request.data, context={"holdings": holdings})
        serializer.is_valid(raise_exception=True)
        goal = serializer.save(user=request.user)
        return Response(
            {"goal": GoalSerializer(goal, context={"holdings": holdings}).data},
            status=status.HTTP_201_CREATED,
        )


class GoalDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, goal_id: int):
        goal = get_object_or_404(Goal, id=goal_id, user=request.user)
        holdings = list(Holding.objects.filter(user=request.user))
        serializer = GoalSerializer(
            goal, data=request.data, partial=True, context={"holdings": holdings}
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response({"goal": serializer.data})

    def delete(self, request, goal_id: int):
        goal = get_object_or_404(Goal, id=goal_id, user=request.user)
        goal.delete()
        return Response({"detail": "Goal deleted."}, status=status.HTTP_200_OK)
