from pydantic import BaseModel as _BaseModel


class BaseModel(_BaseModel):
    """
    Customized Pydantic BaseModel with additional configuration options.
    """

    class Config:
        """
        Configuration options for the BaseModel.
        """

        from_attributes = True
