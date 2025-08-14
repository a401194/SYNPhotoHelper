use anyhow::Result;
use bytes::Bytes;
use reqwest::multipart;
use serde::{Deserialize, Serialize};
use std::time::Duration;
use tracing::{debug, error, info, warn};

#[derive(Debug, Clone)]
pub struct OcrConfig {
    pub service: String,      // Service provider: "local", "ocrspace", etc.
    pub endpoint: String,
    pub api_key: Option<String>,  // API key for cloud services
    pub ocr_engine: u8,       // OCR.space engine: 1 or 2
    pub languages: Vec<String>,
    pub timeout: Duration,
    pub psm: u8,  // Page segmentation mode (for local OCR)
    pub oem: u8,  // OCR engine mode (for local OCR)
}

impl Default for OcrConfig {
    fn default() -> Self {
        Self {
            service: "local".to_string(),
            endpoint: "http://localhost:8000".to_string(),
            api_key: None,
            ocr_engine: 2,  // Default to engine 2 for better features
            languages: vec!["eng".to_string()],
            timeout: Duration::from_secs(30),
            psm: 3,  // Fully automatic page segmentation
            oem: 3,  // Default (best available)
        }
    }
}

#[derive(Debug, Deserialize)]
pub struct OcrResponse {
    pub success: bool,
    pub text: Option<String>,
    pub confidence: Option<f64>,
    pub languages_used: Option<Vec<String>>,
    pub processing_time: Option<f64>,
    pub error: Option<String>,
}

// OCR.space API response structures
#[derive(Debug, Deserialize, Serialize)]
pub struct OcrSpaceResponse {
    #[serde(rename = "ParsedResults")]
    pub parsed_results: Option<Vec<OcrSpaceResult>>,
    #[serde(rename = "OCRExitCode")]
    pub ocr_exit_code: i32,
    #[serde(rename = "IsErroredOnProcessing")]
    pub is_errored: bool,
    #[serde(rename = "ErrorMessage")]
    pub error_message: Option<Vec<String>>,
    #[serde(rename = "ErrorDetails")]
    pub error_details: Option<String>,
}

#[derive(Debug, Deserialize, Serialize)]
pub struct OcrSpaceResult {
    #[serde(rename = "ParsedText")]
    pub parsed_text: String,
    #[serde(rename = "ErrorMessage")]
    pub error_message: Option<String>,
    #[serde(rename = "FileParseExitCode")]
    pub file_parse_exit_code: i32,
}

#[derive(Debug, Deserialize)]
pub struct HealthResponse {
    pub status: String,
    pub installed_languages: Vec<String>,
    pub available_languages: std::collections::HashMap<String, String>,
}

pub struct OcrService {
    client: reqwest::Client,
    config: OcrConfig,
}

impl OcrService {
    pub fn new(config: OcrConfig) -> Result<Self> {
        let client = reqwest::Client::builder()
            .timeout(config.timeout)
            .build()?;
        
        Ok(Self { client, config })
    }
    
    /// Check OCR service health and installed languages
    pub async fn health_check(&self) -> Result<HealthResponse> {
        let url = format!("{}/", self.config.endpoint);
        debug!("Checking OCR service health at: {}", url);
        
        let response = self.client
            .get(&url)
            .send()
            .await?;
        
        if response.status().is_success() {
            let health = response.json::<HealthResponse>().await?;
            info!("OCR service healthy. Installed languages: {:?}", health.installed_languages);
            Ok(health)
        } else {
            error!("OCR service unhealthy: {}", response.status());
            anyhow::bail!("OCR service is not healthy")
        }
    }
    
    /// Process an image and extract text
    pub async fn process_image(&self, image_data: Bytes, filename: &str) -> Result<OcrResponse> {
        debug!("Processing image: {} ({} bytes) with service: {}", filename, image_data.len(), self.config.service);
        
        match self.config.service.as_str() {
            "ocrspace" => self.process_image_ocrspace(image_data, filename).await,
            _ => self.process_image_local(image_data, filename).await,
        }
    }
    
