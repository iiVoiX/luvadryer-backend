"""
Keyboard Controller for Onboard
Controls on-screen keyboard via subprocess
"""
import subprocess
import os


class KeyboardController:
    """Control Onboard keyboard visibility"""

    def __init__(self):
        self.keyboard_process = None

    def is_running(self):
        """Check if keyboard is running"""
        try:
            result = subprocess.run(
                ['pgrep', '-x', 'onboard'],
                capture_output=True,
                text=True
            )
            return result.returncode == 0
        except Exception:
            return False

    def show(self, numeric=False):
        """Show keyboard"""
        try:
            # If not running, start it
            if not self.is_running():
                subprocess.Popen(
                    ['onboard'],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True
                )
                return {"success": True, "message": "Keyboard started"}
            else:
                # Already running, make sure it's visible
                subprocess.run(
                    ['wmctrl', '-r', 'Onboard', '-b', 'remove,hidden'],
                    capture_output=True
                )
                subprocess.run(
                    ['wmctrl', '-r', 'Onboard', '-b', 'add,above'],
                    capture_output=True
                )
                return {"success": True, "message": "Keyboard shown"}
        except Exception as e:
            return {"success": False, "message": str(e)}

    def show_matchbox(self, numeric=False):
        """Alternative: Use matchbox-keyboard (like KlipperScreen)"""
        try:
            # Check if already running
            result = subprocess.run(
                ['pgrep', '-x', 'matchbox-keyb'],
                capture_output=True
            )

            if result.returncode != 0:
                # Not running, start it
                subprocess.Popen(
                    ['matchbox-keyboard'],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True
                )
                return {"success": True, "message": "Matchbox keyboard started"}
            else:
                return {"success": True, "message": "Matchbox keyboard already running"}
        except Exception as e:
            return {"success": False, "message": str(e)}

    def hide_matchbox(self):
        """Hide matchbox keyboard"""
        try:
            subprocess.run(['pkill', 'matchbox-keyb'], capture_output=True)
            return {"success": True, "message": "Matchbox keyboard hidden"}
        except Exception as e:
            return {"success": False, "message": str(e)}

    def hide(self):
        """Hide keyboard"""
        try:
            if self.is_running():
                # Hide the window instead of killing
                subprocess.run(
                    ['wmctrl', '-r', 'Onboard', '-b', 'add,hidden'],
                    capture_output=True
                )
                return {"success": True, "message": "Keyboard hidden"}
            else:
                return {"success": True, "message": "Keyboard not running"}
        except Exception as e:
            return {"success": False, "message": str(e)}

    def toggle(self):
        """Toggle keyboard visibility"""
        try:
            if self.is_running():
                # Check if visible
                result = subprocess.run(
                    ['xdotool', 'search', '--name', 'Onboard'],
                    capture_output=True
                )
                if result.returncode == 0:
                    # Visible, hide it
                    return self.hide()
                else:
                    # Hidden, show it
                    return self.show()
            else:
                # Not running, start it
                return self.show()
        except Exception as e:
            return {"success": False, "message": str(e)}

    def set_layout(self, layout="Compact"):
        """Change keyboard layout"""
        try:
            subprocess.run(
                ['dconf', 'write', '/org/onboard/layout', f"'{layout}'"],
                capture_output=True
            )
            # Refresh onboard if running
            if self.is_running():
                subprocess.run(['pkill', '-HUP', 'onboard'], capture_output=True)
            return {"success": True, "message": f"Layout set to {layout}"}
        except Exception as e:
            return {"success": False, "message": str(e)}
