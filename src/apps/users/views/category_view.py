from uuid import UUID

from django.db import transaction
from django.db.models import QuerySet
from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import AuthenticationFailed, NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.authentication.authentication import SessionTokenAuthentication
from apps.users.models import InterestCategory, User, UserProfile
from apps.users.serializers.interest_serializer import (
    InterestCategorySelectionSerializer,
    InterestCategorySerializer,
    SelectedInterestCategoriesSerializer,
)


def _authenticated_user(request: Request) -> User:
    if not isinstance(request.user, User):
        raise AuthenticationFailed("Authentication is required.")
    return request.user


def _active_categories() -> QuerySet[InterestCategory]:
    return InterestCategory.objects.filter(is_active=True)


def _selected_categories(user: User) -> QuerySet[InterestCategory]:
    return _active_categories().filter(profiles__user=user).distinct()


def _selection_response(user: User) -> Response:
    return Response(
        SelectedInterestCategoriesSerializer(
            {"categories": _selected_categories(user)}
        ).data
    )


def _replace_selection(user: User, request: Request) -> Response:
    serializer = InterestCategorySelectionSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    categories = serializer.validated_data["category_ids"]
    with transaction.atomic():
        profile, _ = UserProfile.objects.select_for_update().get_or_create(user=user)
        profile.interests.set(categories)
    return _selection_response(user)


class InterestCategoriesView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="List all active interest categories",
        responses=InterestCategorySerializer(many=True),
        tags=["users"],
    )
    def get(self, request: Request) -> Response:
        del request
        return Response(
            InterestCategorySerializer(_active_categories(), many=True).data
        )


class InterestCategoryDetailView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Get one active interest category",
        responses=InterestCategorySerializer,
        tags=["users"],
    )
    def get(self, request: Request, category_id: UUID) -> Response:
        del request
        category = _active_categories().filter(pk=category_id).first()
        if category is None:
            raise NotFound("Active interest category not found.")
        return Response(InterestCategorySerializer(category).data)


class MyInterestCategoriesView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Get my selected interest categories",
        responses=SelectedInterestCategoriesSerializer,
        tags=["users"],
    )
    def get(self, request: Request) -> Response:
        return _selection_response(_authenticated_user(request))

    @extend_schema(
        summary="Replace my selected interest categories",
        request=InterestCategorySelectionSerializer,
        responses=SelectedInterestCategoriesSerializer,
        tags=["users"],
    )
    def put(self, request: Request) -> Response:
        return _replace_selection(_authenticated_user(request), request)


def get_selected_categories_response(user: User) -> Response:
    return _selection_response(user)


def replace_selected_categories(user: User, request: Request) -> Response:
    return _replace_selection(user, request)
