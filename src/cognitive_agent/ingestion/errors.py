class ActivityWatchError(Exception):
    pass


class ActivityWatchUnavailableError(ActivityWatchError):
    pass


class ActivityWatchTimeoutError(ActivityWatchError):
    pass


class ActivityWatchResponseError(ActivityWatchError):
    pass


class WindowBucketNotFoundError(ActivityWatchError):
    pass
