"""Tests for user menu and explore keyboards."""

from keyboards.user_kb import explore_menu_kb, main_menu_kb, project_detail_kb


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


def test_explore_menu_has_bots_and_websites_buttons() -> None:
    callbacks = _all_callback_data(explore_menu_kb([]))
    assert "u:cat:bots:0" in callbacks
    assert "u:cat:websites:0" in callbacks


def test_project_detail_has_report_issue_button() -> None:
    callbacks = _all_callback_data(
        project_detail_kb({"id": 42, "bot_url": "https://t.me/testbot"}, back_cb="u:cat:bots:0")
    )
    assert "u:issue:42" in callbacks
