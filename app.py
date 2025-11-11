"""
Luvadryer - Heated Chamber Controller
Flask backend with REST API and WebSocket support
"""
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
from flask_socketio import SocketIO, emit
import os
import threading
import time
from services.wifi_manager import WiFiManager
from services.klipper_client import KlipperClient
from services.storage_manager import StorageManager
from services.git_manager import GitManager
from keyboard_controller import KeyboardController

# Timer management for cancellable heating cycles
active_timer_event = None
timer_lock = threading.Lock()

# Heartbeat monitoring for frontend connection
last_heartbeat = time.time()
heartbeat_lock = threading.Lock()
HEARTBEAT_INTERVAL = 30  # Frontend sends heartbeat every 30 seconds
HEARTBEAT_TIMEOUT = 300  # 5 minutes without heartbeat triggers emergency stop

# Initialize Flask app
app = Flask(__name__, static_folder='../frontend/dist')
app.config['SECRET_KEY'] = 'luvadryer-secret-key-change-in-production'
CORS(app)

# Initialize SocketIO for real-time updates
socketio = SocketIO(app, cors_allowed_origins="*")

# Initialize services
wifi_manager = WiFiManager()
storage = StorageManager()
keyboard = KeyboardController()
git_manager = GitManager()

# Initialize Klipper client with URL from settings
settings = storage.get_settings()
klipper = KlipperClient(settings.get('moonraker_url', 'http://localhost:7125'))

# Background thread for temperature monitoring
temp_monitoring_active = False


def heartbeat_monitor():
    """Monitor frontend heartbeat and trigger emergency stop if connection lost"""
    global last_heartbeat, active_timer_event

    while True:
        time.sleep(60)  # Check every minute

        with heartbeat_lock:
            time_since_heartbeat = time.time() - last_heartbeat

        # Check if heartbeat timeout exceeded
        if time_since_heartbeat > HEARTBEAT_TIMEOUT:
            print(f"WARNING: No heartbeat for {time_since_heartbeat:.0f} seconds - triggering emergency stop")

            try:
                # Emergency stop heater
                klipper.turn_off_chamber()

                # Cancel timer
                with timer_lock:
                    if active_timer_event:
                        active_timer_event.set()
                        active_timer_event = None

                # Emit emergency event
                socketio.emit('emergency_stop', {
                    "reason": "Frontend connection lost",
                    "message": "Heater stopped due to loss of connection"
                })

                print("EMERGENCY: Frontend disconnected - heater stopped")

                # Reset heartbeat to prevent repeated emergency stops
                with heartbeat_lock:
                    last_heartbeat = time.time()

            except Exception as e:
                print(f"CRITICAL: Emergency stop failed: {e}")


def background_temperature_monitor():
    """Background task to monitor and emit temperature + humidity updates"""
    global temp_monitoring_active
    while temp_monitoring_active:
        try:
            # Get full chamber status (temperature, humidity, heater power)
            settings = storage.get_settings()
            sensor_name = settings.get('sensor_name', 'enclosure_temp_hum')

            status_data = klipper.get_chamber_full_status(sensor_name)
            if status_data.get('success'):
                socketio.emit('chamber_update', status_data)
                # Also emit temperature_update for backward compatibility
                socketio.emit('temperature_update', {
                    'success': True,
                    'current_temp': status_data.get('temperature'),
                    'target_temp': status_data.get('target_temp'),
                    'power': status_data.get('heater_power')
                })
        except Exception as e:
            print(f"Chamber monitoring error: {e}")

        time.sleep(2)  # Update every 2 seconds


# ==================== WiFi Routes ====================

@app.route('/api/wifi/scan', methods=['GET'])
def wifi_scan():
    """Scan for available WiFi networks"""
    try:
        networks = wifi_manager.scan_networks()
        return jsonify({
            "success": True,
            "networks": networks,
            "count": len(networks)
        })
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500


