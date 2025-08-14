from flask import Flask, render_template, request, flash, session, redirect, url_for, jsonify
import os
import threading
from datetime import datetime
import logging
from db_operations import (
    get_ocr_stats, get_metadata_with_ocr,
    update_ocr_settings, get_ocr_settings, reset_ocr_progress,
    ensure_tables_exist, update_ocr_endpoint, get_ocr_endpoint,
    update_ocr_service, get_ocr_service, update_ocrspace_apikey, get_ocrspace_apikey,
    update_ocr_timeout, get_ocr_timeout,
    reset_database
)
from scheduler import stop_event, run_scheduler
from jinja2 import DictLoader

# Set up logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('web_service.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# Initialize Flask app with template loader
templates = {
    'dashboard/index.html': """
<!DOCTYPE html>
<html>
<head>
    <title>OCR Processing System</title>
    <style>
        body {
            font-family: Arial, sans-serif;
            margin: 20px;
            background-color: #f5f5f5;
        }
        .container {
            max-width: 800px;
            margin: 0 auto;
            background-color: white;
            padding: 20px;
            border-radius: 5px;
            box-shadow: 0 2px 5px rgba(0,0,0,0.1);
        }
        h1 {
            color: #333;
            margin-bottom: 30px;
        }
        .nav {
            margin-bottom: 20px;
        }
        .nav a {
            margin-right: 20px;
            color: #007bff;
            text-decoration: none;
        }
        .stats {
            display: flex;
            justify-content: space-between;
            margin-top: 20px;
        }
        .stat-item {
            text-align: center;
            flex: 1;
            padding: 20px;
            background-color: #f8f9fa;
            border-radius: 5px;
            margin: 0 10px;
            box-shadow: 0 2px 4px rgba(0,0,0,0.05);
        }
        .stat-value {
            font-size: 32px;
            font-weight: bold;
            color: #007bff;
            margin-bottom: 10px;
        }
        .stat-label {
            color: #666;
            font-size: 14px;
            text-transform: uppercase;
            letter-spacing: 1px;
        }
        .progress-container {
            margin: 30px 0;
            padding: 20px;
            background-color: #f8f9fa;
            border-radius: 5px;
        }
        .progress-bar {
            width: 100%;
            height: 20px;
            background-color: #e9ecef;
            border-radius: 10px;
            overflow: hidden;
            margin: 10px 0;
        }
        .progress {
            height: 100%;
            background-color: #007bff;
            transition: width 0.5s ease-in-out;
        }
    </style>
</head>
<body>
    <div class="container">
        <div class="nav">
            <a href="/">Dashboard</a>
            <a href="/metadata">Photo Metadata</a>
            <a href="/ocr_settings">OCR Settings</a>
        </div>

        <h1>OCR Processing Dashboard</h1>
        
        <div class="progress-container">
            <h3>Overall Progress</h3>
            <div class="progress-bar">
                <div class="progress" style="width: {{ progress }}%"></div>
            </div>
            <p>{{ progress }}% Complete</p>
        </div>

        <div class="stats">
            <div class="stat-item">
                <div class="stat-value">{{ total_count }}</div>
                <div class="stat-label">Total Photos</div>
            </div>
            <div class="stat-item">
                <div class="stat-value">{{ processed_count }}</div>
                <div class="stat-label">Processed</div>
            </div>
            <div class="stat-item">
                <div class="stat-value">{{ pending_count }}</div>
                <div class="stat-label">Pending</div>
            </div>
        </div>
    </div>
</body>
</html>
""",
    'metadata/index.html': """
<!DOCTYPE html>
<html>
<head>
    <title>OCR Processing System</title>
    <meta http-equiv="refresh" content="10">
    <style>
        body {
            font-family: Arial, sans-serif;
            margin: 20px;
            background-color: #f5f5f5;
        }
        .container {
            max-width: 800px;
            margin: 0 auto;
            background-color: white;
            padding: 20px;
            border-radius: 5px;
            box-shadow: 0 2px 5px rgba(0,0,0,0.1);
        }
        h1 {
            color: #333;
            margin-bottom: 30px;
        }
        .nav {
            margin-bottom: 20px;
        }
        .nav a {
            margin-right: 20px;
            color: #007bff;
            text-decoration: none;
        }
        .progress-container {
            margin: 30px 0;
            padding: 20px;
            background-color: #f8f9fa;
            border-radius: 5px;
        }
        .progress-bar {
            width: 100%;
            height: 20px;
            background-color: #e9ecef;
            border-radius: 10px;
            overflow: hidden;
            margin: 10px 0;
        }
        .progress {
            height: 100%;
            background-color: #007bff;
            transition: width 0.5s ease-in-out;
        }
        .btn {
            padding: 10px 20px;
            border: none;
            border-radius: 4px;
            cursor: pointer;
            font-size: 14px;
        }
        .btn-primary {
            background-color: #007bff;
            color: white;
        }
        .btn-danger {
            background-color: #dc3545;
            color: white;
        }
        .table {
            width: 100%;
            border-collapse: collapse;
            margin-top: 20px;
        }
        .table th, .table td {
            padding: 12px;
            text-align: left;
            border-bottom: 1px solid #ddd;
        }
        .table th {
            background-color: #f8f9fa;
            font-weight: bold;
        }
        .pagination {
            margin-top: 20px;
            text-align: center;
        }
        .pagination a {
            padding: 8px 16px;
            margin: 0 4px;
            border: 1px solid #ddd;
            text-decoration: none;
            color: #007bff;
        }
        .pagination a.active {
            background-color: #007bff;
            color: white;
            border-color: #007bff;
        }
        /* Add these styles for table column control */
        .filename-cell {
            max-width: 300px;
            white-space: normal;
            word-wrap: break-word;
            word-break: break-all;
        }
        .ocr-text-cell {
            max-width: 300px;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
            cursor: help;
        }
        .id-cell {
            width: 70px;
        }
        .status-cell {
            width: 100px;
        }
        .time-cell {
            width: 150px;
        }
        /* Tooltip styles */
        [data-tooltip] {
            position: relative;
        }
        [data-tooltip]:hover::before {
            content: attr(data-tooltip);
            position: absolute;
            bottom: 100%;
            left: 0;
            background-color: #333;
            color: white;
            padding: 5px 10px;
            border-radius: 4px;
            font-size: 14px;
            white-space: normal;
            word-wrap: break-word;
            max-width: 400px;
            z-index: 1000;
        }
    </style>
</head>
<body>
    <div class="container">
        <div class="nav">
            <a href="/">Dashboard</a>
            <a href="/metadata">Photo Metadata</a>
            <a href="/ocr_settings">OCR Settings</a>
        </div>

        <h1>Photo Metadata</h1>

        <div class="progress-container">
            <h3>Processing Status</h3>
            <p>Last processed: {{ last_processed_time }}</p>
            <div class="progress-bar">
                <div class="progress" style="width: {{ progress }}%"></div>
            </div>
            <p>{{ progress }}% Complete ({{ processed_count }} / {{ total_count }} photos)</p>
        </div>

        <table class="table">
            <thead>
                <tr>
                    <th class="id-cell">ID</th>
                    <th class="filename-cell">Filename</th>
                    <th class="status-cell">Status</th>
                    <th class="time-cell">Processed At</th>
                    <th class="ocr-text-cell">OCR Text</th>
                </tr>
            </thead>
            <tbody>
                {% for photo in photos %}
                <tr>
                    <td class="id-cell">{{ photo.id_unit }}</td>
                    <td class="filename-cell">{{ photo.filename }}</td>
                    <td class="status-cell">{{ "Processed" if photo.ocr_processed else "Pending" }}</td>
                    <td class="time-cell">{{ photo.ocr_processed_at.strftime('%Y-%m-%d %H:%M:%S') if photo.ocr_processed_at else "Not processed" }}</td>
                    <td class="ocr-text-cell" title="{{ photo.ocr_text }}">
                        {{ photo.ocr_text[:20] + '...' if photo.ocr_text and photo.ocr_text|length > 20 else photo.ocr_text }}
                    </td>
                </tr>
                {% endfor %}
            </tbody>
        </table>

        <div class="pagination">
            {% if total_pages > 1 %}
                <a href="{{ url_for('metadata', page=1) }}" {% if page == 1 %}class="active"{% endif %}>First</a>
                {% for p in range(max(1, page - 2), min(total_pages + 1, page + 3)) %}
                    <a href="{{ url_for('metadata', page=p) }}" {% if p == page %}class="active"{% endif %}>
                        {{ p }}
                    </a>
                {% endfor %}
                <a href="{{ url_for('metadata', page=total_pages) }}" {% if page == total_pages %}class="active"{% endif %}>Last</a>
            {% endif %}
        </div>
    </div>

    <script>
    function toggleScheduler() {
        const btn = document.getElementById('schedulerBtn');
        const action = btn.textContent.includes('Stop') ? 'stop' : 'start';
        
        fetch('/toggle_scheduler', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
            },
            body: JSON.stringify({ action: action })
        })
        .then(response => {
            if (response.ok) {
                btn.textContent = action === 'stop' ? 'Start OCR Service' : 'Stop OCR Service';
                if (action === 'start') {
                    startAutoRefresh();
                } else {
                    stopAutoRefresh();
                }
            } else {
                alert('Failed to toggle OCR service');
            }
        })
        .catch(error => {
            console.error('Error:', error);
            alert('Error toggling OCR service');
        });
    }

    let refreshInterval;

    function startAutoRefresh() {
        refreshInterval = setInterval(() => {
            location.reload();
        }, 10000);
    }

    function stopAutoRefresh() {
        if (refreshInterval) {
            clearInterval(refreshInterval);
        }
    }

    if (document.getElementById('schedulerBtn').textContent.includes('Stop')) {
        startAutoRefresh();
    }

    window.onbeforeunload = function() {
        stopAutoRefresh();
    };

    function restartOCR() {
        if (!confirm('Are you sure you want to restart the OCR process? This will reset all progress.')) {
            return;
        }
        
        fetch('/restart_ocr', {
            method: 'POST'
        })
        .then(response => {
            if (response.ok) {
                location.reload();
            } else {
                alert('Failed to restart OCR process');
            }
        })
        .catch(error => {
            console.error('Error:', error);
            alert('Error restarting OCR process');
        });
    }
    </script>
</body>
</html>
""",
    'settings/index.html': """
<!DOCTYPE html>
<html>
<head>
    <title>OCR Settings</title>
    <style>
        body {
            font-family: Arial, sans-serif;
            margin: 20px;
            background-color: #f5f5f5;
        }
        .container {
            max-width: 800px;
            margin: 0 auto;
            background-color: white;
            padding: 20px;
            border-radius: 5px;
            box-shadow: 0 2px 5px rgba(0,0,0,0.1);
        }
        h1 {
            color: #333;
            margin-bottom: 30px;
        }
        .nav {
            margin-bottom: 20px;
        }
        .nav a {
            margin-right: 20px;
            color: #007bff;
            text-decoration: none;
        }
        .form-group {
            margin-bottom: 20px;
        }
        .form-group label {
            display: block;
            margin-bottom: 5px;
            font-weight: bold;
        }
        .form-control {
            width: 100%;
            padding: 8px;
            border: 1px solid #ddd;
            border-radius: 4px;
            box-sizing: border-box;
        }
        .form-text {
            font-size: 12px;
            color: #666;
            margin-top: 5px;
        }
        .btn {
            padding: 10px 20px;
            border: none;
            border-radius: 4px;
            cursor: pointer;
            font-size: 14px;
        }
        .btn-primary {
            background-color: #007bff;
            color: white;
        }
        .btn-danger {
            background-color: #dc3545;
            color: white;
        }
        .alert {
            padding: 15px;
            margin-bottom: 20px;
            border: 1px solid transparent;
            border-radius: 4px;
        }
        .alert-success {
            color: #155724;
            background-color: #d4edda;
            border-color: #c3e6cb;
        }
        .alert-danger {
            color: #721c24;
            background-color: #f8d7da;
            border-color: #f5c6cb;
        }
    </style>
</head>
<body>
    <div class="container">
        <div class="nav">
            <a href="/">Dashboard</a>
            <a href="/metadata">Photo Metadata</a>
            <a href="/ocr_settings">OCR Settings</a>
        </div>

        <h1>OCR Settings</h1>
        
        {% with messages = get_flashed_messages() %}
            {% if messages %}
                {% for message in messages %}
                    <div class="alert alert-success">{{ message }}</div>
                {% endfor %}
            {% endif %}
        {% endwith %}

        <form method="POST">
            <div class="form-group">
                <label for="language">OCR Language</label>
                <select name="language" id="language" class="form-control">
                    {% for lang in languages %}
                        <option value="{{ lang }}" {% if lang == current_language %}selected{% endif %}>
                            {{ lang }}
                        </option>
                    {% endfor %}
                </select>
                <small class="form-text text-muted">Select the primary language for OCR processing</small>
            </div>

            <div class="form-group">
                <label for="service">OCR Service</label>
                <select name="service" id="service" class="form-control">
                    <option value="local" {% if current_service == 'local' %}selected{% endif %}>Local OCR</option>
                    <option value="ocrspace" {% if current_service == 'ocrspace' %}selected{% endif %}>OCR.space</option>
                </select>
                <small class="form-text text-muted">Select which OCR service to use</small>
            </div>

            <div id="local-settings" {% if current_service != 'local' %}style="display: none;"{% endif %}>
                <div class="form-group">
                    <label for="endpoint">Local OCR Endpoint</label>
                    <input type="text" name="endpoint" id="endpoint" class="form-control" 
                           value="{{ endpoint_url }}" placeholder="http://localhost:18080/ocr/">
                    <small class="form-text text-muted">The URL of your local OCR service</small>
                </div>
            </div>

            <div id="ocrspace-settings" {% if current_service != 'ocrspace' %}style="display: none;"{% endif %}>
                <div class="form-group">
                    <label for="apikey">OCR.space API Key</label>
                    <input type="text" name="apikey" id="apikey" class="form-control" 
                           value="{{ api_key }}" placeholder="Your OCR.space API key">
                    <small class="form-text text-muted">Get your API key from OCR.space</small>
                </div>
            </div>

            <div class="form-group">
                <label for="timeout">OCR Timeout (seconds)</label>
                <input type="number" name="timeout" id="timeout" class="form-control" 
                       value="{{ timeout }}" min="1" max="300" placeholder="30">
                <small class="form-text text-muted">The timeout for OCR processing (in seconds, 1-300)</small>
            </div>

            <button type="submit" class="btn btn-primary">Save Settings</button>
            
            {% if scheduler_running %}
            <button type="button" class="btn btn-danger" onclick="toggleScheduler('stop')">Stop Scheduler</button>
            {% else %}
            <button type="button" class="btn btn-primary" onclick="toggleScheduler('start')">Start Scheduler</button>
            {% endif %}
        </form>

        <div style="margin-top: 30px; padding-top: 20px; border-top: 1px solid #eee;">
            <h3>Database Management</h3>
            <div style="margin-top: 10px;">
                <button class="btn btn-danger" onclick="resetDatabase()">Reset Database</button>
            </div>
            <p class="text-muted" style="margin-top: 10px;">
                Warning: This will delete all OCR progress and reset to default settings.
            </p>
        </div>
    </div>

    <script>
        document.getElementById('service').addEventListener('change', function() {
            var localSettings = document.getElementById('local-settings');
            var ocrspaceSettings = document.getElementById('ocrspace-settings');
            
            if (this.value === 'local') {
                localSettings.style.display = 'block';
                ocrspaceSettings.style.display = 'none';
            } else {
                localSettings.style.display = 'none';
                ocrspaceSettings.style.display = 'block';
            }
        });

        function toggleScheduler(action) {
            fetch('/toggle_scheduler', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                },
                body: JSON.stringify({
                    action: action
                })
            })
            .then(response => {
                if (response.ok) {
                    window.location.reload();
                } else {
                    alert('Failed to ' + action + ' scheduler');
                }
            })
            .catch(error => {
                console.error('Error:', error);
                alert('Error toggling scheduler');
            });
        }

        function resetDatabase() {
            if (!confirm('WARNING: This will delete all OCR progress and reset to default settings. Are you sure?')) {
                return;
            }
            
            fetch('/reset_database', {
                method: 'POST'
            })
            .then(response => {
                if (response.ok) {
                    alert('Database reset successfully. The page will now reload.');
                    location.reload();
                } else {
                    alert('Failed to reset database');
                }
            })
            .catch(error => {
                console.error('Error:', error);
                alert('Error resetting database');
            });
        }
    </script>
</body>
</html>
"""
}

