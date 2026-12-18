"""Reusable mocked HTTP responses; no test performs network I/O."""

from unittest.mock import Mock


def json_response(payload):
    response = Mock()
    response.json.return_value = payload
    response.raise_for_status.return_value = None
    return response
