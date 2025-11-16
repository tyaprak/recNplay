# mouse_keyboard_tracker_enhanced.py
import sys
import queue
import json
import time
from datetime import datetime
from PyQt5.QtCore import Qt, QTimer, QTime, QThread, pyqtSignal
from PyQt5.QtWidgets import (QApplication, QLabel, QVBoxLayout, QWidget, 
                             QPushButton, QHBoxLayout, QTextEdit, QFileDialog,
                             QSpinBox, QMessageBox, QDesktopWidget)
from PyQt5.QtGui import QColor, QPalette
from pynput import keyboard, mouse
from pynput.keyboard import Controller as KeyboardController
from pynput.mouse import Controller as MouseController, Button

# --------------------------------------------------------------
# Helper: readable names for pynput keys and mouse buttons
# --------------------------------------------------------------
def readable_key(k):
    """Convert pynput key object to a short, human‑readable string."""
    if isinstance(k, keyboard.KeyCode):
        return k.char or ''
    name = str(k).replace('Key.', '')
    return {
        'shift': 'Shift', 'shift_l': 'Shift_L', 'shift_r': 'Shift_R',
        'ctrl': 'Ctrl', 'ctrl_l': 'Ctrl_L', 'ctrl_r': 'Ctrl_R',
        'alt': 'Alt', 'alt_l': 'Alt_L', 'alt_r': 'Alt_R',
        'alt_gr': 'AltGr', 'cmd': 'Meta', 'cmd_l': 'Meta_L', 'cmd_r': 'Meta_R',
        'enter': 'Enter', 'esc': 'Esc', 'tab': 'Tab',
        'backspace': 'Backspace', 'space': 'Space',
    }.get(name, name)


def readable_button(b):
    """Convert pynput mouse button to a short name."""
    return {
        mouse.Button.left: 'Left',
        mouse.Button.right: 'Right',
        mouse.Button.middle: 'Middle',
    }.get(b, str(b))


def key_from_string(key_str):
    """Convert string back to pynput key object."""
    # Map common key names to Key objects
    key_map = {
        'Shift': keyboard.Key.shift,
        'Shift_L': keyboard.Key.shift_l,
        'Shift_R': keyboard.Key.shift_r,
        'Ctrl': keyboard.Key.ctrl,
        'Ctrl_L': keyboard.Key.ctrl_l,
        'Ctrl_R': keyboard.Key.ctrl_r,
        'Alt': keyboard.Key.alt,
        'Alt_L': keyboard.Key.alt_l,
        'Alt_R': keyboard.Key.alt_r,
        'AltGr': keyboard.Key.alt_gr,
        'Meta': keyboard.Key.cmd,
        'Meta_L': keyboard.Key.cmd_l,
        'Meta_R': keyboard.Key.cmd_r,
        'Enter': keyboard.Key.enter,
        'Esc': keyboard.Key.esc,
        'Tab': keyboard.Key.tab,
        'Backspace': keyboard.Key.backspace,
        'Space': keyboard.Key.space,
    }
    
    if key_str in key_map:
        return key_map[key_str]
    elif len(key_str) == 1:
        return keyboard.KeyCode.from_char(key_str)
    else:
        # Try to find it in Key enum
        try:
            return getattr(keyboard.Key, key_str.lower())
        except AttributeError:
            return keyboard.KeyCode.from_char(key_str)


def button_from_string(btn_str):
    """Convert string to pynput mouse button."""
    return {
        'Left': Button.left,
        'Right': Button.right,
        'Middle': Button.middle,
    }.get(btn_str, Button.left)


