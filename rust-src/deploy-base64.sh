#!/bin/bash

# Base64 deployment script for SynPhoto Helper
# Uses base64 encoding for reliable transfer to Synology NAS

set -e  # Exit on error

# Configuration
BINARY_PATH="./target/x86_64-unknown-linux-gnu/release/synphoto_helper"
REMOTE_HOST="${NAS_HOST:-192.168.3.178}"
REMOTE_PORT="${NAS_PORT:-11122}"
REMOTE_USER="${NAS_USER:-abc}"
REMOTE_PASSWORD="${NAS_PASSWORD:-Syn123456}"
REMOTE_PATH="${NAS_PATH:-/volume1/photo}"
REMOTE_BINARY_NAME="synphoto_helper"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

echo -e "${GREEN}=== SynPhoto Helper Deployment (Base64 Method) ===${NC}"
echo ""

# Check if binary exists
if [ ! -f "$BINARY_PATH" ]; then
    echo -e "${RED}Error: Binary not found at $BINARY_PATH${NC}"
    echo -e "${YELLOW}Please run 'cargo build --release --target x86_64-unknown-linux-gnu' first${NC}"
    exit 1
fi

# Get binary size
BINARY_SIZE=$(ls -lh "$BINARY_PATH" | awk '{print $5}')
echo -e "${GREEN}Found binary:${NC} $BINARY_PATH (${BINARY_SIZE})"
echo -e "${BLUE}Note: Binary includes embedded swtdetect for text detection${NC}"

# Check if sshpass is installed
if ! command -v sshpass &> /dev/null; then
    echo -e "${YELLOW}sshpass is not installed. Installing...${NC}"
    sudo apt-get update && sudo apt-get install -y sshpass
fi

echo ""
echo -e "${YELLOW}Target:${NC} ${REMOTE_USER}@${REMOTE_HOST}:${REMOTE_PORT}"
echo -e "${YELLOW}Destination:${NC} ${REMOTE_PATH}/${REMOTE_BINARY_NAME}"
echo ""

# Method: Base64 encode locally, transfer as text, decode remotely
echo -e "${BLUE}Encoding binary with base64...${NC}"
ENCODED_FILE="/tmp/synphoto_helper.b64"
base64 "$BINARY_PATH" > "$ENCODED_FILE"
ENCODED_SIZE=$(ls -lh "$ENCODED_FILE" | awk '{print $5}')
echo -e "${GREEN}Encoded size: ${ENCODED_SIZE}${NC}"

echo -e "${BLUE}Transferring encoded binary...${NC}"
# Transfer the base64 encoded file and decode it on the remote
cat "$ENCODED_FILE" | sshpass -p "$REMOTE_PASSWORD" ssh -p $REMOTE_PORT \
    -o StrictHostKeyChecking=no \
    -o UserKnownHostsFile=/dev/null \
    -o LogLevel=ERROR \
    "${REMOTE_USER}@${REMOTE_HOST}" \
    "base64 -d > ${REMOTE_PATH}/${REMOTE_BINARY_NAME}"

UPLOAD_RESULT=$?

# Clean up temporary file
rm -f "$ENCODED_FILE"

if [ $UPLOAD_RESULT -eq 0 ]; then
    echo -e "${GREEN}✓ Binary uploaded and decoded successfully!${NC}"
    echo ""
    
    # Make the binary executable on remote
    echo -e "${BLUE}Setting execute permissions...${NC}"
    sshpass -p "$REMOTE_PASSWORD" ssh -p $REMOTE_PORT \
        -o StrictHostKeyChecking=no \
        -o UserKnownHostsFile=/dev/null \
        -o LogLevel=ERROR \
        "${REMOTE_USER}@${REMOTE_HOST}" \
        "chmod +x ${REMOTE_PATH}/${REMOTE_BINARY_NAME}"
    
    echo -e "${GREEN}✓ Permissions set!${NC}"
    echo ""
    
    # Verify the binary on remote
    echo -e "${BLUE}Verifying remote binary...${NC}"
    REMOTE_SIZE=$(sshpass -p "$REMOTE_PASSWORD" ssh -p $REMOTE_PORT \
        -o StrictHostKeyChecking=no \
        -o UserKnownHostsFile=/dev/null \
        -o LogLevel=ERROR \
        "${REMOTE_USER}@${REMOTE_HOST}" \
        "ls -lh ${REMOTE_PATH}/${REMOTE_BINARY_NAME} | awk '{print \$5}'")
    
    echo -e "${GREEN}Remote binary size: ${REMOTE_SIZE}${NC}"
    
    # Show binary info
    sshpass -p "$REMOTE_PASSWORD" ssh -p $REMOTE_PORT \
        -o StrictHostKeyChecking=no \
        -o UserKnownHostsFile=/dev/null \
        -o LogLevel=ERROR \
        "${REMOTE_USER}@${REMOTE_HOST}" \
        "ls -la ${REMOTE_PATH}/${REMOTE_BINARY_NAME}"
    
    echo ""
    echo -e "${GREEN}=== Deployment Complete ===${NC}"
    echo ""
    echo -e "${YELLOW}To run the application:${NC}"
    echo "  ssh -p $REMOTE_PORT ${REMOTE_USER}@${REMOTE_HOST}"
    echo "  cd ${REMOTE_PATH}"
    echo "  ./${REMOTE_BINARY_NAME} --help"
    echo ""
    echo -e "${YELLOW}To run in background:${NC}"
    echo "  nohup ./${REMOTE_BINARY_NAME} > ${REMOTE_BINARY_NAME}.log 2>&1 &"
else
    echo -e "${RED}✗ Upload failed!${NC}"
    echo -e "${YELLOW}Error code: $UPLOAD_RESULT${NC}"
    exit 1
fi