@app.route('/api/wifi/connect', methods=['POST'])
def wifi_connect():
    """Connect to a WiFi network"""
    try:
        data = request.json
        ssid = data.get('ssid')
        password = data.get('password')

        if not ssid:
            return jsonify({"success": False, "message": "SSID is required"}), 400

        result = wifi_manager.connect(ssid, password)

        # Update settings if successful
        if result.get('success'):
            storage.update_settings({
                "wifi_configured": True,
                "last_ssid": ssid
            })

        return jsonify(result)

    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500


@app.route('/api/wifi/status', methods=['GET'])
def wifi_status():
    """Get current WiFi connection status"""
    try:
        status = wifi_manager.get_status()
        return jsonify(status)
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500


# ==================== Chamber Control Routes ====================

@app.route('/api/chamber/temperature', methods=['GET'])
def get_chamber_temperature():
    """Get current chamber temperature"""
    try:
        temp_data = klipper.get_chamber_temperature()
        return jsonify(temp_data)
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500


@app.route('/api/chamber/sensor', methods=['GET'])
def get_sensor_data():
    """Get full sensor data (temperature + humidity)"""
    try:
        sensor_name = request.args.get('name', 'enclosure_temp_hum')
        sensor_data = klipper.get_sensor_data(sensor_name)
        return jsonify(sensor_data)
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500


@app.route('/api/chamber/status', methods=['GET'])
def get_chamber_full_status():
    """Get complete chamber status (temperature, humidity, heater power)"""
    try:
        sensor_name = request.args.get('name', 'enclosure_temp_hum')
        status = klipper.get_chamber_full_status(sensor_name)
        return jsonify(status)
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500


@app.route('/api/chamber/set', methods=['POST'])
def set_chamber_temperature():
    """Set chamber target temperature and duration"""
    try:
        data = request.json
        target_temp = data.get('temperature', 0)
        duration = data.get('duration', 0)  # Duration in minutes

        # Validate temperature
        if not (0 <= target_temp <= 120):
            return jsonify({
                "success": False,
                "message": "Temperature must be between 0 and 120°C"
            }), 400

        # Validate duration
        MIN_DURATION = 1  # Minimum 1 minute
        MAX_DURATION = 1440  # Maximum 24 hours

        if duration < MIN_DURATION:
            return jsonify({
                "success": False,
                "message": f"Duration must be at least {MIN_DURATION} minute"
            }), 400

        if duration > MAX_DURATION:
            return jsonify({
                "success": False,
                "message": f"Duration cannot exceed {MAX_DURATION} minutes (24 hours)"
            }), 400

        # Set temperature with duration (Klipper-side timer)
        result = klipper.set_chamber_temperature(target_temp, duration)

        if result.get('success') and duration > 0:
            global active_timer_event

            # Cancel any existing timer before starting new one
            with timer_lock:
                if active_timer_event:
                    active_timer_event.set()

                # Create new cancellable timer
                cancel_event = threading.Event()
                active_timer_event = cancel_event

            # Schedule automatic shutdown after duration (with cancellable sleep)
            def shutdown_after_duration(duration_seconds, cancel_event):
                # Sleep in 1-second intervals, checking for cancellation
                for _ in range(duration_seconds):
                    if cancel_event.wait(timeout=1):
                        # Timer was cancelled
                        return

                # Duration complete, shut down heater
                klipper.turn_off_chamber()
                socketio.emit('chamber_timer_complete', {
                    "message": "Chamber heating cycle complete"
                })

            timer_thread = threading.Thread(
                target=shutdown_after_duration,
                args=(duration * 60, cancel_event),
                daemon=True
            )
            timer_thread.start()

            result['duration'] = duration
            result['auto_shutdown'] = True

        return jsonify(result)

    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500


@app.route('/api/chamber/off', methods=['POST'])
def turn_off_chamber():
    """Turn off chamber heater and cancel any active timer"""
    global active_timer_event

    try:
        # Cancel active timer if exists
        with timer_lock:
            if active_timer_event:
                active_timer_event.set()
                active_timer_event = None

        # Turn off heater
        result = klipper.turn_off_chamber()
        return jsonify(result)
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500