app = Flask(__name__)
app.jinja_loader = DictLoader(templates)
app.secret_key = os.urandom(24)
scheduler_thread = None
scheduler_status = True

# Add language list dictionary
SUPPORTED_LANGUAGES = {
    'abq': 'Abaza', 'ady': 'Adyghe', 'af': 'Afrikaans',
    'ar': 'Arabic', 'as': 'Assamese', 'az': 'Azerbaijani',
    'be': 'Belarusian', 'bg': 'Bulgarian', 'bn': 'Bengali',
    'ch_sim': 'Simplified Chinese', 'ch_tra': 'Traditional Chinese',
    'cs': 'Czech', 'cy': 'Welsh', 'da': 'Danish', 'de': 'German',
    'en': 'English', 'es': 'Spanish', 'et': 'Estonian',
    'fa': 'Persian', 'fr': 'French', 'hi': 'Hindi',
    'hr': 'Croatian', 'hu': 'Hungarian', 'id': 'Indonesian',
    'it': 'Italian', 'ja': 'Japanese', 'ko': 'Korean',
    'ru': 'Russian', 'th': 'Thai', 'vi': 'Vietnamese'
}

def get_scheduler_status():
    """Check if scheduler is running"""
    global scheduler_status
    scheduler_status = scheduler_status and scheduler_thread is not None and scheduler_thread.is_alive()
    return scheduler_status

