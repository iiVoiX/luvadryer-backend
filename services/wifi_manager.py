"""
Cross-platform WiFi management service
Supports Linux, Windows, and macOS for testing
"""
import platform
import subprocess
import json
from typing import List, Dict, Optional


class WiFiManager:
    def __init__(self):
        self.os_type = platform.system()

    def scan_networks(self) -> List[Dict[str, any]]:
        """Scan for available WiFi networks"""
        try:
            if self.os_type == "Linux":
                return self._scan_linux()
            elif self.os_type == "Windows":
                return self._scan_windows()
            elif self.os_type == "Darwin":  # macOS
                return self._scan_macos()
            else:
                return []
        except Exception as e:
            print(f"Error scanning networks: {e}")
            return []

    def _scan_linux(self) -> List[Dict[str, any]]:
        """Scan WiFi networks on Linux using nmcli"""
        try:
            # Try nmcli first (NetworkManager)
            result = subprocess.run(
                ['nmcli', '-t', '-f', 'SSID,SIGNAL,SECURITY', 'dev', 'wifi', 'list'],
                capture_output=True,
                text=True,
                timeout=10
            )

            networks = []
            for line in result.stdout.strip().split('\n'):
                if line:
                    parts = line.split(':')
                    if len(parts) >= 3:
                        ssid = parts[0]
                        signal = parts[1]
                        security = parts[2]

                        if ssid:  # Filter out empty SSIDs
                            networks.append({
                                'ssid': ssid,
                                'signal': int(signal) if signal else 0,
                                'security': security if security else 'Open',
                                'secured': bool(security)
                            })

            # Remove duplicates and sort by signal strength
            unique_networks = {n['ssid']: n for n in networks}
            return sorted(unique_networks.values(), key=lambda x: x['signal'], reverse=True)

        except FileNotFoundError:
            # Fallback to iwlist if nmcli not available
            return self._scan_linux_iwlist()
        except Exception as e:
            print(f"Linux scan error: {e}")
            return []

    def _scan_linux_iwlist(self) -> List[Dict[str, any]]:
        """Fallback scan using iwlist (older systems)"""
        try:
            result = subprocess.run(
                ['sudo', 'iwlist', 'wlan0', 'scan'],
                capture_output=True,
                text=True,
                timeout=10
            )

            networks = []
            current_network = {}

            for line in result.stdout.split('\n'):
                line = line.strip()
                if 'ESSID:' in line:
                    ssid = line.split('ESSID:')[1].strip('"')
                    if ssid:
                        current_network['ssid'] = ssid
                elif 'Signal level=' in line:
                    signal = line.split('Signal level=')[1].split()[0]
                    current_network['signal'] = int(signal.replace('-', ''))
                elif 'Encryption key:' in line:
                    secured = 'on' in line
                    current_network['security'] = 'WPA/WPA2' if secured else 'Open'
                    current_network['secured'] = secured

                    if 'ssid' in current_network:
                        networks.append(current_network.copy())
                        current_network = {}

            return sorted(networks, key=lambda x: x.get('signal', 0), reverse=True)
        except Exception as e:
            print(f"iwlist scan error: {e}")
            return []

    def _scan_windows(self) -> List[Dict[str, any]]:
        """Scan WiFi networks on Windows using netsh"""
        try:
            result = subprocess.run(
                ['netsh', 'wlan', 'show', 'networks', 'mode=bssid'],
                capture_output=True,
                text=True,
                timeout=10
            )

            networks = []
            current_network = {}

            for line in result.stdout.split('\n'):
                line = line.strip()

                if line.startswith('SSID') and ':' in line:
                    # Save previous network if exists
                    if 'ssid' in current_network:
                        # Ensure signal exists
                        if 'signal' not in current_network:
                            current_network['signal'] = 0
                        if 'security' not in current_network:
                            current_network['security'] = 'Unknown'
                            current_network['secured'] = False
                        networks.append(current_network.copy())

                    # Start new network
                    ssid = line.split(':', 1)[1].strip()
                    if ssid:
                        current_network = {'ssid': ssid}
                    else:
                        current_network = {}

                elif 'Signal' in line and ':' in line:
                    try:
                        signal_str = line.split(':')[1].strip().replace('%', '').strip()
                        current_network['signal'] = int(signal_str) if signal_str else 0
                    except (ValueError, IndexError):
                        current_network['signal'] = 0

                elif 'Authentication' in line and ':' in line:
                    try:
                        auth = line.split(':')[1].strip()
                        current_network['security'] = auth
                        current_network['secured'] = auth.lower() != 'open'
                    except IndexError:
                        current_network['security'] = 'Unknown'
                        current_network['secured'] = False

            # Add last network if exists
            if 'ssid' in current_network:
                if 'signal' not in current_network:
                    current_network['signal'] = 0
                if 'security' not in current_network:
                    current_network['security'] = 'Unknown'
                    current_network['secured'] = False
                networks.append(current_network)

            # Remove duplicates and sort by signal
            unique_networks = {}
            for n in networks:
                ssid = n.get('ssid')
                if ssid and (ssid not in unique_networks or n.get('signal', 0) > unique_networks[ssid].get('signal', 0)):
                    unique_networks[ssid] = n

            return sorted(unique_networks.values(), key=lambda x: x.get('signal', 0), reverse=True)

        except Exception as e:
            print(f"Windows scan error: {e}")
            import traceback
            traceback.print_exc()
            return []

    def _scan_macos(self) -> List[Dict[str, any]]:
        """Scan WiFi networks on macOS using airport utility"""
        try:
            result = subprocess.run(
                ['/System/Library/PrivateFrameworks/Apple80211.framework/Versions/Current/Resources/airport', '-s'],
                capture_output=True,
                text=True,
                timeout=10
            )

            networks = []
            lines = result.stdout.strip().split('\n')[1:]  # Skip header

            for line in lines:
                parts = line.split()
                if len(parts) >= 3:
                    ssid = parts[0]
                    signal = abs(int(parts[2]))  # Convert negative dBm to positive
                    security = ' '.join(parts[3:]) if len(parts) > 3 else 'Open'

                    networks.append({
                        'ssid': ssid,
                        'signal': signal,
                        'security': security,
                        'secured': security != 'Open'
                    })

            return sorted(networks, key=lambda x: x['signal'], reverse=True)

        except Exception as e:
            print(f"macOS scan error: {e}")
            return []

    def connect(self, ssid: str, password: Optional[str] = None) -> Dict[str, any]:
        """Connect to a WiFi network"""
        try:
            if self.os_type == "Linux":
                return self._connect_linux(ssid, password)
            elif self.os_type == "Windows":
                return self._connect_windows(ssid, password)
            elif self.os_type == "Darwin":
                return self._connect_macos(ssid, password)
            else:
                return {"success": False, "message": "Unsupported OS"}
        except Exception as e:
            return {"success": False, "message": str(e)}

    def _connect_linux(self, ssid: str, password: Optional[str]) -> Dict[str, any]:
        """Connect to WiFi on Linux using nmcli"""
        try:
            if password:
                cmd = ['nmcli', 'dev', 'wifi', 'connect', ssid, 'password', password]
            else:
                cmd = ['nmcli', 'dev', 'wifi', 'connect', ssid]

            result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)

            if result.returncode == 0:
                return {"success": True, "message": f"Connected to {ssid}"}
            else:
                return {"success": False, "message": result.stderr}
        except Exception as e:
            return {"success": False, "message": str(e)}

    def _connect_windows(self, ssid: str, password: Optional[str]) -> Dict[str, any]:
        """Connect to WiFi on Windows"""
        try:
            # Create a temporary profile XML if password provided
            if password:
                profile_xml = f"""<?xml version="1.0"?>
<WLANProfile xmlns="http://www.microsoft.com/networking/WLAN/profile/v1">
    <name>{ssid}</name>
    <SSIDConfig>
        <SSID>
            <name>{ssid}</name>
        </SSID>
    </SSIDConfig>
    <connectionType>ESS</connectionType>
    <connectionMode>auto</connectionMode>
    <MSM>
        <security>
            <authEncryption>
                <authentication>WPA2PSK</authentication>
                <encryption>AES</encryption>
                <useOneX>false</useOneX>
            </authEncryption>
            <sharedKey>
                <keyType>passPhrase</keyType>
                <protected>false</protected>
                <keyMaterial>{password}</keyMaterial>
            </sharedKey>
        </security>
    </MSM>
</WLANProfile>"""

                # Save profile
                with open('temp_profile.xml', 'w') as f:
                    f.write(profile_xml)

                # Add profile
                subprocess.run(['netsh', 'wlan', 'add', 'profile', 'filename=temp_profile.xml'],
                             capture_output=True, timeout=10)

            # Connect
            result = subprocess.run(
                ['netsh', 'wlan', 'connect', f'name={ssid}'],
                capture_output=True,
                text=True,
                timeout=30
            )

            if 'successfully' in result.stdout.lower():
                return {"success": True, "message": f"Connected to {ssid}"}
            else:
                return {"success": False, "message": "Connection failed"}

        except Exception as e:
            return {"success": False, "message": str(e)}

    def _connect_macos(self, ssid: str, password: Optional[str]) -> Dict[str, any]:
        """Connect to WiFi on macOS"""
        try:
            if password:
                cmd = ['networksetup', '-setairportnetwork', 'en0', ssid, password]
            else:
                cmd = ['networksetup', '-setairportnetwork', 'en0', ssid]

            result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)

            if result.returncode == 0:
                return {"success": True, "message": f"Connected to {ssid}"}
            else:
                return {"success": False, "message": result.stderr}
        except Exception as e:
            return {"success": False, "message": str(e)}

    def get_status(self) -> Dict[str, any]:
        """Get current WiFi connection status"""
        try:
            if self.os_type == "Linux":
                return self._status_linux()
            elif self.os_type == "Windows":
                return self._status_windows()
            elif self.os_type == "Darwin":
                return self._status_macos()
            else:
                return {"connected": False, "ssid": None}
        except Exception as e:
            print(f"Error getting status: {e}")
            return {"connected": False, "ssid": None}

    def _status_linux(self) -> Dict[str, any]:
        """Get WiFi status on Linux"""
        try:
            result = subprocess.run(
                ['nmcli', '-t', '-f', 'ACTIVE,SSID', 'dev', 'wifi'],
                capture_output=True,
                text=True,
                timeout=5
            )

            for line in result.stdout.strip().split('\n'):
                if line.startswith('yes:'):
                    ssid = line.split(':', 1)[1]
                    return {"connected": True, "ssid": ssid}

            return {"connected": False, "ssid": None}
        except:
            return {"connected": False, "ssid": None}

    def _status_windows(self) -> Dict[str, any]:
        """Get WiFi status on Windows"""
        try:
            result = subprocess.run(
                ['netsh', 'wlan', 'show', 'interfaces'],
                capture_output=True,
                text=True,
                timeout=5
            )

            for line in result.stdout.split('\n'):
                if 'SSID' in line and 'BSSID' not in line:
                    ssid = line.split(':', 1)[1].strip()
                    return {"connected": True, "ssid": ssid}

            return {"connected": False, "ssid": None}
        except:
            return {"connected": False, "ssid": None}

    def _status_macos(self) -> Dict[str, any]:
        """Get WiFi status on macOS"""
        try:
            result = subprocess.run(
                ['/System/Library/PrivateFrameworks/Apple80211.framework/Versions/Current/Resources/airport', '-I'],
                capture_output=True,
                text=True,
                timeout=5
            )

            for line in result.stdout.split('\n'):
                if ' SSID:' in line:
                    ssid = line.split(':', 1)[1].strip()
                    return {"connected": True, "ssid": ssid}

            return {"connected": False, "ssid": None}
        except:
            return {"connected": False, "ssid": None}