    /// Process image using local OCR service
    async fn process_image_local(&self, image_data: Bytes, filename: &str) -> Result<OcrResponse> {
        let url = format!("{}/ocr", self.config.endpoint);
        debug!("Processing with local OCR: {}", url);
        
        // Create multipart form
        let part = multipart::Part::bytes(image_data.to_vec())
            .file_name(filename.to_string())
            .mime_str("image/jpeg")?;
        
        let form = multipart::Form::new()
            .part("file", part)
            .text("languages", self.config.languages.join(","))
            .text("psm", self.config.psm.to_string())
            .text("oem", self.config.oem.to_string());
        
        let response = self.client
            .post(&url)
            .multipart(form)
            .send()
            .await?;
        
        if response.status().is_success() {
            let ocr_result = response.json::<OcrResponse>().await?;
            
            if ocr_result.success {
                info!(
                    "OCR successful for {}: {} chars, confidence: {:.1}%",
                    filename,
                    ocr_result.text.as_ref().map(|t| t.len()).unwrap_or(0),
                    ocr_result.confidence.unwrap_or(0.0)
                );
            } else {
                warn!("OCR failed for {}: {:?}", filename, ocr_result.error);
            }
            
            Ok(ocr_result)
        } else {
            error!("OCR request failed: {}", response.status());
            anyhow::bail!("OCR request failed with status: {}", response.status())
        }
    }
    
    /// Process image using OCR.space API
    async fn process_image_ocrspace(&self, image_data: Bytes, filename: &str) -> Result<OcrResponse> {
        let url = "https://api.ocr.space/parse/image";
        
        // Check if API key is provided
        let api_key = self.config.api_key.clone().unwrap_or_default();
        if api_key.is_empty() {
            error!("OCR.space API key is not configured");
            return Err(anyhow::anyhow!("OCR.space API key is required but not configured"));
        }
        
        debug!("Processing with OCR.space API (key: {}..., engine: {})", 
               &api_key[..api_key.len().min(8)], self.config.ocr_engine);
        
        // Convert language codes for OCR.space
        let language = self.convert_language_for_ocrspace(&self.config.languages.get(0).unwrap_or(&"eng".to_string()));
        debug!("Using OCR.space language: {}", language);
        
        // Preprocess image for OCR (reduce size without changing resolution)
        let original_size = image_data.len();
        let processed_image = self.preprocess_image_for_ocr(image_data, filename)?;
        debug!("Original size: {} bytes, Processed size: {} bytes", 
               original_size, processed_image.len());
        
        // Encode image as base64
        use base64::Engine;
        let base64_image = base64::engine::general_purpose::STANDARD.encode(&processed_image);
        let base64_with_prefix = format!("data:image/jpeg;base64,{}", base64_image);
        debug!("Encoded image size: {} bytes", base64_with_prefix.len());
        
        // Create form data for OCR.space - API key goes in the header
        let form = multipart::Form::new()
            .text("base64Image", base64_with_prefix)
            .text("language", language)
            .text("isOverlayRequired", "false")
            .text("detectOrientation", "true")
            .text("scale", "true")
            .text("OCREngine", self.config.ocr_engine.to_string()); // Use configured engine
        
        // Send request with API key in header
        let response = self.client
            .post(url)
            .header("apikey", api_key)
            .multipart(form)
            .send()
            .await?;
        
        let status = response.status();
        
        if status.is_success() {
            match response.json::<OcrSpaceResponse>().await {
                Ok(ocrspace_result) => {
                    // Convert OCR.space response to our standard format
                    let ocr_response = self.convert_ocrspace_response(ocrspace_result, filename)?;
                    Ok(ocr_response)
                }
                Err(e) => {
                    error!("Failed to parse OCR.space response: {}", e);
                    anyhow::bail!("Failed to parse OCR.space response: {}", e)
                }
            }
        } else {
            let error_text = response.text().await.unwrap_or_else(|_| "Unknown error".to_string());
            
            // Log detailed error information
            error!("OCR.space API request failed");
            error!("  Status: {}", status);
            error!("  Response: {}", error_text);
            error!("  File: {}", filename);
            
            // Check for common error scenarios
            if status.as_u16() == 403 {
                anyhow::bail!("OCR.space API key is invalid or unauthorized")
            } else if status.as_u16() == 503 {
                anyhow::bail!("OCR.space service is temporarily unavailable. Please try again later")
            } else if status.as_u16() == 400 {
                anyhow::bail!("Bad request to OCR.space API. Check your settings")
            } else {
                anyhow::bail!("OCR.space request failed with status {}: {}", status, error_text)
            }
        }
    }
    
