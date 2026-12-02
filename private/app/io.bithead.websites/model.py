#
# Network models for Websites.
#
# Website is the list row and the record. One shape. publicPath is computed
# from the short name. publishedAt is null until the first zip is accepted.
#

from pydantic import BaseModel
from typing import Optional


class Website(BaseModel):
    """One site, as the list and the document both read it."""

    id: int
    name: str
    shortName: str
    publicPath: str
    publishedAt: Optional[str]


class WebsiteCreate(BaseModel):
    """What creating a site sends. The short name is chosen once."""

    name: str
    shortName: str


class WebsiteUpdate(BaseModel):
    """What renaming a site sends. The short name stays where it is."""

    name: str
