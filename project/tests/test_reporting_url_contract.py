"""Inspect registered routes; report data must not enter URL parameters."""

import re

from fastapi.routing import APIRoute

from main import create_app


def test_registered_report_routes_have_no_queries_and_only_opaque_id_paths():
    allowed_path_names = {
        "id", "report_id", "reference_code", "operation_id", "draft_id",
        "preparation_id", "transcription_id", "addition_id", "question_set_id",
    }
    report_routes = [route for route in create_app().routes if isinstance(route, APIRoute)
                     and (route.path == "/reports" or route.path.startswith("/reports/"))]
    if not report_routes:
        raise AssertionError("report_route_inventory_empty")
    for route in report_routes:
        names = set(re.findall(r"\{([^}:]+)(?::[^}]+)?\}", route.path))
        if not names <= allowed_path_names:
            raise AssertionError("report_path_parameter_must_be_opaque_id")
        pending = [route.dependant]
        visited = set()
        while pending:
            dependency = pending.pop()
            if id(dependency) in visited:
                continue
            visited.add(id(dependency))
            if dependency.query_params:
                raise AssertionError("report_query_parameters_forbidden")
            if any(param.name not in allowed_path_names for param in dependency.path_params):
                raise AssertionError("report_path_parameter_must_be_opaque_id")
            pending.extend(dependency.dependencies)
