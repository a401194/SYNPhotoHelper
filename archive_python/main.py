import sys
import threading
from web_service import app, scheduler_thread, set_scheduler_status, restart_scheduler
from scheduler import run_scheduler
import argparse
import socket
import time
from db_operations import ensure_tables_exist
import os
import atexit
import logging

# Set up logging
logger = logging.getLogger(__name__)

def setup_logging():
    """Setup logging configuration"""
    if getattr(sys, 'frozen', False):
        # Running as packaged executable
        app_dir = os.path.dirname(os.path.abspath(sys.executable))
        # Add the PyInstaller bundle directory to sys.path
        bundle_dir = getattr(sys, '_MEIPASS', app_dir)
        sys.path.insert(0, bundle_dir)
    else:
        # Running as script
        app_dir = os.path.dirname(os.path.abspath(__file__))
        
    log_dir = os.path.join(app_dir, 'logs')
    if not os.path.exists(log_dir):
        try:
            os.makedirs(log_dir)
            print(f"Created log directory: {log_dir}")
        except Exception as e:
            print(f"Failed to create log directory {log_dir}: {e}")
            log_dir = app_dir  # Fallback to app directory
            print(f"Using fallback log directory: {log_dir}")
        
    log_file = os.path.join(log_dir, 'ocr_service.log')
    
    try:
        logging.basicConfig(
            level=logging.INFO,
            format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
            handlers=[
                logging.FileHandler(log_file),
                logging.StreamHandler()
            ]
        )
        print(f"Logging configured to: {log_file}")
    except Exception as e:
        print(f"Failed to configure logging to {log_file}: {e}")
        # Fallback to app directory
        log_file = os.path.join(app_dir, 'ocr_service.log')
        try:
            logging.basicConfig(
                level=logging.INFO,
                format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
                handlers=[
                    logging.FileHandler(log_file),
                    logging.StreamHandler()
                ]
            )
            print(f"Logging configured to fallback location: {log_file}")
        except Exception as e:
            print(f"Failed to configure logging to fallback location: {e}")

def daemonize():
    """Daemonize the process"""
    # First fork
    try:
        pid = os.fork()
        if pid > 0:
            sys.exit(0)
    except OSError as err:
        sys.stderr.write(f'fork #1 failed: {err}\n')
        sys.exit(1)

    # Get the directory of the executable
    if getattr(sys, 'frozen', False):
        # Running as packaged executable
        app_dir = os.path.dirname(os.path.abspath(sys.executable))
        # Add the PyInstaller bundle directory to sys.path
        bundle_dir = getattr(sys, '_MEIPASS', app_dir)
        sys.path.insert(0, bundle_dir)
        os.environ['PATH'] = bundle_dir + os.pathsep + os.environ.get('PATH', '')
    else:
        # Running as script
        app_dir = os.path.dirname(os.path.abspath(__file__))

    # Decouple from parent environment
    os.chdir(app_dir)  # Change to app directory
    os.setsid()
    os.umask(0)

    # Second fork
    try:
        pid = os.fork()
        if pid > 0:
            sys.exit(0)
    except OSError as err:
        sys.stderr.write(f'fork #2 failed: {err}\n')
        sys.exit(1)

    # Create log directory if it doesn't exist
    log_dir = os.path.join(app_dir, 'logs')
    if not os.path.exists(log_dir):
        os.makedirs(log_dir)

    # Redirect standard file descriptors
    sys.stdout.flush()
    sys.stderr.flush()
    with open('/dev/null', 'r') as f:
        os.dup2(f.fileno(), sys.stdin.fileno())
    with open(os.path.join(log_dir, 'ocr_service.log'), 'a') as f:
        os.dup2(f.fileno(), sys.stdout.fileno())
        os.dup2(f.fileno(), sys.stderr.fileno())

    # Write pidfile
    pid = str(os.getpid())
    
    # Try to use system pid directory if it exists and is writable
    system_pid_dirs = ['/var/run', '/run']
    pid_dir = app_dir  # Default to app directory
    
    for dir in system_pid_dirs:
        if os.path.exists(dir) and os.access(dir, os.W_OK):
            pid_dir = dir
            break
            
    pid_file = os.path.join(pid_dir, 'ocr-service.pid')
    try:
        with open(pid_file, 'w+') as f:
            f.write(pid + '\n')
        print(f"PID file created at: {pid_file}")
    except Exception as e:
        print(f"Failed to create PID file at {pid_file}: {e}")
        # Try in app directory as fallback
        pid_file = os.path.join(app_dir, 'ocr-service.pid')
        try:
            with open(pid_file, 'w+') as f:
                f.write(pid + '\n')
            print(f"PID file created at fallback location: {pid_file}")
        except Exception as e:
            print(f"Failed to create PID file at fallback location: {e}")
    
    def cleanup_pid():
        if os.path.exists(pid_file):
            try:
                os.remove(pid_file)
                logger.info(f"PID file removed: {pid_file}")
            except Exception as e:
                logger.error(f"Error removing PID file {pid_file}: {e}")
                
    atexit.register(cleanup_pid)

def start_web_service(port):
    app.run(host='0.0.0.0', port=port, debug=False)

def get_ip_address():
    try:
        hostname = socket.gethostname()
        ip_address = socket.gethostbyname(hostname)
        return ip_address
    except:
        return "localhost"

def main():
    parser = argparse.ArgumentParser(description='OCR Processing System')
    parser.add_argument('--port', type=int, default=55000, help='Web service port (default: 55000)')
    parser.add_argument('--daemon', action='store_true', help='Run as a daemon service')
    
    args = parser.parse_args()

    # Get the directory of the executable
    if getattr(sys, 'frozen', False):
        # Running as packaged executable
        app_dir = os.path.dirname(os.path.abspath(sys.executable))
        # Add the PyInstaller bundle directory to sys.path
        bundle_dir = getattr(sys, '_MEIPASS', app_dir)
        sys.path.insert(0, bundle_dir)
        os.environ['PATH'] = bundle_dir + os.pathsep + os.environ.get('PATH', '')
    else:
        # Running as script
        app_dir = os.path.dirname(os.path.abspath(__file__))

    # Run as daemon if requested
    if args.daemon:
        try:
            setup_logging()  # Set up logging first
            daemonize()  # Then daemonize
            logger.info("Starting OCR service in daemon mode")
        except Exception as e:
            print(f"Failed to start daemon: {e}")
            return
    
    # Ensure database tables exist
    try:
        ensure_tables_exist()
    except Exception as e:
        logger.error(f"Failed to initialize database: {e}")
        return
    
    # Start web service in a separate thread
    web_thread = threading.Thread(target=start_web_service, args=(args.port,))
    web_thread.daemon = True
    web_thread.start()
    
    # Initialize scheduler thread as None (don't start automatically)
    global scheduler_thread
    scheduler_thread = None
    set_scheduler_status(False)
    
    # Get the machine's IP address
    ip_address = get_ip_address()
    
    if not args.daemon:
        print(f"OCR Processing System started at:")
        print(f"  Local:     http://localhost:{args.port}")
        print(f"  Network:   http://{ip_address}:{args.port}")
        print("\nOCR service is stopped. Start it from the web interface.")
    else:
        logger.info(f"OCR Processing System started at http://{ip_address}:{args.port}")
        logger.info("OCR service is stopped. Start it from the web interface.")

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        if not args.daemon:
            print("\nShutting down...")
        logger.info("Shutting down OCR service")

if __name__ == "__main__":
    main() 