@app.route('/api/chamber/emergency-stop', methods=['POST'])
def emergency_stop():
    """Emergency stop - turn off all heaters"""
    try:
        result = klipper.emergency_stop()
        return jsonify(result)
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500


@app.route('/api/heartbeat', methods=['POST'])
def heartbeat():
    """Receive heartbeat from frontend to monitor connection"""
    global last_heartbeat

    with heartbeat_lock:
        last_heartbeat = time.time()

    return jsonify({"success": True, "timestamp": last_heartbeat})


# ==================== Presets Routes ====================

@app.route('/api/presets', methods=['GET'])
def get_presets():
    """Get all temperature/time presets"""
    try:
        presets = storage.get_presets()
        return jsonify({
            "success": True,
            "presets": presets
        })
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500


@app.route('/api/presets', methods=['POST'])
def add_preset():
    """Create a new preset"""
    try:
        data = request.json
        name = data.get('name')
        temperature = data.get('temperature')
        duration = data.get('duration')

        if not name or temperature is None or duration is None:
            return jsonify({
                "success": False,
                "message": "Name, temperature, and duration are required"
            }), 400

        result = storage.add_preset(name, temperature, duration)
        return jsonify(result)

    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500


@app.route('/api/presets/<preset_id>', methods=['PUT'])
def update_preset(preset_id):
    """Update an existing preset"""
    try:
        data = request.json
        result = storage.update_preset(preset_id, data)
        return jsonify(result)
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500


@app.route('/api/presets/<preset_id>', methods=['DELETE'])
def delete_preset(preset_id):
    """Delete a preset"""
    try:
        result = storage.delete_preset(preset_id)
        return jsonify(result)
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500


# ==================== Settings Routes ====================

@app.route('/api/settings', methods=['GET'])
def get_settings():
    """Get application settings"""
    try:
        settings = storage.get_settings()
        return jsonify({
            "success": True,
            "settings": settings
        })
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500


@app.route('/api/settings', methods=['PUT'])
def update_settings():
    """Update application settings"""
    try:
        data = request.json
        settings = storage.update_settings(data)

        # Update Klipper client URL if changed
        if 'moonraker_url' in data:
            global klipper
            klipper = KlipperClient(data['moonraker_url'])

        return jsonify({
            "success": True,
            "settings": settings
        })
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500


@app.route('/api/settings/reset', methods=['POST'])
def reset_settings():
    """Reset all settings to defaults"""
    try:
        result = storage.reset_to_defaults()
        return jsonify(result)
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500


@app.route('/api/settings/setup-complete', methods=['POST'])
def complete_setup():
    """Mark initial setup as complete"""
    try:
        storage.mark_setup_complete()
        return jsonify({
            "success": True,
            "message": "Setup completed"
        })
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500


# ==================== Keyboard Routes ====================

@app.route('/api/keyboard/show', methods=['POST'])
def keyboard_show():
    """Show on-screen keyboard"""
    try:
        data = request.json or {}
        numeric = data.get('numeric', False)
        result = keyboard.show(numeric=numeric)
        return jsonify(result)
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500


@app.route('/api/keyboard/hide', methods=['POST'])
def keyboard_hide():
    """Hide on-screen keyboard"""
    try:
        result = keyboard.hide()
        return jsonify(result)
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500


@app.route('/api/keyboard/toggle', methods=['POST'])
def keyboard_toggle():
    """Toggle keyboard visibility"""
    try:
        result = keyboard.toggle()
        return jsonify(result)
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500


@app.route('/api/keyboard/status', methods=['GET'])
def keyboard_status():
    """Get keyboard status"""
    try:
        is_running = keyboard.is_running()
        return jsonify({
            "success": True,
            "running": is_running
        })
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500


# ==================== System Routes ====================

