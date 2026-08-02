#!/usr/bin/env python3
"""
Traffic Graph Widget for VPN Client
Displays real-time upload/download traffic using GTK and Cairo
"""

import gi
gi.require_version('Gtk', '3.0')
from gi.repository import Gtk, GLib
import cairo
import time
from collections import deque
from typing import Dict, Tuple


class TrafficGraphWidget(Gtk.DrawingArea):
    """GTK widget that displays VPN traffic graph"""
    
    def __init__(self, vpn_manager, width=800, height=250):
        super().__init__()
        
        self.vpn_manager = vpn_manager
        self.set_size_request(width, height)
        
        # Data storage - keep last 60 data points (2-3 minutes at 2-3 sec intervals)
        self.max_points = 60
        self.upload_data = deque(maxlen=self.max_points)
        self.download_data = deque(maxlen=self.max_points)
        self.timestamps = deque(maxlen=self.max_points)
        
        # Previous values for rate calculation
        self.prev_bytes_in = 0
        self.prev_bytes_out = 0
        self.prev_time = time.time()
        
        # Graph settings
        self.margin = 40
        self.graph_width = width - 2 * self.margin
        self.graph_height = height - 2 * self.margin
        
        # Auto-scaling
        self.max_rate = 100  # KB/s, will auto-adjust
        
        # Colors
        self.bg_color = (0.95, 0.95, 0.95)
        self.grid_color = (0.8, 0.8, 0.8)
        self.upload_color = (0.2, 0.5, 0.9)  # Blue
        self.download_color = (0.2, 0.8, 0.3)  # Green
        self.text_color = (0.2, 0.2, 0.2)
        
        # Connect draw signal
        self.connect('draw', self.on_draw)
        
        # Update timer (every 2 seconds)
        self.update_interval = 2000  # ms
        self.timer_id = None
        
    def start_updates(self):
        """Start periodic updates"""
        if self.timer_id is None:
            self.timer_id = GLib.timeout_add(self.update_interval, self.update_data)
            # Initial update
            self.update_data()
    
    def stop_updates(self):
        """Stop periodic updates"""
        if self.timer_id is not None:
            GLib.source_remove(self.timer_id)
            self.timer_id = None
    
    def update_data(self):
        """Fetch new traffic data and update graph"""
        try:
            stats = self.vpn_manager.get_traffic_stats()
            current_time = time.time()
            
            bytes_in = stats.get('bytes_in', 0)
            bytes_out = stats.get('bytes_out', 0)
            
            # Calculate rates (bytes per second)
            time_diff = current_time - self.prev_time
            if time_diff > 0:
                download_rate = (bytes_in - self.prev_bytes_in) / time_diff / 1024  # KB/s
                upload_rate = (bytes_out - self.prev_bytes_out) / time_diff / 1024  # KB/s
                
                # Store data
                self.download_data.append(max(0, download_rate))
                self.upload_data.append(max(0, upload_rate))
                self.timestamps.append(current_time)
                
                # Update previous values
                self.prev_bytes_in = bytes_in
                self.prev_bytes_out = bytes_out
                self.prev_time = current_time
                
                # Auto-scale: set max to 120% of current max value
                if self.download_data or self.upload_data:
                    current_max = max(
                        max(self.download_data) if self.download_data else 0,
                        max(self.upload_data) if self.upload_data else 0
                    )
                    if current_max > 0:
                        self.max_rate = max(100, current_max * 1.2)
                
                # Trigger redraw
                self.queue_draw()
        
        except Exception as e:
            print(f"Error updating traffic data: {e}")
        
        return True  # Continue timer
    
    def on_draw(self, widget, cr):
        """Draw the graph"""
        width = widget.get_allocated_width()
        height = widget.get_allocated_height()
        
        # Background
        cr.set_source_rgb(*self.bg_color)
        cr.rectangle(0, 0, width, height)
        cr.fill()
        
        # Draw graph area
        graph_x = self.margin
        graph_y = self.margin
        graph_w = width - 2 * self.margin
        graph_h = height - 2 * self.margin
        
        # Grid
        self.draw_grid(cr, graph_x, graph_y, graph_w, graph_h)
        
        # Data lines
        if len(self.download_data) > 1:
            self.draw_line(cr, self.download_data, graph_x, graph_y, graph_w, graph_h, 
                          self.download_color, "Download")
        
        if len(self.upload_data) > 1:
            self.draw_line(cr, self.upload_data, graph_x, graph_y, graph_w, graph_h,
                          self.upload_color, "Upload")
        
        # Legend
        self.draw_legend(cr, width, graph_y)
        
        # Current values
        self.draw_current_values(cr, graph_x, height - 10)
    
    def draw_grid(self, cr, x, y, w, h):
        """Draw grid lines and axes"""
        cr.set_source_rgb(*self.grid_color)
        cr.set_line_width(1)
        
        # Horizontal grid lines (5 lines)
        for i in range(6):
            y_pos = y + (h * i / 5)
            cr.move_to(x, y_pos)
            cr.line_to(x + w, y_pos)
            cr.stroke()
            
            # Y-axis labels
            value = self.max_rate * (1 - i / 5)
            label = self.format_rate(value)
            cr.set_source_rgb(*self.text_color)
            cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
            cr.set_font_size(10)
            cr.move_to(5, y_pos + 4)
            cr.show_text(label)
            cr.set_source_rgb(*self.grid_color)
        
        # Vertical grid lines (time markers)
        for i in range(7):
            x_pos = x + (w * i / 6)
            cr.move_to(x_pos, y)
            cr.line_to(x_pos, y + h)
            cr.stroke()
    
    def draw_line(self, cr, data, x, y, w, h, color, label):
        """Draw a data line"""
        if len(data) < 2:
            return
        
        cr.set_source_rgb(*color)
        cr.set_line_width(2)
        
        # Calculate points
        points = []
        for i, value in enumerate(data):
            x_pos = x + (w * i / (self.max_points - 1))
            y_pos = y + h - (h * min(value, self.max_rate) / self.max_rate)
            points.append((x_pos, y_pos))
        
        # Draw line
        if points:
            cr.move_to(points[0][0], points[0][1])
            for px, py in points[1:]:
                cr.line_to(px, py)
            cr.stroke()
    
    def draw_legend(self, cr, width, y):
        """Draw legend"""
        cr.set_source_rgb(*self.text_color)
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(12)
        
        # Download
        cr.set_source_rgb(*self.download_color)
        cr.rectangle(width - 180, y, 15, 15)
        cr.fill()
        cr.set_source_rgb(*self.text_color)
        cr.move_to(width - 160, y + 12)
        cr.show_text("Download")
        
        # Upload
        cr.set_source_rgb(*self.upload_color)
        cr.rectangle(width - 180, y + 25, 15, 15)
        cr.fill()
        cr.set_source_rgb(*self.text_color)
        cr.move_to(width - 160, y + 37)
        cr.show_text("Upload")
    
    def draw_current_values(self, cr, x, y):
        """Draw current traffic values"""
        if not self.download_data or not self.upload_data:
            return
        
        current_down = self.download_data[-1] if self.download_data else 0
        current_up = self.upload_data[-1] if self.upload_data else 0
        
        cr.set_source_rgb(*self.text_color)
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        cr.set_font_size(11)
        
        text = f"↓ {self.format_rate(current_down)}  ↑ {self.format_rate(current_up)}"
        cr.move_to(x, y)
        cr.show_text(text)
    
    def format_rate(self, rate_kbps):
        """Format rate for display"""
        if rate_kbps >= 1024:
            return f"{rate_kbps/1024:.1f} MB/s"
        else:
            return f"{rate_kbps:.1f} KB/s"
    
    def clear_data(self):
        """Clear all data"""
        self.upload_data.clear()
        self.download_data.clear()
        self.timestamps.clear()
        self.prev_bytes_in = 0
        self.prev_bytes_out = 0
        self.prev_time = time.time()
        self.queue_draw()
