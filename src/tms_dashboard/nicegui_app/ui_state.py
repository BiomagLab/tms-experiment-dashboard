#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Per-client UI state management."""

class DashboardUI:
    """UI elements and update revisions for one dashboard client."""

    def __init__(self, client_id: str | None = None):
        self.client_id = client_id
        self.update_errors = {}

        # Connection icons/labels
        self.icon_emg = None
        self.label_emg = None
        self.icon_robot = None
        self.label_robot = None
        self.icon_camera = None
        self.label_camera = None
        
        self.image_head = None
        self.image_coil = None
        self.image_probe = None

        self.icon_image_fiducials = None
        self.label_image_fiducials = None
        self.icon_tracker_fiducials = None
        self.label_tracker_fiducials = None

        # Robot status icons/labels
        self.icon_target = None
        self.label_target = None
        self.icon_coil = None
        self.label_coil = None
        self.icon_moving = None
        self.label_moving = None
        
        # Indicators
        self.force_indicator = None
        
        # Plots
        self.displacement_plot = None
        self.rotation_plot = None
        self.mep_plot = None
        self.last_displacement_revision = None
        self.last_rotation_revision = None
        self.last_mep_revision = None
        
        # Navigation Buttons
        self.navigation_button = None
        self.upward_robot_button = None
        self.active_robot_button = None
        self.free_drive_button = None
