# SYNPhotoHelper Project Notes

## Build Requirements

### Compilation Target
- **IMPORTANT**: Always compile to `x86_64-unknown-linux-gnu` target, NOT `x86_64-unknown-linux-musl`
- Use: `cargo build --release --target x86_64-unknown-linux-gnu`
- This avoids OpenSSL linking issues with musl target

## Text Processing Requirements

### UTF-8 Handling
- **IMPORTANT**: All text processing must be UTF-8 aware
- When truncating strings for display, use character-based operations, not byte-based
- **Correct**: `text.chars().take(100).collect::<String>()`
- **Incorrect**: `&text[..100]` (will panic on multi-byte character boundaries)
- This is critical for handling international text (Chinese, Japanese, Korean, emoji, etc.)

## Project Overview
- Rust-based OCR application for Synology Photos
- Web interface for OCR settings and processing
- Integrates with local OCR service at http://localhost:8000

## Key Features
- Multi-language OCR support (14 languages including CJK)
- Background scheduler for batch processing
- Web-based settings management
- PostgreSQL database integration
- Proper UTF-8 text handling for international languages