    /// Convert language codes from our format to OCR.space format
    fn convert_language_for_ocrspace(&self, lang: &str) -> String {
        match lang {
            "eng" => "eng",
            "chi_sim" => "chs", // Chinese Simplified
            "chi_tra" => "cht", // Chinese Traditional
            "jpn" => "jpn",
            "kor" => "kor",
            "fra" => "fre",
            "deu" => "ger",
            "spa" => "spa",
            "por" => "por",
            "rus" => "rus",
            "ara" => "ara",
            "hin" => "hin",
            "tha" => "tha",
            "vie" => "vie",
            _ => "eng",
        }.to_string()
    }
    
    /// Convert OCR.space response to our standard format
    fn convert_ocrspace_response(&self, response: OcrSpaceResponse, filename: &str) -> Result<OcrResponse> {
        if response.is_errored {
            let error_msg = response.error_message
                .and_then(|msgs| msgs.into_iter().next())
                .or(response.error_details)
                .unwrap_or_else(|| "Unknown OCR.space error".to_string());
            
            return Ok(OcrResponse {
                success: false,
                text: None,
                confidence: None,
                languages_used: None,
                processing_time: None,
                error: Some(error_msg),
            });
        }
        
        let text = response.parsed_results
            .and_then(|results| {
                results.into_iter()
                    .next()
                    .map(|r| r.parsed_text)
            });
        
        if let Some(ref extracted_text) = text {
            info!("Successfully processed image with OCR.space: {}", filename);
            let preview = extracted_text.chars().take(100).collect::<String>();
            debug!("Extracted text preview: {}...", preview);
        }
        
        Ok(OcrResponse {
            success: text.is_some(),
            text,
            confidence: None, // OCR.space doesn't provide confidence scores
            languages_used: Some(vec![self.config.languages.get(0).unwrap_or(&"eng".to_string()).clone()]),
            processing_time: None,
            error: None,
        })
    }
    
    /// Preprocess image for OCR to reduce file size without changing resolution
    fn preprocess_image_for_ocr(&self, image_data: Bytes, filename: &str) -> Result<Vec<u8>> {
        
        const MAX_SIZE: usize = 1024 * 1024; // 1MB limit for OCR.space free tier
        
        // If already under 1MB, return as is
        if image_data.len() < MAX_SIZE {
            debug!("Image {} is already under 1MB ({} bytes), no preprocessing needed", 
                   filename, image_data.len());
            return Ok(image_data.to_vec());
        }
        
        info!("Preprocessing image {} ({} bytes) for OCR", filename, image_data.len());
        
        // Load the image
        let img = match image::load_from_memory(&image_data) {
            Ok(img) => img,
            Err(e) => {
                warn!("Failed to load image for preprocessing: {}, using original", e);
                return Ok(image_data.to_vec());
            }
        };
        
        // Step 1: Convert to grayscale (reduces size by ~66% for color images)
        let grayscale_img = img.grayscale();
        debug!("Converted to grayscale");
        
        // Step 2: Try different JPEG quality levels to get under 1MB
        let mut quality = 85; // Start with good quality
        let mut output_data = Vec::new();
        
        loop {
            output_data.clear();
            
            // Use JPEG encoder with quality control
            use image::codecs::jpeg::JpegEncoder;
            let mut encoder = JpegEncoder::new_with_quality(&mut output_data, quality);
            if let Err(e) = encoder.encode(
                grayscale_img.as_bytes(),
                grayscale_img.width(),
                grayscale_img.height(),
                grayscale_img.color().into()
            ) {
                warn!("Failed to encode image as JPEG: {}", e);
                return Ok(image_data.to_vec());
            }
            
            debug!("Encoded at quality {}: {} bytes", quality, output_data.len());
            
            // Check if size is acceptable
            if output_data.len() < MAX_SIZE {
                info!("Image preprocessed successfully: {} -> {} bytes (quality: {})", 
                     image_data.len(), output_data.len(), quality);
                break;
            }
            
            // Reduce quality and try again
            if quality > 20 {
                quality -= 10;
            } else {
                warn!("Cannot reduce image size below 1MB even at minimum quality");
                // Return the lowest quality version we could achieve
                break;
            }
        }
        
        Ok(output_data)
    }
    