# --------------------------------------------------------------
# Playback Thread
# --------------------------------------------------------------
class PlaybackThread(QThread):
    """Thread for playing back recorded events."""
    progress = pyqtSignal(int, int)  # current_event, total_events
    finished = pyqtSignal()
    error = pyqtSignal(str)
    
    def __init__(self, events, repeat_count=1):
        super().__init__()
        self.events = events
        self.repeat_count = repeat_count
        self.should_stop = False
        self.kb_controller = KeyboardController()
        self.mouse_controller = MouseController()
        self._is_running = False
    
    def stop(self):
        """Request the playback to stop."""
        self.should_stop = True
    
    def is_running_playback(self):
        """Check if playback is actively running."""
        return self._is_running
    
    def cleanup(self):
        """Clean up resources."""
        self.should_stop = True
        # Release any held keys/buttons
        try:
            # Controllers don't need explicit cleanup in pynput
            pass
        except Exception as e:
            print(f"Error during playback cleanup: {e}")
    
    def run(self):
        """Execute the playback."""
        self._is_running = True
        try:
            for repeat in range(self.repeat_count):
                if self.should_stop:
                    break
                
                last_timestamp = 0
                for idx, event in enumerate(self.events):
                    if self.should_stop:
                        break
                    
                    # Wait for the appropriate time
                    timestamp = event['timestamp']
                    delay = timestamp - last_timestamp
                    if delay > 0:
                        # Check for stop request during sleep
                        sleep_intervals = int(delay / 0.1) + 1
                        for _ in range(sleep_intervals):
                            if self.should_stop:
                                break
                            time.sleep(min(0.1, delay))
                            delay -= 0.1
                            if delay <= 0:
                                break
                    
                    if self.should_stop:
                        break
                    
                    last_timestamp = timestamp
                    
                    # Execute the event
                    event_type = event['type']
                    data = event['data']
                    
                    if event_type == 'key_press':
                        key = key_from_string(data['key'])
                        self.kb_controller.press(key)
                    elif event_type == 'key_release':
                        key = key_from_string(data['key'])
                        self.kb_controller.release(key)
                    elif event_type == 'mouse_press':
                        self.mouse_controller.position = (data['x'], data['y'])
                        button = button_from_string(data['button'])
                        self.mouse_controller.press(button)
                    elif event_type == 'mouse_release':
                        self.mouse_controller.position = (data['x'], data['y'])
                        button = button_from_string(data['button'])
                        self.mouse_controller.release(button)
                    elif event_type == 'mouse_move':
                        self.mouse_controller.position = (data['x'], data['y'])
                    elif event_type == 'mouse_scroll':
                        self.mouse_controller.position = (data['x'], data['y'])
                        dy = 1 if data['direction'] == 'up' else -1
                        self.mouse_controller.scroll(0, dy)
                    
                    # Report progress
                    total_events = len(self.events) * self.repeat_count
                    current_event = repeat * len(self.events) + idx + 1
                    self.progress.emit(current_event, total_events)
            
            if not self.should_stop:
                self.finished.emit()
        except Exception as e:
            self.error.emit(str(e))
        finally:
            self._is_running = False
            self.cleanup()


