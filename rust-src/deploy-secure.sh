#!/bin/bash

# Secure deployment script for SynPhoto Helper
# Uses environment variables for sensitive information
# 
# Usage:
#   export NAS_PASSWORD='your_password'
#   ./deploy-secure.sh
#
# Or in one line:
#   NAS_PASSWORD='your_password' ./deploy-secure.sh

set -e  # Exit on error

# Configuration
BINARY_PATH="./target/x86_64-unknown-linux-gnu/release/synphoto_helper"
REMOTE_HOST="${NAS_HOST:-192.168.3.178}"
REMOTE_PORT="${NAS_PORT:-11122}"
REMOTE_USER="${NAS_USER:-abc}"
REMOTE_PATH="${NAS_PATH:-/volume1/photo}"
REMOTE_BINARY_NAME="synphoto_helper"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

echo -e "${GREEN}=== SynPhoto Helper Deployment Script (Secure) ===${NC}"
echo ""

# Check if password is provided
if [ -z "$NAS_PASSWORD" ]; then
    echo -e "${RED}Error: NAS_PASSWORD environment variable not set${NC}"
    echo -e "${YELLOW}Usage: NAS_PASSWORD='your_password' $0${NC}"
    echo ""
    echo -e "${BLUE}You can also set other variables:${NC}"
    echo "  NAS_HOST (default: 192.168.3.178)"
    echo "  NAS_PORT (default: 11122)"
    echo "  NAS_USER (default: abc)"
    echo "  NAS_PATH (default: /volume1/photo)"
    exit 1
fi

# Check if binary exists
if [ ! -f "$BINARY_PATH" ]; then
    echo -e "${RED}Error: Binary not found at $BINARY_PATH${NC}"
    echo -e "${YELLOW}Please run 'cargo build --release --target x86_64-unknown-linux-gnu' first${NC}"
    exit 1
fi

# Get binary size
BINARY_SIZE=$(ls -lh "$BINARY_PATH" | awk '{print $5}')
echo -e "${GREEN}Found binary:${NC} $BINARY_PATH (${BINARY_SIZE})"

# Check if sshpass is installed
if ! command -v sshpass &> /dev/null; then
    echo -e "${YELLOW}sshpass is not installed. Installing...${NC}"
    sudo apt-get update && sudo apt-get install -y sshpass
fi

echo ""
echo -e "${YELLOW}Target:${NC} ${REMOTE_USER}@${REMOTE_HOST}:${REMOTE_PORT}"
echo -e "${YELLOW}Destination:${NC} ${REMOTE_PATH}/${REMOTE_BINARY_NAME}"
echo ""

# Create a function to run SSH commands
run_ssh_command() {
    sshpass -p "$NAS_PASSWORD" ssh -p $REMOTE_PORT \
        -o StrictHostKeyChecking=no \
        -o UserKnownHostsFile=/dev/null \
        -o LogLevel=ERROR \
        "${REMOTE_USER}@${REMOTE_HOST}" \
        "$@"
}

# Upload the binary using different methods
echo -e "${BLUE}Uploading binary...${NC}"

# First, try using cat over SSH (more reliable for Synology)
echo -e "${YELLOW}Using SSH cat method for upload...${NC}"
cat "$BINARY_PATH" | sshpass -p "$NAS_PASSWORD" ssh -p $REMOTE_PORT \
    -o StrictHostKeyChecking=no \
    -o UserKnownHostsFile=/dev/null \
    -o LogLevel=ERROR \
    "${REMOTE_USER}@${REMOTE_HOST}" \
    "cat > ${REMOTE_PATH}/${REMOTE_BINARY_NAME}"

# Check if upload succeeded
UPLOAD_RESULT=$?

