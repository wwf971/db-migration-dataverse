"""Built-in plugins register APIs, message actions and scans when the API registry loads."""


def register() -> None:
    from dmt.plugins import option_set_excel  # noqa: F401
    from dmt.plugins import er_diagram_html  # noqa: F401
    from dmt.plugins import mig_table_order_excel  # noqa: F401
