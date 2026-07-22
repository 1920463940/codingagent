"""Single runtime version source for codingAgent."""

VERSION = "1.14.0"
__version__ = VERSION


def api_version() -> str:
    return f"V{VERSION}"
