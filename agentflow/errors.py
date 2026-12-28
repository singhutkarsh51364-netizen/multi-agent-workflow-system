"""Problems the person using the app can understand and act on. Their text is shown as it is."""


class UserError(ValueError):
    status = 400


class NotSignedIn(UserError):
    status = 401


class NotAllowed(UserError):
    status = 403


class NotFound(UserError):
    status = 404


class TooManyTries(UserError):
    status = 429