    /// Process multiple images in batch
    pub async fn process_batch(&self, images: Vec<(Bytes, String)>) -> Result<Vec<OcrResponse>> {
        let url = format!("{}/ocr/batch", self.config.endpoint);
        info!("Processing batch of {} images", images.len());
        
        let mut form = multipart::Form::new()
            .text("languages", self.config.languages.join(","))
            .text("psm", self.config.psm.to_string())
            .text("oem", self.config.oem.to_string());
        
        for (image_data, filename) in images {
            let part = multipart::Part::bytes(image_data.to_vec())
                .file_name(filename)
                .mime_str("image/jpeg")?;
            form = form.part("files", part);
        }
        
        let response = self.client
            .post(&url)
            .multipart(form)
            .send()
            .await?;
        
        if response.status().is_success() {
            #[derive(Deserialize)]
            struct BatchResponse {
                results: Vec<OcrResponse>,
            }
            
            let batch_result = response.json::<BatchResponse>().await?;
            Ok(batch_result.results)
        } else {
            error!("Batch OCR request failed: {}", response.status());
            anyhow::bail!("Batch OCR request failed with status: {}", response.status())
        }
    }
    
    /// Install language models
    pub async fn install_languages(&self, languages: Vec<String>) -> Result<()> {
        let url = format!("{}/languages/install", self.config.endpoint);
        info!("Installing languages: {:?}", languages);
        
        #[derive(Serialize)]
        struct InstallRequest {
            languages: Vec<String>,
        }
        
        let response = self.client
            .post(&url)
            .json(&InstallRequest { languages })
            .send()
            .await?;
        
        if response.status().is_success() {
            info!("Languages installed successfully");
            Ok(())
        } else {
            error!("Language installation failed: {}", response.status());
            anyhow::bail!("Language installation failed")
        }
    }
    
    /// Test OCR connection
    pub async fn test_connection(&self) -> Result<bool> {
        match self.config.service.as_str() {
            "ocrspace" => {
                // For OCR.space, we'll do a simple test with a small dummy image
                self.test_ocrspace_connection().await
            }
            _ => {
                // For local services, use health check
                match self.health_check().await {
                    Ok(_) => Ok(true),
                    Err(e) => {
                        warn!("OCR connection test failed: {}", e);
                        Ok(false)
                    }
                }
            }
        }
    }
    
    /// Test OCR.space API connection
    async fn test_ocrspace_connection(&self) -> Result<bool> {
        // Create a small test image (1x1 white pixel PNG)
        let test_image = vec![
            0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A, // PNG signature
            0x00, 0x00, 0x00, 0x0D, 0x49, 0x48, 0x44, 0x52, // IHDR chunk
            0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x01,
            0x08, 0x02, 0x00, 0x00, 0x00, 0x90, 0x77, 0x53,
            0xDE, 0x00, 0x00, 0x00, 0x0C, 0x49, 0x44, 0x41,
            0x54, 0x08, 0x99, 0x63, 0xF8, 0xFF, 0xFF, 0x3F,
            0x00, 0x05, 0xFE, 0x02, 0xFE, 0x9F, 0x65, 0x0E,
            0x18, 0x00, 0x00, 0x00, 0x00, 0x49, 0x45, 0x4E,
            0x44, 0xAE, 0x42, 0x60, 0x82, // IEND chunk
        ];
        
        match self.process_image(Bytes::from(test_image), "test.png").await {
            Ok(_) => {
                info!("OCR.space connection test successful");
                Ok(true)
            }
            Err(e) => {
                warn!("OCR.space connection test failed: {}", e);
                Ok(false)
            }
        }
    }
}

