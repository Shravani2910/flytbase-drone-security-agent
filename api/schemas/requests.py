"""Validated API request bodies."""

from pydantic import BaseModel, constr


class AnalystQueryRequest(BaseModel):
    question: constr(strip_whitespace=True, min_length=1, max_length=1000)
