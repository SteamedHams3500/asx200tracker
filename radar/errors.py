"""Expected failures. Bugs stay as ordinary exceptions."""


class RadarError(Exception):
    """Base type for failures a caller can report without a stack trace."""


class ConfigError(RadarError):
    """config.yaml or the environment is missing or inconsistent."""


class DataProviderError(RadarError):
    """A market-data fetch failed and no cached copy could answer the request."""