/// OCR scheduler that processes images from database
pub struct OcrScheduler {
    service: OcrService,
    db_pool: sqlx::PgPool,
    batch_size: usize,
    workers: usize,
    retry_failed: bool,
    max_retries: u32,
    text_detection_url: Option<String>,
}

impl OcrScheduler {
    pub fn new(
        service: OcrService,
        db_pool: sqlx::PgPool,
        batch_size: usize,
        workers: usize,
    ) -> Self {
        Self {
            service,
            db_pool,
            batch_size,
            workers,
            retry_failed: false,
            max_retries: 3,
            text_detection_url: None,
        }
    }
    
    pub fn with_text_detection_url(mut self, url: Option<String>) -> Self {
        self.text_detection_url = url;
        self
    }
    
    /// Detect if an image contains text using the text detection API service
    /// Returns true if the image contains text based on the API response
    async fn detect_text_in_image(&self, image_data: &[u8], filename: &str) -> Result<bool> {
        // Check if text detection is disabled or URL not configured
        if std::env::var("DISABLE_TEXT_DETECTION").is_ok() {
            debug!("Text detection is disabled via DISABLE_TEXT_DETECTION env var");
            return Ok(true); // Process all images when detection is disabled
        }
        
        // Check if text detection URL is configured
        let text_detection_url = match &self.text_detection_url {
            Some(url) if !url.is_empty() => url.clone(),
            _ => {
                debug!("Text detection URL not configured, processing all images");
                return Ok(true); // Process all images when no URL configured
            }
        };
        
        info!("🔍 Starting text detection for: {}", filename);
        debug!("Image size: {} bytes", image_data.len());
        
        // Text detection API endpoint
        let url = format!("{}/detect", text_detection_url);
        
        // Create a client (accept invalid certs for HTTPS)
        let client = if url.starts_with("https") {
            reqwest::Client::builder()
                .danger_accept_invalid_certs(true)
                .timeout(Duration::from_secs(30))
                .build()?
        } else {
            reqwest::Client::builder()
                .timeout(Duration::from_secs(30))
                .build()?
        };
        
        // Prepare the image for upload
        let part = multipart::Part::bytes(image_data.to_vec())
            .file_name(filename.to_string())
            .mime_str("image/jpeg")?;
        
        let form = multipart::Form::new()
            .part("file", part);
        
        info!("🔎 Sending image to text detection API: {}", filename);
        
        // Send request to text detection API
        match client.post(url).multipart(form).send().await {
            Ok(response) => {
                if response.status().is_success() {
                    // Parse the response
                    #[derive(Debug, Deserialize)]
                    struct TextDetectionResponse {
                        has_text: bool,
                        confidence: Option<f32>,
                        text_regions: Option<u32>,
                        message: Option<String>,
                    }
                    
                    match response.json::<TextDetectionResponse>().await {
                        Ok(detection_result) => {
                            let has_text = detection_result.has_text;
                            
                            if let Some(confidence) = detection_result.confidence {
                                debug!("Text detection confidence: {:.2}%", confidence * 100.0);
                            }
                            
                            if let Some(regions) = detection_result.text_regions {
                                debug!("Text regions detected: {}", regions);
                            }
                            
                            if has_text {
                                info!("✅ Text detected in {}", filename);
                                if let Some(msg) = detection_result.message {
                                    debug!("Detection message: {}", msg);
                                }
                                info!("   → Will process with OCR");
                            } else {
                                info!("❌ No text detected in {}", filename);
                                if let Some(msg) = detection_result.message {
                                    debug!("Detection message: {}", msg);
                                }
                                info!("   → Skipping OCR processing");
                            }
                            
                            Ok(has_text)
                        }
                        Err(e) => {
                            warn!("Failed to parse text detection response: {}", e);
                            info!("⚠️ Text detection parse error for {}, will process with OCR anyway", filename);
                            Ok(true) // Default to processing on parse error
                        }
                    }
                } else {
                    warn!("Text detection API returned error status: {}", response.status());
                    info!("⚠️ Text detection API error for {}, will process with OCR anyway", filename);
                    Ok(true) // Default to processing on API error
                }
            }
            Err(e) => {
                warn!("Failed to connect to text detection API: {}", e);
                info!("⚠️ Cannot connect to text detection service for {}, will process with OCR anyway", filename);
                Ok(true) // Default to processing on connection error
            }
        }
    }
    
