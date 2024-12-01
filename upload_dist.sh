#!/bin/bash

# Enable debug mode
set -x

rm -rf build dist
pyinstaller file_monitor.spec

# Default values
HOST="192.168.3.62"
USER="testdev"
PASSWORD="Aa123456"
PORT=22

echo "Starting upload script..."

# Parse command line arguments
while [[ $# -gt 0 ]]; do
    case $1 in
        --host)
            HOST="$2"
            echo "Host set to: $HOST"
            shift 2
            ;;
        --user)
            USER="$2"
            echo "User set to: $USER"
            shift 2
            ;;
        --password)
            PASSWORD="$2"
            echo "Password received"
            shift 2
            ;;
        --port)
            PORT="$2"
            echo "Port set to: $PORT"
            shift 2
            ;;
        *)
            echo "Unknown parameter: $1"
            exit 1
            ;;
    esac
done

# Check required parameters
if [ -z "$HOST" ] || [ -z "$USER" ]; then
    echo "Error: Missing required parameters"
    echo "Usage: $0 --host <hostname> --user <username> [--port <port>]"
    exit 1
fi

# Check if file exists
echo "Checking for file_monitor in dist directory..."
if [ ! -f "dist/file_monitor" ]; then
    echo "Error: dist/file_monitor not found"
    echo "Current directory: $(pwd)"
    echo "Contents of dist directory:"
    ls -la dist/
    exit 1 
fi

echo "File found. Size: $(ls -lh dist/file_monitor | awk '{print $5}')"

echo "Starting SCP transfer..."

# Execute scp command
sshpass -p Aa123456 scp -P "$PORT" dist/file_monitor "$USER@$HOST:/home/"
sshpass -p Syn080322 scp -P 11122 dist/file_monitor muyouming@192.168.3.10:/home/

RESULT=$?
if [ $RESULT -eq 0 ]; then
    echo "Upload completed successfully"
    echo "Setting executable permissions..."
    # Set executable permissions using ssh
    sshpass -p Aa123456 ssh -p "$PORT" "$USER@$HOST" "chmod 755 /var/services/homes/$USER/file_monitor"
    sshpass -p Syn080322 ssh -p 11122 muyouming@192.168.3.10 "chmod 755 /var/services/homes/muyouming/file_monitor"

    echo "Exit code: $RESULT"
else
    echo "Upload failed"
    echo "Exit code: $RESULT"
fi

# Disable debug mode
set +x
 