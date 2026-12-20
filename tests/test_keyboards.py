"""Tests for user main menu keyboard admin button visibility."""

from keyboards.user_kb import main_menu_kb


def _all_callback_data(markup) -> list[str]:
    return [
        btn.callback_data
        for row in markup.inline_keyboard
        for btn in row
        if btn.callback_data is not None
    ]


def test_main_menu_hides_admin_button_for_regular_user() -> None:
    callbacks = _all_callback_data(main_menu_kb(is_admin=False))
    assert "a:home" not in callbacks


def test_main_menu_shows_admin_button_for_admin() -> None:
    callbacks = _all_callback_data(main_menu_kb(is_admin=True))
    assert "a:home" in callbacks