# If cat method failed, try rsync
if [ $UPLOAD_RESULT -ne 0 ]; then
    echo -e "${YELLOW}SSH cat method failed, trying rsync...${NC}"
    if command -v rsync &> /dev/null; then
        sshpass -p "$NAS_PASSWORD" rsync -avz --progress \
            -e "ssh -p $REMOTE_PORT -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR" \
            "$BINARY_PATH" \
            "${REMOTE_USER}@${REMOTE_HOST}:${REMOTE_PATH}/${REMOTE_BINARY_NAME}"
        UPLOAD_RESULT=$?
    else
        echo -e "${YELLOW}rsync not available, trying alternative SCP...${NC}"
        # Try with -O flag (uses legacy SCP protocol)
        sshpass -p "$NAS_PASSWORD" scp -O -P $REMOTE_PORT \
            -o StrictHostKeyChecking=no \
            -o UserKnownHostsFile=/dev/null \
            -o LogLevel=ERROR \
            "$BINARY_PATH" \
            "${REMOTE_USER}@${REMOTE_HOST}:${REMOTE_PATH}/${REMOTE_BINARY_NAME}"
        UPLOAD_RESULT=$?
    fi
fi

if [ $UPLOAD_RESULT -eq 0 ]; then
    echo -e "${GREEN}✓ Binary uploaded successfully!${NC}"
    
    # Make the binary executable
    echo -e "${BLUE}Setting execute permissions...${NC}"
    run_ssh_command "chmod +x ${REMOTE_PATH}/${REMOTE_BINARY_NAME}"
    echo -e "${GREEN}✓ Permissions set!${NC}"
    
    # Check if there's an existing process and offer to restart
    echo ""
    echo -e "${BLUE}Checking for running processes...${NC}"
    RUNNING_PID=$(run_ssh_command "pgrep -f ${REMOTE_BINARY_NAME} || true")
    
    if [ -n "$RUNNING_PID" ]; then
        echo -e "${YELLOW}Found running process (PID: $RUNNING_PID)${NC}"
        read -p "Do you want to restart the service? (y/N): " -n 1 -r
        echo
        if [[ $REPLY =~ ^[Yy]$ ]]; then
            echo -e "${BLUE}Stopping existing process...${NC}"
            run_ssh_command "pkill -f ${REMOTE_BINARY_NAME} || true"
            sleep 2
            echo -e "${BLUE}Starting new process...${NC}"
            run_ssh_command "cd ${REMOTE_PATH} && nohup ./${REMOTE_BINARY_NAME} > ${REMOTE_BINARY_NAME}.log 2>&1 &"
            echo -e "${GREEN}✓ Service restarted!${NC}"
        fi
    else
        echo -e "${GREEN}No running process found${NC}"
        read -p "Do you want to start the service? (y/N): " -n 1 -r
        echo
        if [[ $REPLY =~ ^[Yy]$ ]]; then
            echo -e "${BLUE}Starting service...${NC}"
            run_ssh_command "cd ${REMOTE_PATH} && nohup ./${REMOTE_BINARY_NAME} > ${REMOTE_BINARY_NAME}.log 2>&1 &"
            echo -e "${GREEN}✓ Service started!${NC}"
        fi
    fi
    
    # Show deployment info
    echo ""
    echo -e "${GREEN}=== Deployment Complete ===${NC}"
    echo ""
    echo -e "${BLUE}Binary location:${NC} ${REMOTE_PATH}/${REMOTE_BINARY_NAME}"
    echo -e "${BLUE}Log file:${NC} ${REMOTE_PATH}/${REMOTE_BINARY_NAME}.log"
    echo ""
    echo -e "${YELLOW}Useful commands:${NC}"
    echo "  View logs:     ssh -p $REMOTE_PORT ${REMOTE_USER}@${REMOTE_HOST} 'tail -f ${REMOTE_PATH}/${REMOTE_BINARY_NAME}.log'"
    echo "  Check status:  ssh -p $REMOTE_PORT ${REMOTE_USER}@${REMOTE_HOST} 'pgrep -fl ${REMOTE_BINARY_NAME}'"
    echo "  Stop service:  ssh -p $REMOTE_PORT ${REMOTE_USER}@${REMOTE_HOST} 'pkill -f ${REMOTE_BINARY_NAME}'"
    echo "  Start service: ssh -p $REMOTE_PORT ${REMOTE_USER}@${REMOTE_HOST} 'cd ${REMOTE_PATH} && nohup ./${REMOTE_BINARY_NAME} > ${REMOTE_BINARY_NAME}.log 2>&1 &'"
else
    echo -e "${RED}✗ Upload failed!${NC}"
    exit 1
fi