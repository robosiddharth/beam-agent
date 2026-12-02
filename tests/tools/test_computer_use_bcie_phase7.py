"""Tests for BCIE Phase 7: Multi-Source Perception Fusion and Priority Ladder."""

import io
import pytest
from unittest.mock import MagicMock

from tools.computer_use.bcie.perception import (
    FusedPerceptionResult,
    MultiSourceReconciler,
    PerceptionCoordinator,
    PerceptionLadderTier,
    PerceptionMode,
    VisualCropper,
)
from tools.computer_use.bcie.world_model import (
    ApplicationContext,
    ComputerState,
    ObservationSource,
    UIElementNode,
)


# ==============================================================================
# 1. Multi-Source DOM & AX Fusion Tests
# ==============================================================================


def test_multi_source_reconciler_dom_and_ax_fusion():
    # DOM elements in local viewport coordinates
    dom_elements = [
        {
            "tag": "button",
            "text": "Submit Form",
            "rect": [50, 100, 120, 40],
            "interactive": True,
            "focused": True,
        },
        {
            "tag": "input",
            "label": "Email Address",
            "rect": [50, 50, 200, 30],
            "interactive": True,
            "focused": False,
        },
    ]

    # OS accessibility tree elements in global screen coordinates
    # Browser window is at (100, 80)
    viewport_offset = (100, 80)
    ax_elements = [
        UIElementNode(
            element_id="ax_btn_1",
            role="button",
            raw_role="push button",
            label="Submit Form",
            bounds=(150, 180, 120, 40),  # Exactly matches 50+100, 100+80
            source=ObservationSource.ACCESSIBILITY,
            focused=True,
        ),
        UIElementNode(
            element_id="ax_address_bar",
            role="text_field",
            raw_role="address bar",
            label="Address and search bar",
            bounds=(100, 40, 600, 30),  # Outside web viewport (browser chrome)
            source=ObservationSource.ACCESSIBILITY,
        ),
    ]

    fused = MultiSourceReconciler.fuse_dom_and_ax(
        dom_elements=dom_elements,
        ax_elements=ax_elements,
        viewport_offset=viewport_offset,
        app_name="chrome",
    )

    assert len(fused) == 3

    # Check Submit Form node
    submit_btn = next((n for n in fused if n.label == "Submit Form"), None)
    assert submit_btn is not None
    assert submit_btn.role == "button"
    assert submit_btn.bounds == (150, 180, 120, 40)  # Correctly translated
    assert submit_btn.focused is True
    assert submit_btn.source == ObservationSource.DOM

    # Check browser address bar preserved from OS AX
    addr_bar = next((n for n in fused if "search bar" in n.label), None)
    assert addr_bar is not None
    assert addr_bar.bounds == (100, 40, 600, 30)


# ==============================================================================
# 2. Visual Cropping & Perceptual Hashing Tests
# ==============================================================================


def _create_synthetic_png(width=100, height=100, color=(255, 0, 0)) -> bytes:
    """Create a raw PNG in memory for testing."""
    from PIL import Image
    img = Image.new("RGB", (width, height), color=color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _create_gradient_png(reverse=False) -> bytes:
    """Create a gradient PNG with directional pixel differences."""
    from PIL import Image
    img = Image.new("L", (100, 100))
    for x in range(100):
        for y in range(100):
            val = 255 - int(x * 2.5) if reverse else int(x * 2.5)
            img.putpixel((x, y), max(0, min(255, val)))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_visual_cropper_roi():
    png_bytes = _create_synthetic_png(200, 200, color=(0, 128, 255))
    crop_b64 = VisualCropper.crop_roi_base64(png_bytes, bounds=(20, 20, 60, 60))

    assert crop_b64 is not None
    assert isinstance(crop_b64, str)
    assert len(crop_b64) > 50

    # Invalid zero bounds returns None
    assert VisualCropper.crop_roi_base64(png_bytes, bounds=(0, 0, 0, 0)) is None
    assert VisualCropper.crop_roi_base64(None, bounds=(10, 10, 10, 10)) is None


def test_visual_cropper_dhash():
    img1 = _create_gradient_png(reverse=False)
    img2 = _create_gradient_png(reverse=False)
    img3 = _create_gradient_png(reverse=True)

    hash1 = VisualCropper.compute_dhash(img1)
    hash2 = VisualCropper.compute_dhash(img2)
    hash3 = VisualCropper.compute_dhash(img3)

    assert hash1 is not None
    assert hash1 == hash2  # Identical images have identical hashes
    assert hash1 != hash3  # Opposing gradient images have different hashes


# ==============================================================================
# 3. Perception Coordinator & Delta Filtering Tests
# ==============================================================================


def test_perception_coordinator_cascade_and_delta():
    coordinator = PerceptionCoordinator()

    # Mock backend with CaptureResult
    mock_backend = MagicMock()
    mock_cap = MagicMock()
    mock_cap.app = "Excel"
    mock_cap.window_title = "Budget_2026.xlsx"
    mock_cap.png_b64 = None
    mock_cap.screenshot = _create_synthetic_png(100, 100)
    mock_cap.elements = [
        {"role": "button", "name": "Calculate", "bounds": [10, 10, 80, 30]},
        {"role": "text_field", "name": "Cell A1", "bounds": [10, 50, 100, 25]},
    ]
    mock_backend.capture.return_value = mock_cap

    # First perception cycle: brand new state -> changed = True
    p1 = coordinator.perceive(
        backend=mock_backend,
        session_id="sess_p7",
        rois=[(10, 10, 80, 30)],
    )

    assert p1.is_delta_changed is True
    assert p1.ladder_tier_used == PerceptionLadderTier.ACCESSIBILITY
    assert len(p1.state.elements) == 2
    assert "roi_0" in p1.roi_crops

    # Second perception cycle without any changes -> changed = False
    p2 = coordinator.perceive(
        backend=mock_backend,
        session_id="sess_p7",
    )
    assert p2.is_delta_changed is False
    assert not p2.diff_from_previous.has_changes()

    # Third perception cycle: simulate UI state change (element added)
    mock_cap.elements = [
        {"role": "button", "name": "Calculate", "bounds": [10, 10, 80, 30]},
        {"role": "text_field", "name": "Cell A1", "bounds": [10, 50, 100, 25]},
        {"role": "dialog", "name": "Warning Alert", "bounds": [50, 50, 200, 150]},
    ]
    p3 = coordinator.perceive(
        backend=mock_backend,
        session_id="sess_p7",
    )
    assert p3.is_delta_changed is True
    assert p3.diff_from_previous.has_changes()
    assert "+1 elements" in p3.diff_from_previous.summary
