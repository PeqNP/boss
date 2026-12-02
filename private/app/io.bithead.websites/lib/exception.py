#
# Websites — what a rule raises when it will not do something.
#
# The route turns each into a status code. The message reaches the owner.
#


class ValidationError(Exception):
    """Input that cannot be accepted, with a message meant for the owner."""

    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


class RecordNotFound(Exception):
    """The account has no site with that id."""

    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


class Forbidden(Exception):
    """The caller may not act for the user id in the path.

    The route answers 403.
    """

    def __init__(self, message: str):
        self.message = message
        super().__init__(message)
