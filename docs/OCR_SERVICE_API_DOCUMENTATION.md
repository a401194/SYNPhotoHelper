# OCR Service API Documentation

## Table of Contents
- [Overview](#overview)
- [Architecture](#architecture)
- [API Reference](#api-reference)
- [Error Handling](#error-handling)
- [Performance Characteristics](#performance-characteristics)
- [Security Considerations](#security-considerations)
- [Integration Guide](#integration-guide)

## Overview

### Service Description
The OCR Service is a high-performance, stateless optical character recognition system built on FastAPI and Tesseract OCR. It provides RESTful endpoints for text extraction from images with support for multiple languages and automatic language model management.

### Key Features
- **Stateless Architecture**: No session state, perfect for horizontal scaling
- **Auto-scaling Ready**: Designed for container orchestration platforms
- **Language Agnostic**: Supports 20+ languages with automatic model downloads
- **Performance Optimized**: Image preprocessing, parallel processing, and efficient resource management
- **RESTful API**: Standard HTTP/JSON interface for easy integration
- **Batch Processing**: Process multiple images in a single request
- **Real-time Health Monitoring**: Built-in health checks and metrics

### Technology Stack
- **Framework**: FastAPI (Python 3.11)
- **OCR Engine**: Tesseract 5.x
- **Image Processing**: OpenCV, Pillow
- **Async Support**: asyncio, httpx
- **Container**: Docker with multi-stage builds

## Architecture

### System Design
```
┌─────────────────────────────────────────────────────────┐
│                     Client Applications                  │
└─────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────┐
│                    Load Balancer                         │
└─────────────────────────────────────────────────────────┘
                              │
                ┌─────────────┴─────────────┐
                ▼                           ▼
┌──────────────────────┐     ┌──────────────────────┐
│   OCR Service (1)    │     │   OCR Service (N)    │
│                      │     │                      │
│  ┌────────────────┐  │     │  ┌────────────────┐  │
│  │  FastAPI App   │  │     │  │  FastAPI App   │  │
│  └────────────────┘  │     │  └────────────────┘  │
│  ┌────────────────┐  │     │  ┌────────────────┐  │
│  │  OCR Engine    │  │     │  │  OCR Engine    │  │
│  └────────────────┘  │     │  └────────────────┘  │
│  ┌────────────────┐  │     │  ┌────────────────┐  │
│  │ Language Models│  │     │  │ Language Models│  │
│  └────────────────┘  │     │  └────────────────┘  │
└──────────────────────┘     └──────────────────────┘
```

### Request Flow
1. Client sends image with language preferences
2. API validates request and file format
3. Language manager ensures required models are available
4. Image preprocessing pipeline enhances quality
5. Tesseract performs OCR with specified parameters
6. Results are formatted and returned as JSON

### Components

#### Language Manager
- Manages Tesseract language models
- Automatic download from GitHub repository
- Caching and version management
- Concurrent download support

#### OCR Service
- Image preprocessing pipeline
- Tesseract integration
- Thread pool for parallel processing
- Confidence scoring

#### API Layer
- Request validation
- Response formatting
- Error handling
- Metrics collection

## API Reference

### Base URL
```
http://localhost:8000
```

### Authentication
No authentication required (stateless service). Implement authentication at the API gateway level.

### Endpoints

#### 1. Health Check
Check service status and installed languages.

**Endpoint:** `GET /`

**Response:**
```json
{
  "status": "healthy",
  "installed_languages": ["eng", "chi_sim", "jpn"],
  "available_languages": {
    "eng": "English",
    "chi_sim": "Chinese Simplified",
    "jpn": "Japanese",
    ...
  }
}
```

**Status Codes:**
- `200 OK`: Service is healthy
- `503 Service Unavailable`: Service is not ready

---

#### 2. Process Image (Single)
Extract text from a single image.

**Endpoint:** `POST /ocr`

**Content-Type:** `multipart/form-data`

**Parameters:**
| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| file | File | Yes | - | Image file (PNG, JPG, BMP, TIFF, WebP) |
| languages | String | No | "eng" | Comma-separated language codes |
| psm | Integer | No | 3 | Page segmentation mode (0-13) |
| oem | Integer | No | 3 | OCR engine mode (0-3) |

**Page Segmentation Modes (PSM):**
- `0`: Orientation and script detection only
- `1`: Automatic page segmentation with OSD
- `3`: Fully automatic page segmentation (default)
- `4`: Single column of text
- `5`: Single uniform block of vertically aligned text
- `6`: Single uniform block of text
- `7`: Single text line
- `8`: Single word
- `9`: Single word in a circle
- `10`: Single character
- `11`: Sparse text
- `12`: Sparse text with OSD
- `13`: Raw line

**OCR Engine Modes (OEM):**
- `0`: Legacy engine only
- `1`: Neural nets LSTM engine only
- `2`: Legacy + LSTM engines
- `3`: Default (best available)

**Request Example:**
```bash
curl -X POST "http://localhost:8000/ocr" \
  -F "file=@invoice.pdf" \
  -F "languages=eng,fra" \
  -F "psm=6" \
  -F "oem=3"
```

**Response:**
```json
{
  "success": true,
  "text": "Extracted text content...",
  "confidence": 92.5,
  "languages_used": ["eng", "fra"],
  "image_size": [1920, 1080],
  "boxes": [
    {
      "text": "Invoice",
      "x": 100,
      "y": 50,
      "width": 200,
      "height": 40,
      "confidence": 95.2
    }
  ],
  "processing_time": 1.234
}
```

**Status Codes:**
- `200 OK`: Successful processing
- `400 Bad Request`: Invalid file format or parameters
- `413 Payload Too Large`: File exceeds size limit
- `500 Internal Server Error`: Processing error

---

#### 3. Batch Processing
Process multiple images in a single request.

**Endpoint:** `POST /ocr/batch`

**Content-Type:** `multipart/form-data`

**Parameters:**
| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| files | File[] | Yes | - | Multiple image files |
| languages | String | No | "eng" | Comma-separated language codes |
| psm | Integer | No | 3 | Page segmentation mode |
| oem | Integer | No | 3 | OCR engine mode |

**Request Example:**
```bash
curl -X POST "http://localhost:8000/ocr/batch" \
  -F "files=@page1.png" \
  -F "files=@page2.png" \
  -F "files=@page3.png" \
  -F "languages=eng,chi_sim"
```

**Response:**
```json
{
  "results": [
    {
      "filename": "page1.png",
      "success": true,
      "text": "Page 1 content...",
      "confidence": 93.2,
      "processing_time": 1.1
    },
    {
      "filename": "page2.png",
      "success": true,
      "text": "Page 2 content...",
      "confidence": 91.8,
      "processing_time": 0.9
    }
  ]
}
```

---

#### 4. List Languages
Get available and installed language models.

**Endpoint:** `GET /languages`

**Response:**
```json
{
  "installed": ["eng", "chi_sim", "jpn"],
  "available": {
    "eng": "English",
    "chi_sim": "Chinese Simplified",
    "chi_tra": "Chinese Traditional",
    "jpn": "Japanese",
    "kor": "Korean",
    "spa": "Spanish",
    "fra": "French",
    "deu": "German",
    "rus": "Russian",
    "ara": "Arabic",
    "hin": "Hindi",
    "por": "Portuguese",
    "ita": "Italian",
    "tur": "Turkish",
    "pol": "Polish",
    "ukr": "Ukrainian",
    "vie": "Vietnamese",
    "tha": "Thai",
    "nld": "Dutch",
    "heb": "Hebrew"
  }
}
```

---

#### 5. Install Languages
Download and install additional language models.

**Endpoint:** `POST /languages/install`

**Content-Type:** `application/json`

**Request Body:**
```json
{
  "languages": ["chi_sim", "jpn", "kor"]
}
```

**Response:**
```json
{
  "success": true,
  "installed": ["chi_sim", "jpn"],
  "failed": ["kor"],
  "message": "Installed 2 languages, 1 failed"
}
```

## Error Handling

### Error Response Format
```json
{
  "success": false,
  "error": "Error message description",
  "processing_time": 0.123
}
```

### Common Error Codes
| Code | Description | Resolution |
|------|-------------|------------|
| 400 | Invalid request parameters | Check file format and parameters |
| 413 | File too large | Reduce file size below limit |
| 422 | Validation error | Check request body format |
| 500 | Internal server error | Check server logs |
| 503 | Service unavailable | Wait and retry |

## Performance Characteristics

### Benchmarks
| Operation | Average Time | 95th Percentile | Max Throughput |
|-----------|--------------|-----------------|----------------|
| Single Image (1MP) | 0.8s | 1.2s | 75 req/min |
| Single Image (5MP) | 2.1s | 3.0s | 28 req/min |
| Batch (5 images) | 4.5s | 6.0s | 13 req/min |
| Language Download | 15s | 30s | - |

### Resource Usage
- **Memory**: ~500MB base + 100MB per language model
- **CPU**: 1 core minimum, 4 cores recommended
- **Disk**: 100MB base + 50-100MB per language model
- **Network**: Minimal except during language downloads

### Optimization Tips
1. **Pre-install frequently used languages** at container startup
2. **Use appropriate PSM** for your document type
3. **Batch similar images** together
4. **Scale horizontally** for higher throughput
5. **Use image preprocessing** for better accuracy

## Security Considerations

### Input Validation
- File size limits (default 50MB)
- File type validation
- Parameter range validation
- Content type verification

### Best Practices
1. **Run behind API gateway** for authentication
2. **Implement rate limiting** at gateway level
3. **Use network policies** in Kubernetes
4. **Mount language models** as read-only volumes
5. **Regular security updates** for base images

### Data Privacy
- **Stateless processing**: No data persistence
- **No logging of image content**: Only metadata logged
- **Immediate memory cleanup**: After processing
- **No external services**: Except language downloads

## Integration Guide

### Python Client
```python
import requests
import json

class OCRClient:
    def __init__(self, base_url="http://localhost:8000"):
        self.base_url = base_url
    
    def process_image(self, image_path, languages=["eng"]):
        with open(image_path, 'rb') as f:
            files = {'file': f}
            data = {'languages': ','.join(languages)}
            response = requests.post(
                f"{self.base_url}/ocr",
                files=files,
                data=data
            )
        return response.json()
    
    def batch_process(self, image_paths, languages=["eng"]):
        files = [
            ('files', open(path, 'rb')) 
            for path in image_paths
        ]
        data = {'languages': ','.join(languages)}
        response = requests.post(
            f"{self.base_url}/ocr/batch",
            files=files,
            data=data
        )
        for _, f in files:
            f.close()
        return response.json()

# Usage
client = OCRClient()
result = client.process_image("document.png", ["eng", "chi_sim"])
print(result["text"])
```

### Node.js Client
```javascript
const FormData = require('form-data');
const fs = require('fs');
const axios = require('axios');

class OCRClient {
    constructor(baseUrl = 'http://localhost:8000') {
        this.baseUrl = baseUrl;
    }
    
    async processImage(imagePath, languages = ['eng']) {
        const form = new FormData();
        form.append('file', fs.createReadStream(imagePath));
        form.append('languages', languages.join(','));
        
        const response = await axios.post(
            `${this.baseUrl}/ocr`,
            form,
            { headers: form.getHeaders() }
        );
        
        return response.data;
    }
    
    async batchProcess(imagePaths, languages = ['eng']) {
        const form = new FormData();
        imagePaths.forEach(path => {
            form.append('files', fs.createReadStream(path));
        });
        form.append('languages', languages.join(','));
        
        const response = await axios.post(
            `${this.baseUrl}/ocr/batch`,
            form,
            { headers: form.getHeaders() }
        );
        
        return response.data;
    }
}

// Usage
const client = new OCRClient();
const result = await client.processImage('document.png', ['eng', 'chi_sim']);
console.log(result.text);
```

### Go Client
```go
package main

import (
    "bytes"
    "fmt"
    "io"
    "mime/multipart"
    "net/http"
    "os"
)

type OCRClient struct {
    BaseURL string
}

func NewOCRClient(baseURL string) *OCRClient {
    return &OCRClient{BaseURL: baseURL}
}

func (c *OCRClient) ProcessImage(imagePath string, languages []string) ([]byte, error) {
    file, err := os.Open(imagePath)
    if err != nil {
        return nil, err
    }
    defer file.Close()
    
    body := &bytes.Buffer{}
    writer := multipart.NewWriter(body)
    
    part, err := writer.CreateFormFile("file", imagePath)
    if err != nil {
        return nil, err
    }
    io.Copy(part, file)
    
    writer.WriteField("languages", strings.Join(languages, ","))
    writer.Close()
    
    req, err := http.NewRequest("POST", c.BaseURL+"/ocr", body)
    if err != nil {
        return nil, err
    }
    req.Header.Set("Content-Type", writer.FormDataContentType())
    
    client := &http.Client{}
    resp, err := client.Do(req)
    if err != nil {
        return nil, err
    }
    defer resp.Body.Close()
    
    return io.ReadAll(resp.Body)
}
```

## Deployment Examples

### Docker Compose
```yaml
version: '3.8'

services:
  ocr-service:
    image: ocr-service:latest
    ports:
      - "8000:8000"
    environment:
      - WORKERS_COUNT=4
      - MAX_IMAGE_SIZE=104857600
    volumes:
      - tessdata:/usr/share/tesseract-ocr/5/tessdata
    deploy:
      replicas: 3
      resources:
        limits:
          cpus: '2'
          memory: 2G
        reservations:
          cpus: '1'
          memory: 1G

volumes:
  tessdata:
```

### Kubernetes
```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: ocr-service
spec:
  replicas: 3
  selector:
    matchLabels:
      app: ocr-service
  template:
    metadata:
      labels:
        app: ocr-service
    spec:
      containers:
      - name: ocr-service
        image: ocr-service:latest
        ports:
        - containerPort: 8000
        env:
        - name: WORKERS_COUNT
          value: "4"
        resources:
          requests:
            memory: "1Gi"
            cpu: "1"
          limits:
            memory: "2Gi"
            cpu: "2"
        livenessProbe:
          httpGet:
            path: /
            port: 8000
          initialDelaySeconds: 30
          periodSeconds: 10
---
apiVersion: v1
kind: Service
metadata:
  name: ocr-service
spec:
  selector:
    app: ocr-service
  ports:
  - port: 80
    targetPort: 8000
  type: LoadBalancer
```

## Monitoring

### Metrics Endpoints
The service exposes internal metrics that can be scraped:

- Request count
- Processing time histogram
- Error rate
- Language model cache hits/misses
- Queue depth

### Logging
Structured JSON logging with levels:
- INFO: Normal operations
- WARNING: Degraded performance
- ERROR: Failed operations
- DEBUG: Detailed debugging

### Health Checks
Implement health checks in your orchestration platform:
```yaml
healthcheck:
  test: ["CMD", "curl", "-f", "http://localhost:8000/"]
  interval: 30s
  timeout: 10s
  retries: 3
```

## Troubleshooting

### Common Issues

| Issue | Cause | Solution |
|-------|-------|----------|
| Slow processing | Large images | Resize images before OCR |
| Low accuracy | Poor image quality | Enable preprocessing |
| Language not found | Model not installed | Call `/languages/install` |
| Out of memory | Too many workers | Reduce WORKERS_COUNT |
| Connection refused | Service not running | Check container logs |

### Debug Mode
Enable debug logging:
```python
import logging
logging.basicConfig(level=logging.DEBUG)
```

## Version History

### v1.0.0 (Current)
- Initial release
- Multi-language support
- Batch processing
- Auto language downloads
- Docker support

## Support

For issues and feature requests, please refer to the GitHub repository or contact the development team.