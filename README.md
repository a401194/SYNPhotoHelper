# SYNPhotoHelper

A high-performance OCR application for Synology Photos, built with Rust for superior memory safety and performance.

## Features

- 🔍 **Automatic Text Detection**: Pre-filters images containing text before OCR processing
- 🌍 **Multi-language Support**: Supports 14 languages including Chinese, Japanese, Korean
- 🚀 **High Performance**: Built with Rust for optimal performance and memory safety
- 🎯 **Multiple OCR Services**: Local OCR server or OCR.space cloud service
- 🖥️ **Web Interface**: Easy configuration and monitoring through web UI
- 📊 **Database Integration**: Direct integration with Synology Photos PostgreSQL database
- ⚡ **Background Processing**: Automatic batch processing with configurable workers

## Quick Start

### Prerequisites
- Synology NAS with Photos package installed
- PostgreSQL database access
- Rust toolchain (for building)

### Installation

1. Clone the repository:
```bash
git clone https://github.com/yourusername/SYNPhotoHelper.git
cd SYNPhotoHelper
```

2. Build the application:
```bash
cd rust-src
cargo build --release --target x86_64-unknown-linux-gnu
```

3. Deploy to Synology NAS:
```bash
NAS_PASSWORD='your_password' ./deploy-base64.sh
```

4. Access the web interface:
```
http://your-nas-ip:55000
```

## Configuration

### Web Interface
Navigate to `http://your-nas-ip:55000/ocr_settings` to configure:
- OCR service (Local or OCR.space)
- Text detection service URL
- Languages for OCR
- Processing parameters

### Environment Variables
Create a `.env` file in the rust-src directory:
```bash
DATABASE_URL=postgresql://user:pass@localhost/synphoto
RUST_LOG=info
```

## OCR Services

### Local OCR Server
- Default endpoint: `http://localhost:8000`
- Supports Tesseract-based OCR
- See [OCR Service Documentation](docs/OCR_SERVICE_API_DOCUMENTATION.md)

### OCR.space
- Cloud-based OCR service
- Requires API key (get from [ocr.space](https://ocr.space))
- Supports OCR Engine 1 and 2

### Text Detection Service
- Configurable URL (default: `http://192.168.3.200:8080`)
- Uses Stroke Width Transform (SWT) for text detection
- Filters images without text to save OCR processing

## Project Structure

See [PROJECT_STRUCTURE.md](PROJECT_STRUCTURE.md) for detailed project organization.

## Development

### Building
```bash
cd rust-src
cargo build --release --target x86_64-unknown-linux-gnu
```

### Running with Debug Logging
```bash
RUST_LOG=debug ./synphoto_helper
```

### Deployment Scripts
- `deploy-base64.sh`: Standard deployment with base64 encoding
- `deploy-secure.sh`: Secure deployment with environment variables
- `deploy_and_debug.sh`: Deploy and run with debug logging

## API Endpoints

- `/` - Main dashboard
- `/ocr_settings` - OCR configuration page
- `/metadata` - View processed images and OCR results
- `/api/toggle_scheduler` - Start/stop OCR scheduler
- `/api/reset_ocr` - Reset OCR processing status
- `/api/update_settings` - Update OCR settings

## Database Schema

The application automatically manages its database schema:
- `ocr_progress`: Tracks OCR processing status
- `ocr_settings`: Stores configuration
- `metadata`: Synology Photos metadata (OCR text stored here)

## Troubleshooting

### Enable Debug Logging
```bash
RUST_LOG=debug ./synphoto_helper
```

### Check Logs on NAS
```bash
ssh user@nas-ip
tail -f /volume1/photo/synphoto_debug.log
```

### Reset OCR Processing
Use the web interface "Reset OCR Progress" button or:
```bash
curl -X POST http://nas-ip:55000/api/reset_ocr
```

## License

MIT License - See LICENSE file for details

## Contributing

Contributions are welcome! Please feel free to submit a Pull Request.

## Documentation

- [Architecture Overview](docs/ARCHITECTURE_REVIEW.md)
- [OCR Service API](docs/OCR_SERVICE_API_DOCUMENTATION.md)
- [Rust Migration](docs/RUST_MIGRATION_SUCCESS.md)