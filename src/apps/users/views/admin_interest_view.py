from __future__ import annotations

from typing import TYPE_CHECKING

from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.authentication.authentication import SessionTokenAuthentication
from apps.users.models import InterestCategory
from apps.users.permissions import CanManageInterestCategories, IsAdminUser
from apps.users.serializers.interest_serializer import InterestCategorySerializer

if TYPE_CHECKING:
    from uuid import UUID

    from rest_framework.request import Request


class AdminInterestCategoriesView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [
        IsAuthenticated,
        IsAdminUser,
        CanManageInterestCategories,
    ]

    @extend_schema(
        summary="List all profile interest categories",
        responses=InterestCategorySerializer(many=True),
        tags=["admin"],
    )
    def get(self, request: Request) -> Response:
        del request
        categories = InterestCategory.objects.all()
        return Response(InterestCategorySerializer(categories, many=True).data)

    @extend_schema(
        summary="Create a profile interest category",
        request=InterestCategorySerializer,
        responses={201: InterestCategorySerializer},
        tags=["admin"],
    )
    def post(self, request: Request) -> Response:
        serializer = InterestCategorySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        category = serializer.save()
        return Response(InterestCategorySerializer(category).data, status=201)


class AdminInterestCategoryDetailView(APIView):
    authentication_classes = [SessionTokenAuthentication]
    permission_classes = [
        IsAuthenticated,
        IsAdminUser,
        CanManageInterestCategories,
    ]

    def _get_category(self, category_id: UUID) -> InterestCategory:
        category = InterestCategory.objects.filter(pk=category_id).first()
        if category is None:
            raise NotFound("Interest category not found.")
        return category

    @extend_schema(
        summary="Get a profile interest category",
        responses=InterestCategorySerializer,
        tags=["admin"],
    )
    def get(self, request: Request, category_id: UUID) -> Response:
        del request
        category = self._get_category(category_id)
        return Response(InterestCategorySerializer(category).data)

    @extend_schema(
        summary="Update a profile interest category",
        request=InterestCategorySerializer,
        responses=InterestCategorySerializer,
        tags=["admin"],
    )
    def patch(self, request: Request, category_id: UUID) -> Response:
        category = self._get_category(category_id)
        serializer = InterestCategorySerializer(
            category,
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        category = serializer.save()
        return Response(InterestCategorySerializer(category).data)

    @extend_schema(
        summary="Deactivate a profile interest category",
        responses={204: None},
        tags=["admin"],
    )
    def delete(self, request: Request, category_id: UUID) -> Response:
        del request
        category = self._get_category(category_id)
        if category.is_active:
            category.is_active = False
            category.save(update_fields=["is_active", "updated_at"])
        return Response(status=204)
