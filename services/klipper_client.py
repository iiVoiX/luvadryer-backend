"""
Klipper/Moonraker API client for chamber temperature control
"""
import requests
from typing import Dict, Optional
import time


class KlipperClient:
    def __init__(self, moonraker_url: str = "http://localhost:7125"):
        self.base_url = moonraker_url.rstrip('/')
        self.session = requests.Session()
        self.session.headers.update({'Content-Type': 'application/json'})

    def test_connection(self) -> bool:
        """Test if Moonraker is reachable"""
        try:
            response = self.session.get(f"{self.base_url}/server/info", timeout=5)
            return response.status_code == 200
        except:
            return False

    def get_chamber_temperature(self) -> Dict[str, any]:
        """Get current chamber temperature from heater"""
        try:
            response = self.session.get(
                f"{self.base_url}/printer/objects/query?heater_generic chamber",
                timeout=5
            )

            if response.status_code == 200:
                data = response.json()
                status = data.get('result', {}).get('status', {})
                chamber_data = status.get('heater_generic chamber', {})

                return {
                    "success": True,
                    "current_temp": chamber_data.get('temperature', 0),
                    "target_temp": chamber_data.get('target', 0),
                    "power": chamber_data.get('power', 0)
                }
            else:
                return {"success": False, "message": "Failed to get temperature"}

        except Exception as e:
            return {"success": False, "message": str(e)}

    def get_sensor_data(self, sensor_name: str = "enclosure_temp_hum") -> Dict[str, any]:
        """Get full sensor data (temperature + humidity) from CHT8305 sensor"""
        try:
            response = self.session.get(
                f"{self.base_url}/printer/objects/query?cht8305 {sensor_name}",
                timeout=5
            )

            if response.status_code == 200:
                data = response.json()
                status = data.get('result', {}).get('status', {})
                sensor_data = status.get(f'cht8305 {sensor_name}', {})

                return {
                    "success": True,
                    "temperature": sensor_data.get('temperature', 0),
                    "humidity": sensor_data.get('humidity', 0),
                    "error": sensor_data.get('error')
                }
            else:
                return {"success": False, "message": "Failed to get sensor data"}

        except Exception as e:
            return {"success": False, "message": str(e)}

    def get_chamber_full_status(self, sensor_name: str = "enclosure_temp_hum") -> Dict[str, any]:
        """Get complete chamber status (heater + sensor data)"""
        try:
            # Query both heater and sensor in one call
            response = self.session.get(
                f"{self.base_url}/printer/objects/query?heater_generic chamber&cht8305 {sensor_name}",
                timeout=5
            )

            if response.status_code == 200:
                data = response.json()
                status = data.get('result', {}).get('status', {})

                heater_data = status.get('heater_generic chamber', {})
                sensor_data = status.get(f'cht8305 {sensor_name}', {})

                return {
                    "success": True,
                    "temperature": sensor_data.get('temperature', 0),  # Use sensor temp, not heater
                    "target_temp": heater_data.get('target', 0),
                    "heater_power": heater_data.get('power', 0),
                    "humidity": sensor_data.get('humidity', 0),
                    "sensor_error": sensor_data.get('error')
                }
            else:
                return {"success": False, "message": "Failed to get chamber status"}

        except Exception as e:
            return {"success": False, "message": str(e)}

    def set_chamber_temperature(self, target_temp: float, duration: int = 0) -> Dict[str, any]:
        """Set target chamber temperature (0-120°C) with optional duration"""
        try:
            # Clamp temperature to safe range
            target_temp = max(0, min(120, target_temp))

            # Use Klipper macro with safety timer if duration specified
            if duration > 0:
                gcode = f"START_CHAMBER_HEATING TEMP={target_temp} DURATION={duration}"
            else:
                # Direct heater control for immediate temperature change
                gcode = f"SET_HEATER_TEMPERATURE HEATER=chamber TARGET={target_temp}"

            response = self.session.post(
                f"{self.base_url}/printer/gcode/script",
                json={"script": gcode},
                timeout=5
            )

            if response.status_code == 200:
                return {
                    "success": True,
                    "target_temp": target_temp,
                    "message": f"Chamber temperature set to {target_temp}°C"
                }
            else:
                return {"success": False, "message": "Failed to set temperature"}

        except Exception as e:
            return {"success": False, "message": str(e)}

    def turn_off_chamber(self) -> Dict[str, any]:
        """Turn off chamber heater and cancel Klipper-side timer"""
        try:
            # Use Klipper macro to stop heating and cancel timer
            gcode = "STOP_CHAMBER_HEATING"

            response = self.session.post(
                f"{self.base_url}/printer/gcode/script",
                json={"script": gcode},
                timeout=5
            )

            if response.status_code == 200:
                return {
                    "success": True,
                    "message": "Chamber heater stopped"
                }
            else:
                return {"success": False, "message": "Failed to stop heater"}

        except Exception as e:
            return {"success": False, "message": str(e)}

    def get_printer_info(self) -> Dict[str, any]:
        """Get general printer information"""
        try:
            response = self.session.get(
                f"{self.base_url}/printer/info",
                timeout=5
            )

            if response.status_code == 200:
                return {"success": True, "data": response.json().get('result', {})}
            else:
                return {"success": False, "message": "Failed to get printer info"}

        except Exception as e:
            return {"success": False, "message": str(e)}

    def emergency_stop(self) -> Dict[str, any]:
        """Emergency stop - turns off all heaters"""
        try:
            response = self.session.post(
                f"{self.base_url}/printer/emergency_stop",
                timeout=5
            )

            if response.status_code == 200:
                return {"success": True, "message": "Emergency stop executed"}
            else:
                return {"success": False, "message": "Failed to execute emergency stop"}

        except Exception as e:
            return {"success": False, "message": str(e)}

    def get_heater_status(self) -> Dict[str, any]:
        """Get status of all heaters"""
        try:
            response = self.session.get(
                f"{self.base_url}/printer/objects/query?heaters",
                timeout=5
            )

            if response.status_code == 200:
                data = response.json()
                return {"success": True, "data": data.get('result', {})}
            else:
                return {"success": False, "message": "Failed to get heater status"}

        except Exception as e:
            return {"success": False, "message": str(e)}

    def restart_firmware(self) -> Dict[str, any]:
        """Restart Klipper firmware"""
        try:
            response = self.session.post(
                f"{self.base_url}/printer/firmware_restart",
                timeout=5
            )

            if response.status_code == 200:
                return {"success": True, "message": "Klipper firmware restart initiated"}
            else:
                return {"success": False, "message": "Failed to restart Klipper"}

        except Exception as e:
            return {"success": False, "message": str(e)}
