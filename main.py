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

def start_web_service(port):
    app.run(host='0.0.0.0', port=port, debug=False)

def get_ip_address():
    try:
        hostname = socket.gethostname()
        ip_address = socket.gethostbyname(hostname)
        return ip_address
    except:
        return "localhost"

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

    # Decouple from parent environment
    os.chdir('/')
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

    # Redirect standard file descriptors
    sys.stdout.flush()
    sys.stderr.flush()
    with open('/dev/null', 'r') as f:
        os.dup2(f.fileno(), sys.stdin.fileno())
    with open('ocr_service.log', 'a') as f:
        os.dup2(f.fileno(), sys.stdout.fileno())
        os.dup2(f.fileno(), sys.stderr.fileno())

    # Write pidfile
    pid = str(os.getpid())
    with open('/tmp/ocr-service.pid', 'w+') as f:
        f.write(pid + '\n')
    atexit.register(lambda: os.remove('/tmp/ocr-service.pid') if os.path.exists('/tmp/ocr-service.pid') else None)

def setup_logging():
    """Setup logging configuration"""
    logging.basicConfig(
        filename='ocr_service.log',
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )

def main():
    parser = argparse.ArgumentParser(description='OCR Processing System')
    parser.add_argument('--port', type=int, default=55000, help='Web service port (default: 55000)')
    parser.add_argument('--daemon', action='store_true', help='Run as a daemon service')
    
    args = parser.parse_args()

    # Run as daemon if requested
    if args.daemon:
        daemonize()
        setup_logging()
        logging.info("Starting OCR service in daemon mode")
    
    # Ensure database tables exist
    try:
        ensure_tables_exist()
    except Exception as e:
        print(f"Failed to initialize database: {e}")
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
        logging.info(f"OCR Processing System started at http://{ip_address}:{args.port}")
        logging.info("OCR service is stopped. Start it from the web interface.")
    
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        if not args.daemon:
            print("\nShutting down...")
        logging.info("Shutting down OCR service")

if __name__ == "__main__":
    main() 