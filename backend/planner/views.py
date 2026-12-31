from __future__ import annotations

from datetime import UTC

from rest_framework import serializers
from rest_framework.decorators import api_view
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import exception_handler

from .errors import PlannerError
from .geocoding import search_places
from .services import MAX_CORRIDOR_POINTS, forecast_corridor, plan_trip

MAX_LOAD_LB = 100_000


class PlaceSerializer(serializers.Serializer):
    label = serializers.CharField(max_length=300)
    lat = serializers.FloatField(min_value=-85, max_value=85)
    lon = serializers.FloatField(min_value=-180, max_value=180)


class NaiveDateTimeField(serializers.DateTimeField):
    """A wall-clock time with no zone. The service reads it as local time at the origin."""

    def enforce_timezone(self, value):
        return value.replace(tzinfo=None)


class TripSerializer(serializers.Serializer):
    origin = PlaceSerializer()
    destination = PlaceSerializer()
    departure = NaiveDateTimeField()
    load_lb = serializers.IntegerField(min_value=1, max_value=MAX_LOAD_LB)
    interval_miles = serializers.ChoiceField(choices=[10, 25, 50])


class CorridorSerializer(serializers.Serializer):
    points = serializers.ListField(
        child=serializers.ListField(
            child=serializers.FloatField(min_value=-180, max_value=180), min_length=2, max_length=2
        ),
        min_length=1,
        max_length=MAX_CORRIDOR_POINTS,
    )
    departure = serializers.DateTimeField(default_timezone=UTC)
    load_lb = serializers.IntegerField(min_value=1, max_value=MAX_LOAD_LB)


@api_view(["GET"])
def places(request: Request) -> Response:
    query = request.query_params.get("q", "").strip()
    return Response(search_places(query) if len(query) >= 3 else [])


@api_view(["POST"])
def plans(request: Request) -> Response:
    trip = TripSerializer(data=request.data)
    trip.is_valid(raise_exception=True)
    return Response(plan_trip(**trip.validated_data))


@api_view(["POST"])
def corridor(request: Request) -> Response:
    area = CorridorSerializer(data=request.data)
    area.is_valid(raise_exception=True)
    data = area.validated_data
    return Response(
        forecast_corridor(
            points=[(lat, lon) for lat, lon in data["points"]],
            departure=data["departure"],
            load_lb=data["load_lb"],
        )
    )


def handle_error(error: Exception, context: dict) -> Response | None:
    """Send every failure as ``{"error": "..."}`` so the interface has one shape to show."""
    if isinstance(error, PlannerError):
        return Response({"error": str(error)}, status=error.status_code)
    response = exception_handler(error, context)
    if response is not None:
        response.data = {"error": _first_message(response.data)}
    return response


def _first_message(data) -> str:
    while isinstance(data, dict | list) and data:
        if isinstance(data, dict):
            field, data = next(iter(data.items()))
            named = field not in ("detail", "non_field_errors")
            if named and isinstance(data, list) and data and isinstance(data[0], str):
                return f"{field.replace('_', ' ').capitalize()}: {data[0]}"
        else:
            data = data[0]
    return str(data)
