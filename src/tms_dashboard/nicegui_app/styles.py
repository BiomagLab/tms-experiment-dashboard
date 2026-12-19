#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""NiceGUI-specific styles and color management - Modern Clean Design"""

def change_color(ui_state, target_label: str, new_status: str):
    """Update the label and icon for a connection or status indicator."""
    color = '#10b981' if new_status == 'success' else '#9ca3af'

    cache_key = f'_cache_color_{target_label}'
    if getattr(ui_state, cache_key, None) == color:
        return
    setattr(ui_state, cache_key, color)

    # Update label if exists in ui_state
    label_key = f'label_{target_label.lower().replace(" ", "_")}'
    if hasattr(ui_state, label_key):
        label = getattr(ui_state, label_key)
        if label:
            label.style(f'color: {color};')
            label.update()

    # Update associated icon if exists
    icon_key = f'icon_{target_label.lower().replace(" ", "_")}'
    if hasattr(ui_state, icon_key):
        icon = getattr(ui_state, icon_key)
        if icon:
            icon.style(f'color: {color};')
            icon.update()

def change_icon(ui_state, target_label: str, new_status: str):
    """Change the icon of a label based on status (for Material Icons/Radio Buttons)."""
    cache_key = f'_cache_icon_{target_label}'
    if getattr(ui_state, cache_key, None) == new_status:
        return
    setattr(ui_state, cache_key, new_status)

    icon_key = f'icon_{target_label.lower().replace(" ", "_")}'
    if hasattr(ui_state, icon_key):
        icon = getattr(ui_state, icon_key)
        if icon:
            icon.name = 'radio_button_unchecked' if new_status == 'neutral' else 'radio_button_checked'
            icon.update()

def get_status(condition: bool) -> str:
    return 'success' if condition else 'neutral'

def change_button(ui_state, target_label: str, new_status: str, colors: tuple = None):
    if colors is None:
        color = '#10b981' if new_status == 'success' else '#9ca3af'
    else:
        color = colors[0] if new_status == 'success' else colors[1]

    # Skip if unchanged
    cache_key = f'_cache_btn_{target_label}'
    if getattr(ui_state, cache_key, None) == color:
        return
    setattr(ui_state, cache_key, color)

    if hasattr(ui_state, target_label):
        button = getattr(ui_state, target_label)
        if button:
            button.style(f'background-color: {color} !important;')
            button.update()

def change_image(ui_state, target_label: str, icon_path):
    """Change the source of a ui.image widget."""
    image_key = f'image_{target_label.lower().replace(" ", "_")}'
    if hasattr(ui_state, image_key):
        image = getattr(ui_state, image_key)
        if image and image.source != icon_path:
            image.set_source(icon_path)
            image.force_reload()

def change_progress_ui(ui_state, target_label: str, value):
    """Update value of a circular progress indicator."""
    key = f'{target_label.lower().replace(" ", "_")}'
    if hasattr(ui_state, key):
        progress_ui = getattr(ui_state, key)
        if progress_ui and progress_ui.value != value:
            progress_ui.set_value(value)