# --------------------------------------------------------------
# Main Qt window
# --------------------------------------------------------------
class TrackerWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Enhanced Mouse & Keyboard Tracker")
        
        # Keep on top
        self.setWindowFlags(self.windowFlags() | Qt.WindowStaysOnTopHint)

        # Mode state
        self.compact_mode = False

        # Recording state
        self.recording = False
        self.recorded_events = []
        self.ignore_next_left_release = False
        self.recording_start_time = None
        
        # Playback state
        self.playback_thread = None
        self.is_playing = False

        # UI setup
        self._setup_ui()
        self._apply_normal_mode()  # Start in normal mode

        # State
        self.pressed_keys = set()
        self.last_key_display = "None"
        self.global_mouse_x = 0
        self.global_mouse_y = 0

        # Mouse position polling
        self.poll_timer = QTimer(self)
        self.poll_timer.timeout.connect(self._update_mouse_position)
        self.poll_timer.start(30)

        # Event queue for thread-safe communication
        self.event_q = queue.Queue()

        # Start global listeners
        self._start_keyboard_listener()
        self._start_mouse_listener()

        # UI timer to process events
        self.ui_timer = QTimer(self)
        self.ui_timer.timeout.connect(self._process_event_queue)
        self.ui_timer.start(20)

    def __del__(self):
        """Destructor to ensure cleanup."""
        try:
            self._cleanup_resources()
        except:
            pass

    def _cleanup_resources(self):
        """Clean up all resources."""
        # Stop recording
        if self.recording:
            self.recording = False
        
        # Stop playback
        if self.is_playing and self.playback_thread:
            self.playback_thread.stop()
            self.playback_thread.wait(1000)
        
        # Stop timers
        if hasattr(self, 'poll_timer') and self.poll_timer.isActive():
            self.poll_timer.stop()
        if hasattr(self, 'ui_timer') and self.ui_timer.isActive():
            self.ui_timer.stop()
        
        # Stop listeners
        if hasattr(self, 'kb_listener'):
            try:
                self.kb_listener.stop()
            except:
                pass
        
        if hasattr(self, 'mouse_listener'):
            try:
                self.mouse_listener.stop()
            except:
                pass
        
        # Clear queue
        if hasattr(self, 'event_q'):
            while not self.event_q.empty():
                try:
                    self.event_q.get_nowait()
                except:
                    break

    def _setup_ui(self):
        """Create the user interface."""
        self.main_layout = QVBoxLayout()

        # Mode toggle button at the top
        mode_layout = QHBoxLayout()
        self.mode_toggle_btn = QPushButton("📐 Compact Mode")
        self.mode_toggle_btn.clicked.connect(self._toggle_mode)
        self.mode_toggle_btn.setStyleSheet("QPushButton { padding: 5px; font-weight: bold; }")
        self.mode_toggle_btn.setToolTip("Switch between Normal and Compact mode")
        mode_layout.addWidget(self.mode_toggle_btn)
        mode_layout.addStretch()
        self.main_layout.addLayout(mode_layout)

        # Status labels (only in normal mode)
        self.pos_label = QLabel("Mouse Position: Global(x=-, y=-) | Local(x=-, y=-)")
        self.click_label = QLabel("Mouse Click: None")
        self.key_label = QLabel("Keyboard: None")

        self.main_layout.addWidget(self.pos_label)
        self.main_layout.addWidget(self.click_label)
        self.main_layout.addWidget(self.key_label)

        # Recording controls - Row 1
        btn_layout1 = QHBoxLayout()
        
        self.record_btn = QPushButton("🔴 Record")
        self.record_btn.clicked.connect(self._toggle_recording)
        self.record_btn.setStyleSheet("QPushButton { font-weight: bold; padding: 8px; }")
        self.record_btn.setToolTip("Start/Stop recording mouse and keyboard events")
        
        self.load_btn = QPushButton("📂 Load")
        self.load_btn.clicked.connect(self._load_recording)
        self.load_btn.setToolTip("Load recorded events from a JSON file")
        
        self.save_btn = QPushButton("💾 Save")
        self.save_btn.clicked.connect(self._save_recording)
        self.save_btn.setEnabled(False)
        self.save_btn.setToolTip("Save recorded events to a JSON file")
        
        self.clear_btn = QPushButton("🗑️ Clear")
        self.clear_btn.clicked.connect(self._clear_events)
        self.clear_btn.setEnabled(False)
        self.clear_btn.setToolTip("Clear all recorded events")
        
        self.exit_btn = QPushButton("🚪 Exit")
        self.exit_btn.clicked.connect(self._safe_exit)
        self.exit_btn.setStyleSheet("QPushButton { background-color: #ff6666; color: white; font-weight: bold; padding: 8px; }")
        self.exit_btn.setToolTip("Exit the application")
        
        btn_layout1.addWidget(self.record_btn)
        btn_layout1.addWidget(self.load_btn)
        btn_layout1.addWidget(self.save_btn)
        btn_layout1.addWidget(self.clear_btn)
        btn_layout1.addWidget(self.exit_btn)
        
        self.main_layout.addLayout(btn_layout1)

        # Playback controls - Row 2
        btn_layout2 = QHBoxLayout()
        
        self.play_btn = QPushButton("▶️ Play")
        self.play_btn.clicked.connect(self._play_recording)
        self.play_btn.setEnabled(False)
        self.play_btn.setStyleSheet("QPushButton { font-weight: bold; padding: 8px; }")
        self.play_btn.setToolTip("Play recorded events")
        
        repeat_label = QLabel("Repeat:")
        self.repeat_label = repeat_label
        self.repeat_spin = QSpinBox()
        self.repeat_spin.setMinimum(1)
        self.repeat_spin.setMaximum(1000)
        self.repeat_spin.setValue(1)
        self.repeat_spin.setMaximumWidth(80)
        self.repeat_spin.setToolTip("Number of times to repeat playback")
        
        btn_layout2.addWidget(self.play_btn)
        btn_layout2.addWidget(repeat_label)
        btn_layout2.addWidget(self.repeat_spin)
        btn_layout2.addStretch()
        
        self.main_layout.addLayout(btn_layout2)

        # Recording status (only in normal mode)
        self.status_label = QLabel("Status: Ready | Events: 0")
        self.status_label.setStyleSheet("padding: 5px; font-weight: bold;")
        self.main_layout.addWidget(self.status_label)

        # Playback progress (only in normal mode)
        self.progress_label = QLabel("")
        self.progress_label.setStyleSheet("padding: 3px; color: #0066cc;")
        self.main_layout.addWidget(self.progress_label)

        # Event display (only in normal mode)
        display_label = QLabel("Recorded Events:")
        self.display_label = display_label
        self.main_layout.addWidget(display_label)
        
        self.events_display = QTextEdit()
        self.events_display.setReadOnly(True)
        self.events_display.setMaximumHeight(220)
        self.main_layout.addWidget(self.events_display)

        self.setLayout(self.main_layout)
        
        # Store original button texts
        self.button_texts = {
            'record': '🔴 Record',
            'record_stop': '⏹️ Stop',
            'load': '📂 Load',
            'save': '💾 Save',
            'clear': '🗑️ Clear',
            'exit': '🚪 Exit',
            'play': '▶️ Play',
            'play_stop': '⏹️ Stop Play'
        }

    def _toggle_mode(self):
        """Toggle between normal and compact mode."""
        self.compact_mode = not self.compact_mode
        
        if self.compact_mode:
            self._apply_compact_mode()
        else:
            self._apply_normal_mode()

    def _apply_normal_mode(self):
        """Apply normal mode layout."""
        self.compact_mode = False
        self.mode_toggle_btn.setText("📐 Compact Mode")
        
        # Restore button texts
        self.record_btn.setText(self.button_texts['record'] if not self.recording else self.button_texts['record_stop'])
        self.load_btn.setText(self.button_texts['load'])
        self.save_btn.setText(self.button_texts['save'])
        self.clear_btn.setText(self.button_texts['clear'])
        self.exit_btn.setText(self.button_texts['exit'])
        self.play_btn.setText(self.button_texts['play'] if not self.is_playing else self.button_texts['play_stop'])
        
        # Show all widgets
        self.pos_label.setVisible(True)
        self.click_label.setVisible(True)
        self.key_label.setVisible(True)
        self.status_label.setVisible(True)
        self.progress_label.setVisible(True)
        self.display_label.setVisible(True)
        self.events_display.setVisible(True)
        self.repeat_label.setVisible(True)
        
        # Reset window flags to frameless but with custom title bar
        self.setWindowFlags(Qt.Window | Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint)
        
        # Remove fixed size constraint
        self.setMinimumSize(0, 0)
        self.setMaximumSize(16777215, 16777215)  # Qt's QWIDGETSIZE_MAX
        
        # Resize to normal size
        self.resize(600, 550)
        
        # Center on screen
        screen_geometry = QApplication.desktop().availableGeometry()
        x = (screen_geometry.width() - self.width()) // 2
        y = (screen_geometry.height() - self.height()) // 2
        self.move(x, y)
        
        # Show the window
        self.show()

    def _apply_compact_mode(self):
        """Apply compact mode layout - position at bottom right corner."""
        self.compact_mode = True
        self.mode_toggle_btn.setText("📐 Normal Mode")
        
        # Change buttons to icon-only mode
        self.record_btn.setText('🔴' if not self.recording else '⏹️')
        self.load_btn.setText('📂')
        self.save_btn.setText('💾')
        self.clear_btn.setText('🗑️')
        self.exit_btn.setText('🚪')
        self.play_btn.setText('▶️' if not self.is_playing else '⏹️')
        
        # Hide non-essential widgets
        self.pos_label.setVisible(False)
        self.click_label.setVisible(False)
        self.key_label.setVisible(False)
        self.status_label.setVisible(False)
        self.progress_label.setVisible(False)
        self.display_label.setVisible(False)
        self.events_display.setVisible(False)
        self.repeat_label.setVisible(False)
        
        # Set compact window flags first
        self.setWindowFlags(Qt.Window | Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint | Qt.Tool)
        
        # Set fixed size for compact mode (slightly wider for icons + spinner)
        self.setMinimumSize(250, 120)
        self.setMaximumSize(250, 120)
        self.resize(250, 120)
        
        # Position at bottom right corner (above taskbar)
        screen = QApplication.desktop().availableGeometry()
        taskbar_height = 40  # Approximate taskbar height
        x = screen.width() - self.width() - 10
        y = screen.height() - self.height() - taskbar_height - 10
        self.move(x, y)
        
        # Show the window with new settings
        self.show()

    def _toggle_recording(self):
        """Start or stop recording."""
        if not self.recording:
            # Start recording
            self.recording = True
            self.recorded_events = []
            self.recording_start_time = datetime.now()
            self.ignore_next_left_release = True
            
            if self.compact_mode:
                self.record_btn.setText("⏹️")
            else:
                self.record_btn.setText("⏹️ Stop")
            
            self.record_btn.setStyleSheet(
                "QPushButton { background-color: #ff4444; color: white; "
                "font-weight: bold; padding: 8px; }"
            )
            self.status_label.setText("Status: 🔴 RECORDING... | Events: 0")
            self.status_label.setStyleSheet(
                "padding: 5px; font-weight: bold; background-color: #ffcccc;"
            )
            
            # Disable other buttons during recording
            self.load_btn.setEnabled(False)
            self.save_btn.setEnabled(False)
            self.clear_btn.setEnabled(False)
            self.play_btn.setEnabled(False)
            
            self._update_events_display()
        else:
            # Stop recording
            self.recording = False
            
            if self.compact_mode:
                self.record_btn.setText("🔴")
            else:
                self.record_btn.setText("🔴 Record")
            
            self.record_btn.setStyleSheet("QPushButton { font-weight: bold; padding: 8px; }")
            self.status_label.setText(f"Status: Stopped | Events: {len(self.recorded_events)}")
            self.status_label.setStyleSheet("padding: 5px; font-weight: bold;")
            
            # Enable buttons
            self.load_btn.setEnabled(True)
            self.save_btn.setEnabled(len(self.recorded_events) > 0)
            self.clear_btn.setEnabled(len(self.recorded_events) > 0)
            self.play_btn.setEnabled(len(self.recorded_events) > 0)
            
            self._update_events_display()

    def _save_recording(self):
        """Save recorded events to a JSON file."""
        if not self.recorded_events:
            QMessageBox.warning(self, "Warning", "Nothing to save!")
            return

        filename, _ = QFileDialog.getSaveFileName(
            self,
            "Save Recording",
            f"recording_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json",
            "JSON Files (*.json)"
        )

        if filename:
            try:
                recording_data = {
                    'metadata': {
                        'start_time': self.recording_start_time.isoformat() if self.recording_start_time else datetime.now().isoformat(),
                        'event_count': len(self.recorded_events),
                        'duration_seconds': self.recorded_events[-1]['timestamp'] if self.recorded_events else 0
                    },
                    'events': self.recorded_events
                }
                
                with open(filename, 'w') as f:
                    json.dump(recording_data, f, indent=2)
                
                QMessageBox.information(self, "Success", f"Saved to: {filename}")
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Error saving: {str(e)}")

    def _load_recording(self):
        """Load recorded events from a JSON file."""
        filename, _ = QFileDialog.getOpenFileName(
            self,
            "Load Recording",
            "",
            "JSON Files (*.json)"
        )

        if filename:
            try:
                with open(filename, 'r') as f:
                    data = json.load(f)
                
                self.recorded_events = data.get('events', [])
                metadata = data.get('metadata', {})
                
                self.status_label.setText(f"Status: Loaded | Events: {len(self.recorded_events)}")
                
                # Enable buttons
                self.save_btn.setEnabled(True)
                self.clear_btn.setEnabled(True)
                self.play_btn.setEnabled(True)
                
                self._update_events_display()
                
                QMessageBox.information(
                    self, 
                    "Loaded", 
                    f"Loaded {len(self.recorded_events)} events from {filename}"
                )
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Error loading: {str(e)}")

    def _clear_events(self):
        """Clear all recorded events."""
        reply = QMessageBox.question(
            self,
            "Confirm Clear",
            "Are you sure you want to clear all recorded events?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )
        
        if reply == QMessageBox.Yes:
            self.recorded_events = []
            self.status_label.setText("Status: Ready | Events: 0")
            self.save_btn.setEnabled(False)
            self.clear_btn.setEnabled(False)
            self.play_btn.setEnabled(False)
            self._update_events_display()

    def _safe_exit(self):
        """Safely exit the application."""
        reply = QMessageBox.question(
            self,
            "Confirm Exit",
            "Are you sure you want to exit?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )
        
        if reply == QMessageBox.Yes:
            self._cleanup_resources()
            self.close()
            QApplication.quit()

    def _play_recording(self):
        """Play back the recorded events."""
        if not self.recorded_events:
            QMessageBox.warning(self, "Warning", "No events to play!")
            return
        
        if self.is_playing:
            # Stop playback
            if self.playback_thread:
                self.playback_thread.stop()
            return
        
        # Start playback
        self.is_playing = True
        
        if self.compact_mode:
            self.play_btn.setText("⏹️")
        else:
            self.play_btn.setText("⏹️ Stop Play")
        
        self.play_btn.setStyleSheet(
            "QPushButton { background-color: #4444ff; color: white; "
            "font-weight: bold; padding: 8px; }"
        )
        
        # Disable other buttons during playback
        self.record_btn.setEnabled(False)
        self.load_btn.setEnabled(False)
        self.save_btn.setEnabled(False)
        self.clear_btn.setEnabled(False)
        self.repeat_spin.setEnabled(False)
        
        repeat_count = self.repeat_spin.value()
        
        self.playback_thread = PlaybackThread(self.recorded_events, repeat_count)
        self.playback_thread.progress.connect(self._on_playback_progress)
        self.playback_thread.finished.connect(self._on_playback_finished)
        self.playback_thread.error.connect(self._on_playback_error)
        self.playback_thread.start()

    def _on_playback_progress(self, current, total):
        """Update playback progress."""
        percentage = int((current / total) * 100)
        self.progress_label.setText(f"Playing: {current}/{total} events ({percentage}%)")

    def _on_playback_finished(self):
        """Handle playback completion."""
        self.is_playing = False
        
        if self.compact_mode:
            self.play_btn.setText("▶️")
        else:
            self.play_btn.setText("▶️ Play")
        
        self.play_btn.setStyleSheet("QPushButton { font-weight: bold; padding: 8px; }")
        self.progress_label.setText("Playback completed!")
        
        # Re-enable buttons
        self.record_btn.setEnabled(True)
        self.load_btn.setEnabled(True)
        self.save_btn.setEnabled(True)
        self.clear_btn.setEnabled(True)
        self.repeat_spin.setEnabled(True)
        
        # Clear progress after 3 seconds
        QTimer.singleShot(3000, lambda: self.progress_label.setText(""))

    def _on_playback_error(self, error_msg):
        """Handle playback error."""
        self.is_playing = False
        
        if self.compact_mode:
            self.play_btn.setText("▶️")
        else:
            self.play_btn.setText("▶️ Play")
        
        self.play_btn.setStyleSheet("QPushButton { font-weight: bold; padding: 8px; }")
        self.progress_label.setText("")
        
        # Re-enable buttons
        self.record_btn.setEnabled(True)
        self.load_btn.setEnabled(True)
        self.save_btn.setEnabled(True)
        self.clear_btn.setEnabled(True)
        self.repeat_spin.setEnabled(True)
        
        QMessageBox.critical(self, "Playback Error", f"Error during playback: {error_msg}")

    def _update_events_display(self):
        """Update the events display with current recorded events."""
        self.events_display.clear()
        
        if not self.recorded_events:
            self.events_display.append("<i>No events recorded yet...</i>")
            return
        
        if self.recording:
            self.events_display.append("<b>Recording in progress...</b><br>")
        
        for idx, event in enumerate(self.recorded_events):
            timestamp = event['timestamp']
            event_type = event['type']
            data = event['data']
            
            # Format the event description
            if event_type == 'key_press':
                desc = f"Key Press: <b>{data['key']}</b>"
            elif event_type == 'key_release':
                desc = f"Key Release: <b>{data['key']}</b>"
            elif event_type == 'mouse_press':
                desc = f"Mouse Press: <b>{data['button']}</b> at ({data['x']}, {data['y']})"
            elif event_type == 'mouse_release':
                desc = f"Mouse Release: <b>{data['button']}</b> at ({data['x']}, {data['y']})"
            elif event_type == 'mouse_move':
                desc = f"Mouse Move to ({data['x']}, {data['y']})"
            elif event_type == 'mouse_scroll':
                desc = f"Mouse Scroll <b>{data['direction']}</b> at ({data['x']}, {data['y']})"
            else:
                desc = f"{event_type}: {data}"
            
            color = self._get_event_color(event_type)
            self.events_display.append(
                f'<span style="color: {color};">[{timestamp:.3f}s] #{idx+1}: {desc}</span>'
            )
        
        # Auto-scroll to bottom
        scrollbar = self.events_display.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def _get_event_color(self, event_type):
        """Get color for event type."""
        colors = {
            'key_press': '#0066cc',
            'key_release': '#6699cc',
            'mouse_press': '#cc6600',
            'mouse_release': '#cc9966',
            'mouse_move': '#999999',
            'mouse_scroll': '#9966cc',
        }
        return colors.get(event_type, '#000000')

    def _update_mouse_position(self):
        """Update mouse position display."""
        global_pos = self.cursor().pos()
        local_pos = self.mapFromGlobal(global_pos)
        
        self.global_mouse_x = global_pos.x()
        self.global_mouse_y = global_pos.y()
        
        self.pos_label.setText(
            f"Mouse Position: Global(x={self.global_mouse_x}, y={self.global_mouse_y}) | "
            f"Local(x={local_pos.x()}, y={local_pos.y()})"
        )

    def _is_click_on_stop_button(self, x, y):
        """Check if click coordinates are on the stop button."""
        if not self.recording:
            return False
        
        btn_pos = self.record_btn.mapToGlobal(self.record_btn.rect().topLeft())
        btn_rect = self.record_btn.rect()
        btn_rect.moveTopLeft(btn_pos)
        
        return btn_rect.contains(x, y)

    def _start_keyboard_listener(self):
        """Start global keyboard listener."""
        def on_press(k):
            self.event_q.put(('key_press', readable_key(k)))

        def on_release(k):
            self.event_q.put(('key_release', readable_key(k)))

        self.kb_listener = keyboard.Listener(on_press=on_press, on_release=on_release)
        self.kb_listener.start()

    def _start_mouse_listener(self):
        """Start global mouse listener."""
        def on_move(x, y):
            self.event_q.put(('mouse_move', (x, y)))

        def on_click(x, y, button, pressed):
            btn_name = readable_button(button)
            typ = 'mouse_press' if pressed else 'mouse_release'
            self.event_q.put((typ, (btn_name, x, y)))

        def on_scroll(x, y, dx, dy):
            direction = "up" if dy > 0 else "down"
            self.event_q.put(('mouse_scroll', (direction, x, y)))

        self.mouse_listener = mouse.Listener(
            on_move=on_move,
            on_click=on_click,
            on_scroll=on_scroll
        )
        self.mouse_listener.start()

    def _process_event_queue(self):
        """Process events from the background listeners."""
        while not self.event_q.empty():
            event_data = self.event_q.get()
            typ = event_data[0]
            
            if typ in ('key_press', 'key_release'):
                name = event_data[1]
                if not name:
                    continue
                
                if typ == 'key_press':
                    self.pressed_keys.add(name)
                    if self.recording:
                        self._record_event('key_press', {'key': name})
                else:
                    self.pressed_keys.discard(name)
                    if self.recording:
                        self._record_event('key_release', {'key': name})
                
                self._refresh_key_label()
                
            elif typ == 'mouse_move':
                x, y = event_data[1]
                if self.recording:
                    self._record_event('mouse_move', {'x': x, 'y': y})
                    
            elif typ in ('mouse_press', 'mouse_release'):
                btn_name, x, y = event_data[1]
                action = 'pressed' if typ == 'mouse_press' else 'released'
                
                self.click_label.setText(f"Mouse Click: {btn_name} {action} at ({x}, {y})")
                
                if self.recording:
                    if btn_name == 'Left' and self._is_click_on_stop_button(x, y):
                        if typ == 'mouse_press':
                            continue
                    
                    if typ == 'mouse_release' and btn_name == 'Left' and self.ignore_next_left_release:
                        self.ignore_next_left_release = False
                        continue
                    
                    self._record_event(typ, {'button': btn_name, 'x': x, 'y': y})
                    
            elif typ == 'mouse_scroll':
                direction, x, y = event_data[1]
                if self.recording:
                    self._record_event('mouse_scroll', {'direction': direction, 'x': x, 'y': y})

    def _record_event(self, event_type, data):
        """Record an event with timestamp."""
        if not self.recording:
            return
        
        timestamp = (datetime.now() - self.recording_start_time).total_seconds()
        event = {
            'timestamp': timestamp,
            'type': event_type,
            'data': data
        }
        self.recorded_events.append(event)
        
        # Update status
        self.status_label.setText(f"Status: 🔴 RECORDING... | Events: {len(self.recorded_events)}")
        
        # Update display
        self._update_events_display()

    def _refresh_key_label(self):
        """Update the keyboard label."""
        if self.pressed_keys:
            ordered = sorted(
                self.pressed_keys,
                key=lambda k: (0 if k.startswith(('Shift', 'Ctrl', 'Alt', 'Meta')) else 1, k)
            )
            self.last_key_display = "+".join(ordered)
        else:
            self.last_key_display = "None"
        self.key_label.setText(f"Keyboard: {self.last_key_display}")

    def closeEvent(self, event):
        """Clean up when closing the window."""
        # Stop recording if active
        if self.recording:
            self.recording = False
        
        # Stop and wait for playback thread
        if self.is_playing and self.playback_thread:
            self.playback_thread.stop()
            self.playback_thread.wait(2000)  # Wait max 2 seconds
            if self.playback_thread.isRunning():
                self.playback_thread.terminate()  # Force terminate if still running
        
        # Stop timers first
        if self.poll_timer.isActive():
            self.poll_timer.stop()
        if self.ui_timer.isActive():
            self.ui_timer.stop()
        
        # Stop listeners (they run in separate threads)
        try:
            if hasattr(self, 'kb_listener') and self.kb_listener.is_alive():
                self.kb_listener.stop()
                self.kb_listener.join(timeout=1.0)  # Wait max 1 second
        except Exception as e:
            print(f"Error stopping keyboard listener: {e}")
        
        try:
            if hasattr(self, 'mouse_listener') and self.mouse_listener.is_alive():
                self.mouse_listener.stop()
                self.mouse_listener.join(timeout=1.0)  # Wait max 1 second
        except Exception as e:
            print(f"Error stopping mouse listener: {e}")
        
        # Clear event queue
        while not self.event_q.empty():
            try:
                self.event_q.get_nowait()
            except queue.Empty:
                break
        
        # Accept the close event
        event.accept()
        
        # Force quit the application
        QApplication.quit()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    
    # Set application to quit when last window closes
    app.setQuitOnLastWindowClosed(True)
    
    win = TrackerWindow()
    win.show()
    
    # Proper exit handling
    exit_code = app.exec_()
    
    # Ensure cleanup happens
    if hasattr(win, 'kb_listener'):
        try:
            win.kb_listener.stop()
        except:
            pass
    
    if hasattr(win, 'mouse_listener'):
        try:
            win.mouse_listener.stop()
        except:
            pass
    
    sys.exit(exit_code)
