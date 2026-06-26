class StarmapError(Exception):
    pass


class AuthError(StarmapError):
    pass


class StorageError(StarmapError):
    pass


class AIError(StarmapError):
    pass
