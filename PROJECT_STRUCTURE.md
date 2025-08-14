# SYNPhotoHelper Project Structure

## Overview
SYNPhotoHelper is a Rust-based OCR application designed for Synology Photos. It automatically detects and extracts text from images using configurable OCR services.

## Directory Structure

```
SYNPhotoHelper/
├── rust-src/                    # Main Rust application source
│   ├── src/
│   │   ├── main.rs             # Application entry point and web server
│   │   └── ocr.rs              # OCR service implementation
│   ├── Cargo.toml              # Rust dependencies
│   ├── Cargo.lock              # Dependency lock file
│   ├── CLAUDE.md               # Development notes and requirements
│   ├── deploy-base64.sh       # Deployment script (base64 encoding)
│   ├── deploy-secure.sh       # Secure deployment script
│   ├── deploy_and_debug.sh    # Deploy with debug logging
│   └── target/                 # Build output directory
│       └── x86_64-unknown-linux-gnu/
│           └── release/       # Release binary
│               └── synphoto_helper
│
├── archive_python/             # Archived Python implementation
│   ├── db_operations.py       # Database operations (archived)
│   ├── main.py                # Python main (archived)
│   ├── ocr_services.py        # OCR services (archived)
│   ├── scheduler.py           # Scheduler (archived)
│   └── web_service.py         # Web service (archived)
│
├── docs/                       # Documentation
│   ├── ARCHITECTURE_REVIEW.md # Architecture documentation
│   ├── OCR_SERVICE_API_DOCUMENTATION.md
│   └── RUST_MIGRATION_SUCCESS.md
│
├── .git/                       # Git repository
├── .gitignore                  # Git ignore rules
├── .env                        # Environment variables
├── README.md                   # Project readme
└── cleanup.sh                  # Cleanup script

## Key Components

### Rust Application (`rust-src/`)
- **main.rs**: Web server, database operations, and scheduler management
- **ocr.rs**: OCR service integration (Local OCR server and OCR.space)
- **Text Detection**: Configurable text detection API integration
- **Web Interface**: Settings management and monitoring at port 55000

### Features
1. **Multi-language OCR support** (14 languages including CJK)
2. **Text Detection**: Pre-filters images containing text
3. **Web-based Configuration**: 
   - OCR service selection (Local/OCR.space)
   - Text detection URL configuration
   - Language selection
   - Scheduler control
4. **Database Integration**: PostgreSQL with automatic schema management
5. **Background Processing**: Automatic batch processing of images

### Deployment
- Target: Synology NAS (x86_64-unknown-linux-gnu)
- Database: PostgreSQL (Synology Photos database)
- Port: 55000 (Web interface)

## Configuration

### Environment Variables (.env)
- `DATABASE_URL`: PostgreSQL connection string
- `RUST_LOG`: Logging level (debug/info/warn/error)
- `DISABLE_TEXT_DETECTION`: Disable text detection when set

### OCR Services
1. **Local OCR Server**: http://localhost:8000
2. **OCR.space**: Cloud-based OCR with API key
3. **Text Detection**: http://192.168.3.200:8080 (configurable)

## Build & Deploy

```bash
# Build for Synology NAS
cd rust-src
cargo build --release --target x86_64-unknown-linux-gnu

# Deploy to NAS
./deploy-base64.sh

# Deploy with debug logging
./deploy_and_debug.sh
```

## Access Points
- Web Interface: http://<nas-ip>:55000
- OCR Settings: http://<nas-ip>:55000/ocr_settings
- Metadata View: http://<nas-ip>:55000/metadata