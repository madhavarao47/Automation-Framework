"""Framework-specific exception hierarchy."""


class FrameworkError(Exception):
    """Base class for all framework errors."""


class ConfigurationError(FrameworkError):
    """Raised when configuration is missing or invalid."""


class BrowserError(FrameworkError):
    """Raised when a browser cannot be launched or configured."""


class APIClientError(FrameworkError):
    """Raised when an API call fails at the transport level."""


class AuthenticationError(FrameworkError):
    """Raised when authentication against the system under test fails."""


class DatabaseError(FrameworkError):
    """Raised for database connectivity or query failures."""


class TestDataError(FrameworkError):
    """Raised when test data cannot be loaded or is malformed."""

    __test__ = False  # prevent PyTest from collecting this as a test class