    pub fn with_retry(mut self, retry_failed: bool, max_retries: u32) -> Self {
        self.retry_failed = retry_failed;
        self.max_retries = max_retries;
        self
    }
    
    /// Process pending OCR items from database
    pub async fn process_pending(&self) -> Result<usize> {
        // First, sync any new files to the ocr_progress table
        let sync_result = sqlx::query(
            r#"
            INSERT INTO ocr_progress (id_unit, filename, ocr_processed, ocr_status)
            SELECT 
                unit.id as id_unit,
                CASE 
                    WHEN user_info.name NOT LIKE '%/%' 
                    THEN '/var/services/homes/' || user_info.name || '/Photos/' ||
                         CASE 
                             WHEN folder.name NOT LIKE '%/' THEN folder.name || '/'
                             ELSE folder.name
                         END || unit.filename
                    ELSE user_info.name || '/' || 
                         CASE 
                             WHEN folder.name NOT LIKE '%/' THEN folder.name || '/'
                             ELSE folder.name
                         END || unit.filename
                END as full_filename,
                FALSE,
                'pending'
            FROM unit 
            JOIN folder ON folder.id = unit.id_folder
            JOIN user_info ON unit.id_user = user_info.id
            LEFT JOIN ocr_progress op ON unit.id = op.id_unit
            WHERE unit.type = 0 
            AND op.id_unit IS NULL
            ON CONFLICT (id_unit) DO NOTHING
            "#
        )
        .execute(&self.db_pool)
        .await?;
        
        if sync_result.rows_affected() > 0 {
            info!("Synced {} new files to OCR progress", sync_result.rows_affected());
        }
        
        // Fetch pending items from ocr_progress table
        let pending_items = sqlx::query(
            r#"
            SELECT id_unit, filename
            FROM ocr_progress
            WHERE ocr_processed = FALSE
            AND (ocr_status = 'pending' OR 
                 (ocr_status = 'error' AND $1 = true))
            LIMIT $2
            "#
        )
        .bind(self.retry_failed)
        .bind(self.batch_size as i64)
        .fetch_all(&self.db_pool)
        .await?;
        
        if pending_items.is_empty() {
            debug!("No pending OCR items");
            return Ok(0);
        }
        
        info!("📝 Processing {} pending OCR items", pending_items.len());
        info!("{}", "=".repeat(60));
        let mut processed = 0;
        let mut skipped = 0;
        let mut failed = 0;
        
        use sqlx::Row;
        for (index, row) in pending_items.iter().enumerate() {
            let id_unit: i32 = row.try_get("id_unit")?;
            let filename: String = row.try_get("filename")?;
            
            info!("🖼️ [{}/{}] Processing: {}", index + 1, pending_items.len(), filename);
            
            // Fetch the actual image data from file path
            let image_data = self.fetch_image(&filename).await?;
            
            // First check if the image contains text
            let has_text = self.detect_text_in_image(&image_data, &filename).await?;
            
            if !has_text {
                // Skip OCR for images without text
                info!("🚫 Skipping OCR for {} - no text detected", filename);
                skipped += 1;
                
                // Update database to mark as skipped
                // Try to update with text_detected column if it exists
                let result = sqlx::query(
                    r#"
                    INSERT INTO ocr_progress 
                        (id_unit, ocr_processed, ocr_processed_at, ocr_status, ocr_text, text_detected)
                    VALUES 
                        ($1, TRUE, CURRENT_TIMESTAMP, 'skipped_no_text', 'No text detected', FALSE)
                    ON CONFLICT (id_unit) DO UPDATE 
                    SET 
                        ocr_processed = TRUE,
                        ocr_processed_at = CURRENT_TIMESTAMP,
                        ocr_status = 'skipped_no_text',
                        ocr_text = 'No text detected',
                        text_detected = FALSE,
                        error_message = NULL
                    "#
                )
                .bind(id_unit)
                .execute(&self.db_pool)
                .await;
                
                // Fallback to version without text_detected column if it doesn't exist
                if result.is_err() {
                    sqlx::query(
                        r#"
                        INSERT INTO ocr_progress 
                            (id_unit, ocr_processed, ocr_processed_at, ocr_status, ocr_text)
                        VALUES 
                            ($1, TRUE, CURRENT_TIMESTAMP, 'skipped_no_text', 'No text detected')
                        ON CONFLICT (id_unit) DO UPDATE 
                        SET 
                            ocr_processed = TRUE,
                            ocr_processed_at = CURRENT_TIMESTAMP,
                            ocr_status = 'skipped_no_text',
                            ocr_text = 'No text detected',
                            error_message = NULL
                        "#
                    )
                    .bind(id_unit)
                    .execute(&self.db_pool)
                    .await?;
                }
                
                continue; // Skip to next image
            }
            
            info!("🔄 Sending {} to OCR service...", filename);
            match self.service.process_image(image_data, &filename).await {
                Ok(result) if result.success => {
                    // Update database with OCR result
                    let ocr_text = result.text.unwrap_or_default();
                    let text_preview = if ocr_text.len() > 100 {
                        format!("{}...", ocr_text.chars().take(100).collect::<String>())
                    } else {
                        ocr_text.clone()
                    };
                    info!("📝 OCR extracted {} characters", ocr_text.len());
                    debug!("Text preview: {}", text_preview);
                    
                    // Update metadata description
                    sqlx::query(
                        r#"
                        UPDATE metadata 
                        SET description = $1
                        WHERE id_unit = $2
                        "#
                    )
                    .bind(&ocr_text)
                    .bind(id_unit)
                    .execute(&self.db_pool)
                    .await?;
                    
                    // Update OCR progress
                    // Try with text_detected column first
                    let result = sqlx::query(
                        r#"
                        INSERT INTO ocr_progress 
                            (id_unit, ocr_text, ocr_processed, ocr_processed_at, ocr_status, text_detected)
                        VALUES ($1, $2, TRUE, CURRENT_TIMESTAMP, 'completed', TRUE)
                        ON CONFLICT (id_unit) 
                        DO UPDATE SET 
                            ocr_text = EXCLUDED.ocr_text,
                            ocr_processed = TRUE,
                            ocr_processed_at = CURRENT_TIMESTAMP,
                            ocr_status = 'completed',
                            text_detected = TRUE,
                            error_message = NULL
                        "#
                    )
                    .bind(id_unit)
                    .bind(&ocr_text)
                    .execute(&self.db_pool)
                    .await;
                    
                    // Fallback without text_detected column
                    if result.is_err() {
                        sqlx::query(
                            r#"
                            INSERT INTO ocr_progress 
                                (id_unit, ocr_text, ocr_processed, ocr_processed_at, ocr_status)
                            VALUES ($1, $2, TRUE, CURRENT_TIMESTAMP, 'completed')
                            ON CONFLICT (id_unit) 
                            DO UPDATE SET 
                                ocr_text = EXCLUDED.ocr_text,
                                ocr_processed = TRUE,
                                ocr_processed_at = CURRENT_TIMESTAMP,
                                ocr_status = 'completed',
                                error_message = NULL
                            "#
                        )
                        .bind(id_unit)
                        .bind(&ocr_text)
                        .execute(&self.db_pool)
                        .await?;
                    }
                    
                    processed += 1;
                    info!("✅ Successfully processed: {} ({} chars extracted)", filename, ocr_text.len());
                }
                Ok(result) => {
                    let error_msg = result.error.unwrap_or_else(|| "OCR processing failed".to_string());
                    warn!("⚠️ OCR failed for {}: {}", filename, error_msg);
                    failed += 1;
                    
                    // Mark as failed with error message
                    sqlx::query(
                        r#"
                        INSERT INTO ocr_progress 
                            (id_unit, ocr_processed, ocr_processed_at, ocr_status, error_message)
                        VALUES 
                            ($1, FALSE, CURRENT_TIMESTAMP, 'failed', $2)
                        ON CONFLICT (id_unit) DO UPDATE 
                        SET 
                            ocr_processed = FALSE,
                            ocr_processed_at = CURRENT_TIMESTAMP,
                            ocr_status = 'failed',
                            error_message = EXCLUDED.error_message
                        "#
                    )
                    .bind(id_unit)
                    .bind(&error_msg)
                    .execute(&self.db_pool)
                    .await?;
                }
                Err(e) => {
                    error!("❌ Error processing {}: {}", filename, e);
                    let error_msg = format!("Error: {}", e);
                    failed += 1;
                    
                    // Mark as error with message
                    sqlx::query(
                        r#"
                        INSERT INTO ocr_progress 
                            (id_unit, ocr_processed, ocr_processed_at, ocr_status, error_message)
                        VALUES 
                            ($1, FALSE, CURRENT_TIMESTAMP, 'error', $2)
                        ON CONFLICT (id_unit) DO UPDATE 
                        SET 
                            ocr_processed = FALSE,
                            ocr_processed_at = CURRENT_TIMESTAMP,
                            ocr_status = 'error',
                            error_message = EXCLUDED.error_message
                        "#
                    )
                    .bind(id_unit)
                    .bind(&error_msg)
                    .execute(&self.db_pool)
                    .await?;
                }
            }
        }
        
        // Print summary
        info!("{}", "=".repeat(60));
        info!("📊 OCR Processing Summary:");
        info!("   ✅ Successfully processed: {}", processed);
        info!("   🚫 Skipped (no text): {}", skipped);
        info!("   ⚠️  Failed: {}", failed);
        info!("   📝 Total items: {}", processed + skipped + failed);
        info!("{}", "=".repeat(60));
        
        Ok(processed)
    }
    