def set_scheduler_status(status):
    global scheduler_status
    scheduler_status = status

def restart_scheduler():
    """Restart the scheduler thread"""
    global scheduler_thread
    if scheduler_thread and scheduler_thread.is_alive():
        stop_event.set()
        scheduler_thread.join(timeout=5)
        stop_event.clear()
    
    scheduler_thread = threading.Thread(target=run_scheduler)
    scheduler_thread.daemon = True
    scheduler_thread.start()

@app.route('/')
def index():
    try:
        stats = get_ocr_stats()
        total_count = stats['total_count'] or 0
        processed_count = stats['processed_count'] or 0
        pending_count = total_count - processed_count
        progress = round((processed_count / total_count * 100) if total_count > 0 else 0, 1)
        
        return render_template(
            'dashboard/index.html',
            total_count=total_count,
            processed_count=processed_count,
            pending_count=pending_count,
            progress=progress
        )
    except Exception as e:
        return f"Error: {str(e)}", 500

@app.route('/metadata')
def metadata():
    try:
        page = max(1, int(request.args.get('page', 1)))
        per_page = 50
        
        stats = get_ocr_stats()
        total_count = stats['total_count'] or 0
        processed_count = stats['processed_count'] or 0
        last_processed = stats['last_processed']
        
        progress = round((processed_count / total_count * 100) if total_count > 0 else 0, 1)
        last_processed_time = (
            last_processed.strftime('%Y-%m-%d %H:%M:%S') 
            if last_processed else 'No files processed yet'
        )
        
        photos, total_items = get_metadata_with_ocr(page, per_page)
        total_pages = max(1, (total_items + per_page - 1) // per_page)
        
        if page > total_pages:
            return redirect(url_for('metadata', page=total_pages))
        
        return render_template(
            'metadata/index.html',
            photos=photos,
            progress=progress,
            processed_count=processed_count,
            total_count=total_count,
            last_processed_time=last_processed_time,
            page=page,
            per_page=per_page,
            total_pages=total_pages,
            total_items=total_items,
            min=min,
            max=max,
            scheduler_running=get_scheduler_status()
        )
    except Exception as e:
        return f"Error: {str(e)}", 500

@app.route('/ocr_settings', methods=['GET', 'POST'])
def ocr_settings():
    try:
        if request.method == 'POST':
            language = request.form.get('language', 'en')
            if language in SUPPORTED_LANGUAGES:
                update_ocr_settings(language)
                
            service = request.form.get('service', 'local')
            update_ocr_service(service)
            
            if service == 'local':
                endpoint = request.form.get('endpoint', '').strip()
                if endpoint:
                    update_ocr_endpoint(endpoint)
            elif service == 'ocrspace':
                apikey = request.form.get('apikey', '').strip()
                if apikey:
                    update_ocrspace_apikey(apikey)
            
            # Handle timeout setting
            timeout = request.form.get('timeout', '30').strip()
            try:
                timeout_val = int(timeout)
                if timeout_val > 0:
                    update_ocr_timeout(timeout_val)
            except ValueError:
                flash('Invalid timeout value. Using default (30 seconds)')
                
            flash('Settings updated successfully')
        
        current_language = get_ocr_settings()
        current_service = get_ocr_service()
        endpoint_url = get_ocr_endpoint()
        api_key = get_ocrspace_apikey()
        timeout = get_ocr_timeout()
        
        return render_template(
            'settings/index.html',
            current_language=current_language,
            current_service=current_service,
            endpoint_url=endpoint_url,
            api_key=api_key,
            timeout=timeout,
            languages=SUPPORTED_LANGUAGES,
            scheduler_running=get_scheduler_status()
        )
    except Exception as e:
        return f"Error: {str(e)}", 500

@app.route('/restart_ocr', methods=['POST'])
def restart_ocr():
    try:
        reset_ocr_progress()
        restart_scheduler()
        return "OCR process and scheduler restarted successfully", 200
    except Exception as e:
        return f"Error restarting OCR: {str(e)}", 500

@app.route('/toggle_scheduler', methods=['POST'])
def toggle_scheduler():
    try:
        action = request.json.get('action')
        
        if action == 'stop' and get_scheduler_status():
            logger.info("Stopping scheduler")
            stop_event.set()  # Request stop
            if scheduler_thread and scheduler_thread.is_alive():
                scheduler_thread.join(timeout=10)  # Wait up to 10 seconds
                if scheduler_thread.is_alive():
                    logger.warning("Scheduler thread did not stop within timeout")
                else:
                    logger.info("Scheduler thread stopped successfully")
            set_scheduler_status(False)
            return "Scheduler stopped successfully", 200
            
        elif action == 'start' and not get_scheduler_status():
            logger.info("Starting scheduler")
            stop_event.clear()  # Clear any previous stop request
            set_scheduler_status(True)
            restart_scheduler()
            return "Scheduler started successfully", 200
            
        else:
            return "Invalid action or scheduler already in desired state", 400
            
    except Exception as e:
        logger.error(f"Error controlling scheduler: {str(e)}")
        return f"Error controlling scheduler: {str(e)}", 500

@app.route('/reset_database', methods=['POST'])
def reset_db():
    """Reset the database by dropping and recreating tables"""
    try:
        reset_database()
        return "Database reset successfully", 200
    except Exception as e:
        return f"Error resetting database: {str(e)}", 500

if __name__ == '__main__':
    import argparse
    
    parser = argparse.ArgumentParser(description='OCR Processing Web Service')
    parser.add_argument('--port', type=int, default=55000, help='Port to run the web service on')
    
    args = parser.parse_args()
    app.run(host='0.0.0.0', port=args.port, debug=True) 