"""
Storage manager for application settings and presets
Uses JSON files for cross-platform compatibility
"""
import json
import os
from typing import Dict, List, Optional
from datetime import datetime


class StorageManager:
    def __init__(self, config_dir: str = "config"):
        self.config_dir = config_dir
        self.settings_file = os.path.join(config_dir, "settings.json")
        self.presets_file = os.path.join(config_dir, "presets.json")

        # Ensure config directory exists
        os.makedirs(config_dir, exist_ok=True)

        # Initialize files if they don't exist
        self._init_settings()
        self._init_presets()

    def _init_settings(self):
        """Initialize settings file with defaults"""
        if not os.path.exists(self.settings_file):
            default_settings = {
                "first_boot": True,
                "moonraker_url": "http://localhost:7125",
                "wifi_configured": False,
                "last_ssid": None,
                "temperature_unit": "celsius",
                "auto_connect": True,
                "theme": "dark",
                "screen_timeout": 300,  # 5 minutes in seconds
                "created_at": datetime.now().isoformat()
            }
            self._save_json(self.settings_file, default_settings)

    def _init_presets(self):
        """Initialize presets file with defaults"""
        if not os.path.exists(self.presets_file):
            default_presets = {
                "presets": [
                    {
                        "id": "default_1",
                        "name": "PLA Dry",
                        "temperature": 45,
                        "duration": 240,  # minutes
                        "created_at": datetime.now().isoformat()
                    },
                    {
                        "id": "default_2",
                        "name": "ABS Dry",
                        "temperature": 65,
                        "duration": 240,
                        "created_at": datetime.now().isoformat()
                    },
                    {
                        "id": "default_3",
                        "name": "Nylon Dry",
                        "temperature": 80,
                        "duration": 480,
                        "created_at": datetime.now().isoformat()
                    }
                ]
            }
            self._save_json(self.presets_file, default_presets)

    def _load_json(self, filepath: str) -> Dict:
        """Load JSON file"""
        try:
            with open(filepath, 'r') as f:
                return json.load(f)
        except Exception as e:
            print(f"Error loading {filepath}: {e}")
            return {}

    def _save_json(self, filepath: str, data: Dict):
        """Save JSON file"""
        try:
            with open(filepath, 'w') as f:
                json.dump(data, f, indent=2)
        except Exception as e:
            print(f"Error saving {filepath}: {e}")

    # Settings methods
    def get_settings(self) -> Dict:
        """Get all settings"""
        return self._load_json(self.settings_file)

    def update_settings(self, updates: Dict) -> Dict:
        """Update settings with provided values"""
        settings = self.get_settings()
        settings.update(updates)
        settings["updated_at"] = datetime.now().isoformat()
        self._save_json(self.settings_file, settings)
        return settings

    def is_first_boot(self) -> bool:
        """Check if this is the first boot"""
        settings = self.get_settings()
        return settings.get("first_boot", True)

    def mark_setup_complete(self):
        """Mark initial setup as complete"""
        self.update_settings({"first_boot": False})

    def reset_to_defaults(self):
        """Reset all settings to defaults"""
        if os.path.exists(self.settings_file):
            os.remove(self.settings_file)
        if os.path.exists(self.presets_file):
            os.remove(self.presets_file)

        self._init_settings()
        self._init_presets()

        return {"success": True, "message": "Settings reset to defaults"}

    # Presets methods
    def get_presets(self) -> List[Dict]:
        """Get all temperature/time presets"""
        data = self._load_json(self.presets_file)
        return data.get("presets", [])

    def add_preset(self, name: str, temperature: float, duration: int) -> Dict:
        """Add a new preset"""
        data = self._load_json(self.presets_file)
        presets = data.get("presets", [])

        # Generate unique ID
        preset_id = f"preset_{int(datetime.now().timestamp())}"

        new_preset = {
            "id": preset_id,
            "name": name,
            "temperature": temperature,
            "duration": duration,
            "created_at": datetime.now().isoformat()
        }

        presets.append(new_preset)
        data["presets"] = presets

        self._save_json(self.presets_file, data)

        return {"success": True, "preset": new_preset}

    def update_preset(self, preset_id: str, updates: Dict) -> Dict:
        """Update an existing preset"""
        data = self._load_json(self.presets_file)
        presets = data.get("presets", [])

        for preset in presets:
            if preset["id"] == preset_id:
                preset.update(updates)
                preset["updated_at"] = datetime.now().isoformat()

                self._save_json(self.presets_file, data)
                return {"success": True, "preset": preset}

        return {"success": False, "message": "Preset not found"}

    def delete_preset(self, preset_id: str) -> Dict:
        """Delete a preset"""
        data = self._load_json(self.presets_file)
        presets = data.get("presets", [])

        # Don't allow deleting if it's the last preset
        if len(presets) <= 1:
            return {"success": False, "message": "Cannot delete the last preset"}

        original_count = len(presets)
        presets = [p for p in presets if p["id"] != preset_id]

        if len(presets) < original_count:
            data["presets"] = presets
            self._save_json(self.presets_file, data)
            return {"success": True, "message": "Preset deleted"}
        else:
            return {"success": False, "message": "Preset not found"}

    def get_preset_by_id(self, preset_id: str) -> Optional[Dict]:
        """Get a specific preset by ID"""
        presets = self.get_presets()
        for preset in presets:
            if preset["id"] == preset_id:
                return preset
        return None
