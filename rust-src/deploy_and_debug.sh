#!/bin/bash

# Deploy and run in debug mode on Synology NAS

set -e

# Configuration
REMOTE_HOST="192.168.3.178"
REMOTE_PORT="11122"
REMOTE_USER="abc"
REMOTE_PASSWORD="${NAS_PASSWORD:-Syn123456}"
REMOTE_PATH="/volume1/photo"

# Colors
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

echo -e "${GREEN}=== Deploy and Debug SynPhoto Helper ===${NC}"
echo ""

# Deploy first
echo -e "${BLUE}Deploying latest build...${NC}"
NAS_PASSWORD="$REMOTE_PASSWORD" ./deploy-base64.sh

echo ""
echo -e "${YELLOW}Starting app in debug mode on NAS...${NC}"

# Stop existing instance
sshpass -p "$REMOTE_PASSWORD" ssh -p $REMOTE_PORT \
    -o StrictHostKeyChecking=no \
    -o UserKnownHostsFile=/dev/null \
    -o LogLevel=ERROR \
    "${REMOTE_USER}@${REMOTE_HOST}" \
    "pkill -f synphoto_helper || true"

sleep 2

# Start in debug mode
sshpass -p "$REMOTE_PASSWORD" ssh -p $REMOTE_PORT \
    -o StrictHostKeyChecking=no \
    -o UserKnownHostsFile=/dev/null \
    -o LogLevel=ERROR \
    "${REMOTE_USER}@${REMOTE_HOST}" \
    "cd ${REMOTE_PATH} && RUST_LOG=debug nohup ./synphoto_helper > synphoto_debug.log 2>&1 &"

echo -e "${GREEN}✓ App started in debug mode${NC}"
echo ""
echo -e "${BLUE}Tailing debug logs (Ctrl+C to stop)...${NC}"
echo ""

# Tail the logs
sshpass -p "$REMOTE_PASSWORD" ssh -p $REMOTE_PORT \
    -o StrictHostKeyChecking=no \
    -o UserKnownHostsFile=/dev/null \
    -o LogLevel=ERROR \
    "${REMOTE_USER}@${REMOTE_HOST}" \
    "tail -f ${REMOTE_PATH}/synphoto_debug.log"