    /// Fetch image data from file path
    async fn fetch_image(&self, file_path: &str) -> Result<Bytes> {
        use tokio::fs::File;
        use tokio::io::AsyncReadExt;
        
        // Read the actual image file from the filesystem
        match File::open(file_path).await {
            Ok(mut file) => {
                let mut buffer = Vec::new();
                match file.read_to_end(&mut buffer).await {
                    Ok(size) => {
                        debug!("📂 Read {} bytes from {}", size, file_path);
                        Ok(Bytes::from(buffer))
                    }
                    Err(e) => {
                        error!("❌ Failed to read file {}: {}", file_path, e);
                        Err(anyhow::anyhow!("Failed to read file: {}", e))
                    }
                }
            }
            Err(e) => {
                error!("Failed to open file {}: {}", file_path, e);
                Err(anyhow::anyhow!("Failed to open file: {}", e))
            }
        }
    }
    
    /// Run the scheduler continuously
    pub async fn run(&self, mut shutdown: tokio::sync::watch::Receiver<bool>) -> Result<()> {
        info!("OCR Scheduler started");
        
        loop {
            tokio::select! {
                _ = shutdown.changed() => {
                    if *shutdown.borrow() {
                        info!("OCR Scheduler shutting down");
                        break;
                    }
                }
                _ = tokio::time::sleep(Duration::from_secs(10)) => {
                    match self.process_pending().await {
                        Ok(count) if count > 0 => {
                            info!("Processed {} OCR items", count);
                        }
                        Ok(_) => {
                            debug!("No items to process");
                        }
                        Err(e) => {
                            error!("Error in OCR scheduler: {}", e);
                        }
                    }
                }
            }
        }
        
        Ok(())
    }
}