@app.route('/api/system/info', methods=['GET'])
def system_info():
    """Get system and Klipper connection info"""
    try:
        klipper_connected = klipper.test_connection()
        wifi_status = wifi_manager.get_status()
        settings = storage.get_settings()

        return jsonify({
            "success": True,
            "klipper_connected": klipper_connected,
            "wifi_status": wifi_status,
            "first_boot": settings.get('first_boot', True)
        })
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500


# ==================== Git/Update Routes ====================

@app.route('/api/updates/check', methods=['POST'])
def check_updates():
    """Check for updates for both frontend and backend repos"""
    try:
        data = request.json or {}
        branch = data.get('branch', 'main')

        frontend_update = git_manager.check_for_updates('frontend', branch)
        backend_update = git_manager.check_for_updates('backend', branch)

        return jsonify({
            "success": True,
            "frontend": frontend_update,
            "backend": backend_update
        })
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500


@app.route('/api/updates/current', methods=['GET'])
def get_current_versions():
    """Get current commit versions for both repos"""
    try:
        repo_type = request.args.get('repo')

        if repo_type:
            # Get specific repo
            result = git_manager.get_current_commit(repo_type)
            return jsonify(result)
        else:
            # Get both repos
            frontend = git_manager.get_current_commit('frontend')
            backend = git_manager.get_current_commit('backend')

            return jsonify({
                "success": True,
                "frontend": frontend,
                "backend": backend
            })
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500


@app.route('/api/updates/history', methods=['GET'])
def get_commit_history():
    """Get commit history for a repo"""
    try:
        repo_type = request.args.get('repo', 'frontend')
        branch = request.args.get('branch', 'main')
        limit = int(request.args.get('limit', 20))

        result = git_manager.get_commit_history(repo_type, branch, limit)
        return jsonify(result)
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500


@app.route('/api/updates/pull', methods=['POST'])
def pull_updates():
    """Pull and apply updates for a repo"""
    try:
        data = request.json
        repo_type = data.get('repo')
        branch = data.get('branch', 'main')

        if not repo_type:
            return jsonify({
                "success": False,
                "message": "repo parameter is required"
            }), 400

        result = git_manager.pull_updates(repo_type, branch)
        return jsonify(result)
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500


@app.route('/api/updates/checkout', methods=['POST'])
def checkout_version():
    """Checkout a specific commit (version rollback)"""
    try:
        data = request.json
        repo_type = data.get('repo')
        commit_sha = data.get('commit')

        if not repo_type or not commit_sha:
            return jsonify({
                "success": False,
                "message": "repo and commit parameters are required"
            }), 400

        result = git_manager.checkout_commit(repo_type, commit_sha)
        return jsonify(result)
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500


@app.route('/api/updates/status', methods=['GET'])
def get_repo_status():
    """Get repository status (branch, changes, etc.)"""
    try:
        repo_type = request.args.get('repo')

        if repo_type:
            result = git_manager.get_repo_status(repo_type)
            return jsonify(result)
        else:
            frontend = git_manager.get_repo_status('frontend')
            backend = git_manager.get_repo_status('backend')
            return jsonify({
                "success": True,
                "frontend": frontend,
                "backend": backend
            })
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500


# ==================== Klipper Config Routes ====================

@app.route('/api/klipper/config', methods=['GET'])
def get_klipper_config():
    """Read the Klipper printer.cfg file"""
    try:
        # Common Klipper config paths
        config_paths = [
            '/home/pi/printer_data/config/printer.cfg',
            '/home/biqu/printer_data/config/printer.cfg',
            os.path.expanduser('~/printer_data/config/printer.cfg'),
            os.path.expanduser('~/klipper_config/printer.cfg')
        ]

        config_path = None
        for path in config_paths:
            if os.path.exists(path):
                config_path = path
                break

        if not config_path:
            return jsonify({
                "success": False,
                "message": "printer.cfg not found in standard locations"
            }), 404

        with open(config_path, 'r') as f:
            config_content = f.read()

        return jsonify({
            "success": True,
            "config": config_content,
            "path": config_path
        })

    except PermissionError:
        return jsonify({
            "success": False,
            "message": "Permission denied. Run the application with appropriate permissions."
        }), 403
    except Exception as e:
        return jsonify({
            "success": False,
            "message": f"Error reading config: {str(e)}"
        }), 500


