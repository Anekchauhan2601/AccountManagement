from typing import Any, Generic, TypeVar

from fastapi import status
from pydantic import BaseModel
from pydantic.alias_generators import to_camel  # noqa

BaseDataField = TypeVar("BaseDataField", bound=BaseModel)


class BaseResponse(BaseModel, Generic[BaseDataField]):
    """
    Base response class for API responses.
    This class represents a base response structure
    for API responses. It includes fields for status, code,
    and data, which can be customized for specific
    responses.
    """

    success: bool = True
    code: int = status.HTTP_200_OK
    data: BaseDataField | None = None

    def __init__(
        self, data: Any, *, success: bool = True, code: int = status.HTTP_200_OK
    ) -> None:
        super().__init__()
        self.success = success
        self.code = code
        self.data = data


class Base201Response(BaseModel, Generic[BaseDataField]):
    """
    Base response class for API responses.
    This class represents a base response structure
    for API responses. It includes fields for status, code,
    and data, which can be customized for specific
    responses.
    """

    success: bool = True
    code: int = status.HTTP_201_CREATED
    data: BaseDataField | None = None

    def __init__(
        self, data: Any, *, success: bool = True, code: int = status.HTTP_201_CREATED
    ) -> None:
        super().__init__()
        self.success = success
        self.code = code
        self.data = data


class SuccessResponse(BaseModel):
    """
    Response model for a successful response.
    """

    success: bool = True
    code: int = status.HTTP_200_OK
    message: str = "SUCCESS"


class CreatedResponse(BaseModel):
    """
    Response model for a successful creation operation.
    """

    success: bool = True
    code: int = status.HTTP_201_CREATED
    message: str = "Created"


class BadRequestResponse(BaseModel):
    """
    Response model for a bad request.
    """

    success: bool = False
    code: int = status.HTTP_400_BAD_REQUEST
    message: str = "Bad Request"


class UnauthorizedResponse(BaseModel):
    """
    Response model for an unauthorized request.
    """

    success: bool = False
    code: int = status.HTTP_401_UNAUTHORIZED
    message: str = "Unauthorized"


class ForbiddenResponse(BaseModel):
    """
    Response model for a forbidden request.
    """

    success: bool = False
    code: int = status.HTTP_403_FORBIDDEN
    message: str = "Forbidden"


class NotFoundResponse(BaseModel):
    """
    Response model for a not found resource.
    """

    success: bool = False
    code: int = status.HTTP_404_NOT_FOUND
    message: str = "Not Found"


class AlreadyExistsResponse(BaseModel):
    """
    Response model for a resource that already exists.
    """

    success: bool = False
    code: int = status.HTTP_409_CONFLICT
    message: str = "Already Exists"


class InternalServerResponse(BaseModel):
    """
    Response model for an internal server error.
    """

    success: bool = False
    code: int = status.HTTP_500_INTERNAL_SERVER_ERROR
    message: str = "Internal Server Error"


class UnprocessableEntityResponse(BaseModel):
    """
    A custom exception class to raise necessary exceptions in the apps.
    """

    success: bool = False
    code: int = status.HTTP_422_UNPROCESSABLE_ENTITY
    message: str
