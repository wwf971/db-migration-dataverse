"""Built-in plugins register APIs, message actions and scans when the API registry loads."""


def register() -> None:
    from dmt.plugins import option_set_excel  # noqa: F401