@app.route('/api/klipper/config', methods=['POST'])
def save_klipper_config():
    """Save the Klipper printer.cfg file"""
    try:
        data = request.json
        config_content = data.get('config')
        config_path = data.get('path')

        if not config_content:
            return jsonify({
                "success": False,
                "message": "Config content is required"
            }), 400

        if not config_path:
            return jsonify({
                "success": False,
                "message": "Config path is required"
            }), 400

        # Validate that the path is a Klipper config path (security check)
        if 'printer.cfg' not in config_path:
            return jsonify({
                "success": False,
                "message": "Invalid config file path"
            }), 400

        # Create backup before saving
        backup_path = f"{config_path}.backup"
        if os.path.exists(config_path):
            import shutil
            shutil.copy2(config_path, backup_path)

        # Write the new config
        with open(config_path, 'w') as f:
            f.write(config_content)

        return jsonify({
            "success": True,
            "message": "Configuration saved successfully. Restart Klipper to apply changes.",
            "backup_path": backup_path
        })

    except PermissionError:
        return jsonify({
            "success": False,
            "message": "Permission denied. Run the application with appropriate permissions."
        }), 403
    except Exception as e:
        return jsonify({
            "success": False,
            "message": f"Error saving config: {str(e)}"
        }), 500


@app.route('/api/klipper/restart', methods=['POST'])
def restart_klipper():
    """Restart Klipper firmware (requires moonraker)"""
    try:
        result = klipper.restart_firmware()
        return jsonify(result)
    except Exception as e:
        return jsonify({
            "success": False,
            "message": f"Error restarting Klipper: {str(e)}"
        }), 500


# ==================== WebSocket Events ====================

@socketio.on('connect')
def handle_connect():
    """Handle client connection"""
    print('Client connected')
    emit('connection_response', {'message': 'Connected to Luvadryer'})


@socketio.on('disconnect')
def handle_disconnect():
    """Handle client disconnection"""
    print('Client disconnected')


@socketio.on('start_monitoring')
def start_monitoring():
    """Start temperature monitoring"""
    global temp_monitoring_active
    if not temp_monitoring_active:
        temp_monitoring_active = True
        thread = threading.Thread(target=background_temperature_monitor, daemon=True)
        thread.start()
        emit('monitoring_started', {'message': 'Temperature monitoring started'})


@socketio.on('stop_monitoring')
def stop_monitoring():
    """Stop temperature monitoring"""
    global temp_monitoring_active
    temp_monitoring_active = False
    emit('monitoring_stopped', {'message': 'Temperature monitoring stopped'})


# ==================== Frontend Routes ====================

@app.route('/', defaults={'path': ''})
@app.route('/<path:path>')
def serve_frontend(path):
    """Serve React frontend"""
    if path != "" and os.path.exists(os.path.join(app.static_folder, path)):
        return send_from_directory(app.static_folder, path)
    else:
        return send_from_directory(app.static_folder, 'index.html')


# ==================== Main ====================

if __name__ == '__main__':
    print("=" * 50)
    print("Luvadryer - Heated Chamber Controller")
    print("=" * 50)
    print("Backend server starting...")
    print("Access the application at: http://localhost:5000")
    print("=" * 50)

    # Start heartbeat monitor thread
    monitor_thread = threading.Thread(target=heartbeat_monitor, daemon=True)
    monitor_thread.start()
    print("Heartbeat monitor started")

    # Run with SocketIO
    socketio.run(app, host='0.0.0.0', port=5000, debug=True, allow_unsafe_werkzeug=True)
