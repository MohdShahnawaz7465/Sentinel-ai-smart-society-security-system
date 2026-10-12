from ui.components import create_sidebar_button


def build_sidebar(parent, menu_items):

    """
    menu_items = [
        ("🏠 Dashboard", show_dashboard),
        ("👤 Residents", show_residents),
        ...
    ]
    """

    buttons = []

    for text, command in menu_items:

        btn = create_sidebar_button(
            parent,
            text,
            command
        )

        btn.pack(fill="x", padx=15, pady=8)

        buttons.append(btn)

    return buttons