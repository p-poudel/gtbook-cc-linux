"""Custom Cairo widgets for GTK4: Interactive 5-Point Fan Curve Editor & RGB Preview."""

from __future__ import annotations

from typing import Callable

import gi  # type: ignore

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # type: ignore


class FanCurveCanvas(Gtk.DrawingArea):
    """Interactive Cairo 5-point temperature-to-PWM fan curve editor."""

    def __init__(
        self,
        points: list[list[int]] | None = None,
        on_changed: Callable[[list[list[int]]], None] | None = None,
    ) -> None:
        super().__init__()
        self.points: list[list[int]] = points or [[40, 25], [50, 40], [65, 60], [75, 80], [85, 95]]
        self.on_changed = on_changed
        self._drag_idx: int | None = None

        self.set_content_width(480)
        self.set_content_height(220)
        self.set_hexpand(True)
        self.set_focusable(True)
        self.set_accessible_role(Gtk.AccessibleRole.SLIDER)
        self.set_draw_func(self._draw)

        drag = Gtk.GestureDrag.new()
        drag.connect("drag-begin", self._on_drag_begin)
        drag.connect("drag-update", self._on_drag_update)
        drag.connect("drag-end", self._on_drag_end)
        self.add_controller(drag)

        self._drag_start_x = 0.0
        self._drag_start_y = 0.0

    def set_points(self, points: list[list[int]]) -> None:
        self.points = [list(p) for p in points]
        self.queue_draw()

    def _bounds(self, width: int, height: int) -> tuple[float, float, float, float]:
        pad_l, pad_r, pad_t, pad_b = 44.0, 18.0, 16.0, 28.0
        return pad_l, pad_t, max(10.0, width - pad_l - pad_r), max(10.0, height - pad_t - pad_b)

    def _to_px(self, temp: float, pct: float, x0: float, y0: float, w: float, h: float) -> tuple[float, float]:
        nx = (temp - 30.0) / 70.0  # 30C..100C
        ny = pct / 100.0
        return x0 + nx * w, y0 + (1.0 - ny) * h

    def _from_px(self, px: float, py: float, x0: float, y0: float, w: float, h: float) -> tuple[int, int]:
        temp = int(round(30.0 + ((px - x0) / w) * 70.0))
        pct = int(round((1.0 - (py - y0) / h) * 100.0))
        return max(30, min(100, temp)), max(0, min(100, pct))

    def _on_drag_begin(self, _gesture: Gtk.GestureDrag, x: float, y: float) -> None:
        self._drag_start_x = x
        self._drag_start_y = y
        x0, y0, w, h = self._bounds(self.get_width(), self.get_height())
        best_idx = None
        best_dist = 24.0
        for idx, (t, p) in enumerate(self.points):
            px, py = self._to_px(t, p, x0, y0, w, h)
            dist = ((px - x) ** 2 + (py - y) ** 2) ** 0.5
            if dist < best_dist:
                best_dist = dist
                best_idx = idx
        self._drag_idx = best_idx

    def _on_drag_update(self, _gesture: Gtk.GestureDrag, off_x: float, off_y: float) -> None:
        if self._drag_idx is None:
            return
        x0, y0, w, h = self._bounds(self.get_width(), self.get_height())
        t, p = self._from_px(self._drag_start_x + off_x, self._drag_start_y + off_y, x0, y0, w, h)
        # Keep monotonic order with 2C separation
        if self._drag_idx > 0:
            t = max(t, self.points[self._drag_idx - 1][0] + 2)
        if self._drag_idx < len(self.points) - 1:
            t = min(t, self.points[self._drag_idx + 1][0] - 2)
        self.points[self._drag_idx] = [t, p]
        self.queue_draw()

    def _on_drag_end(self, _gesture: Gtk.GestureDrag, _ox: float, _oy: float) -> None:
        if self._drag_idx is not None and self.on_changed:
            self.on_changed([list(pt) for pt in self.points])
        self._drag_idx = None

    def _draw(self, _area: Gtk.DrawingArea, cr, width: int, height: int) -> None:
        x0, y0, w, h = self._bounds(width, height)

        # Grid & labels
        cr.set_line_width(1.0)
        for pct in (0, 25, 50, 75, 100):
            _, py = self._to_px(30, pct, x0, y0, w, h)
            cr.set_source_rgba(0.5, 0.55, 0.62, 0.22)
            cr.move_to(x0, py)
            cr.line_to(x0 + w, py)
            cr.stroke()
            cr.set_source_rgba(0.55, 0.6, 0.68, 0.85)
            cr.move_to(6, py + 4)
            cr.show_text(f"{pct}%")

        for temp in (30, 45, 60, 75, 90, 100):
            px, _ = self._to_px(temp, 0, x0, y0, w, h)
            cr.set_source_rgba(0.5, 0.55, 0.62, 0.16)
            cr.move_to(px, y0)
            cr.line_to(px, y0 + h)
            cr.stroke()
            cr.set_source_rgba(0.55, 0.6, 0.68, 0.85)
            cr.move_to(px - 10, y0 + h + 16)
            cr.show_text(f"{temp}°C")

        if not self.points:
            return

        # Curve line
        cr.set_line_width(2.5)
        cr.set_source_rgba(0.21, 0.52, 0.89, 1.0)
        for idx, (t, p) in enumerate(self.points):
            px, py = self._to_px(t, p, x0, y0, w, h)
            if idx == 0:
                cr.move_to(px, py)
            else:
                cr.line_to(px, py)
        cr.stroke()

        # Nodes
        for t, p in self.points:
            px, py = self._to_px(t, p, x0, y0, w, h)
            cr.set_source_rgba(0.21, 0.52, 0.89, 1.0)
            cr.arc(px, py, 6.0, 0, 6.28318)
            cr.fill()
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.95)
            cr.arc(px, py, 2.5, 0, 6.28318)
            cr.fill()


class ZonePreviewStrip(Gtk.DrawingArea):
    """Draws a 4-zone RGB preview bar for Keyboard + Rear Mecha Bar."""

    def __init__(self) -> None:
        super().__init__()
        self.zones: list[tuple[int, int, int]] = [(0, 220, 255)] * 4
        self.set_content_height(28)
        self.set_hexpand(True)
        self.set_draw_func(self._draw)

    def set_zones(self, zones: list[tuple[int, int, int]]) -> None:
        self.zones = list(zones[:4]) + [(0, 0, 0)] * max(0, 4 - len(zones))
        self.queue_draw()

    def _draw(self, _area: Gtk.DrawingArea, cr, width: int, height: int) -> None:
        gap = 6.0
        seg_w = max(10.0, (width - gap * 3) / 4.0)
        for idx, (r, g, b) in enumerate(self.zones[:4]):
            x = idx * (seg_w + gap)
            cr.set_source_rgb(r / 255.0, g / 255.0, b / 255.0)
            cr.rectangle(x, 2.0, seg_w, height - 4.0)
            cr.fill()
