"""OpenAPI shape of 422 bodies that routes raise themselves.

Pydantic rejections keep the list of issues from main.validation_error; a route that
refuses an input on its own sends a code ({"code": ...}) or a sentence instead.
"""

from typing import Any

from pydantic import BaseModel


class Issue(BaseModel):
    type: str
    loc: list[str | int]
    msg: str


class Code(BaseModel):
    code: str


class Unprocessable(BaseModel):
    detail: list[Issue] | Code | str


unprocessable: dict[int | str, dict[str, Any]] = {422: {"model": Unprocessable}}
# FastAPI files a model under the route's own media type; an event stream still refuses in JSON.
unprocessable_json: dict[int | str, dict[str, Any]] = {
    422: {
        "description": "Validation Error",
        "content": {
            "application/json": {
                "schema": {"$ref": "#/components/schemas/Unprocessable"}
            }
        },
    }
}
