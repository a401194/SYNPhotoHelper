import requests
import logging
import os
from db_operations import get_postgres_connection
from psycopg2.extras import DictCursor
from PIL import Image
import io

logger = logging.getLogger(__name__)

def compress_image(file_path, max_size_mb=1):
    """Compress image to be under max_size_mb while maintaining quality"""
    try:
        # Open image
        with Image.open(file_path) as img:
            # Convert to RGB if necessary
            if img.mode in ('RGBA', 'P'):
                img = img.convert('RGB')
            
            # Initial quality
            quality = 95
            output = io.BytesIO()
            
            # Save with initial quality
            img.save(output, format='JPEG', quality=quality)
            
            # Keep reducing quality until file size is under limit
            while output.tell() > max_size_mb * 1024 * 1024 and quality > 5:
                output = io.BytesIO()
                quality -= 5
                img.save(output, format='JPEG', quality=quality)
            
            # If still too large, try resizing
            if output.tell() > max_size_mb * 1024 * 1024:
                while output.tell() > max_size_mb * 1024 * 1024:
                    width, height = img.size
                    img = img.resize((int(width*0.9), int(height*0.9)), Image.Resampling.LANCZOS)
                    output = io.BytesIO()
                    img.save(output, format='JPEG', quality=quality)
            
            logger.info(f"Compressed image from {os.path.getsize(file_path)/1024/1024:.2f}MB to {output.tell()/1024/1024:.2f}MB with quality {quality}")
            return output.getvalue()
            
    except Exception as e:
        logger.error(f"Error compressing image: {str(e)}")
        return None

def send_to_local_ocr(file_path, language='en'):
    """Send file to local OCR endpoint"""
    try:
        if not os.path.exists(file_path):
            logger.error(f"File not found: {file_path}")
            return {
                'success': False,
                'text': None,
                'error': 'File not found'
            }

        # Get OCR endpoint and timeout from settings
        conn = get_postgres_connection()
        if not conn:
            logger.error("Could not connect to database to get OCR settings")
            return {
                'success': False,
                'text': None,
                'error': 'Database connection failed'
            }

        try:
            with conn.cursor(cursor_factory=DictCursor) as cur:
                # Get endpoint
                cur.execute("SELECT value FROM ocr_settings WHERE key = 'ocr_endpoint'")
                result = cur.fetchone()
                ocr_endpoint = result['value'] if result else 'http://localhost:18080/ocr/'
                
                # Get timeout
                cur.execute("SELECT value FROM ocr_settings WHERE key = 'ocr_timeout'")
                result = cur.fetchone()
                timeout = int(result['value']) if result else 30
        finally:
            conn.close()

        # Convert language to list if it's a string
        if isinstance(language, str):
            language = [language]
            
        language_str = ','.join(language)
        logger.info(f"Using OCR languages: {language_str}")
        logger.info(f"Using OCR endpoint: {ocr_endpoint}")
        logger.info(f"Using timeout: {timeout} seconds")

        with open(file_path, 'rb') as img_file:
            files = {
                'img_file': (os.path.basename(file_path), img_file, 'image/jpeg')
            }
            data = {
                'language': language_str
            }
            
            response = requests.post(
                ocr_endpoint,
                files=files,
                data=data,
                timeout=timeout  # Use configured timeout
            )
            
            if response.status_code == 200:
                try:
                    result = response.json()
                    text = result.get('summary_result', '')
                    
                    # Consider empty text as valid result (image might not contain text)
                    logger.info(f"OCR completed for {file_path}: {'No text found' if not text else 'Text extracted'}")
                    return {
                        'success': True,
                        'text': text,
                        'error': None
                    }
                except ValueError as e:
                    logger.error(f"Invalid JSON response from OCR service: {e}")
                    return {
                        'success': False,
                        'text': None,
                        'error': 'Invalid response format'
                    }
            else:
                error_msg = f"OCR service returned status code: {response.status_code}"
                logger.error(f"OCR failed for {file_path}: {error_msg}")
                return {
                    'success': False,
                    'text': None,
                    'error': error_msg
                }

    except requests.exceptions.Timeout:
        error_msg = "OCR service request timed out"
        logger.error(f"OCR timeout for {file_path}")
        return {
            'success': False,
            'text': None,
            'error': error_msg
        }
    except Exception as e:
        error_msg = str(e)
        logger.error(f"Error processing {file_path}: {error_msg}")
        return {
            'success': False,
            'text': None,
            'error': error_msg
        }

def send_to_ocrspace(file_path, language='eng'):
    """Send file to OCR.space API"""
    try:
        if not os.path.exists(file_path):
            logger.error(f"File not found: {file_path}")
            return {
                'success': False,
                'text': None,
                'error': 'File not found'
            }

        # Get API key and timeout from settings
        conn = get_postgres_connection()
        if not conn:
            logger.error("Could not connect to database to get settings")
            return {
                'success': False,
                'text': None,
                'error': 'Database connection failed'
            }

        try:
            with conn.cursor(cursor_factory=DictCursor) as cur:
                # Get API key
                cur.execute("SELECT value FROM ocr_settings WHERE key = 'ocrspace_apikey'")
                result = cur.fetchone()
                api_key = result['value'] if result else ''
                
                # Get timeout
                cur.execute("SELECT value FROM ocr_settings WHERE key = 'ocr_timeout'")
                result = cur.fetchone()
                timeout = int(result['value']) if result else 30
        finally:
            conn.close()

        if not api_key:
            logger.error("OCR.space API key not configured")
            return {
                'success': False,
                'text': None,
                'error': 'OCR.space API key not configured'
            }

        # Check file size and compress if needed
        file_size_mb = os.path.getsize(file_path) / (1024 * 1024)
        if file_size_mb > 1:
            logger.info(f"File size ({file_size_mb:.2f}MB) exceeds 1MB limit, compressing...")
            compressed_data = compress_image(file_path)
            if not compressed_data:
                logger.error("Failed to compress image")
                return {
                    'success': False,
                    'text': None,
                    'error': 'Failed to compress image'
                }
            files = {
                'file': ('image.jpg', compressed_data, 'image/jpeg')
            }
        else:
            with open(file_path, 'rb') as img_file:
                files = {
                    'file': ('image.jpg', img_file.read(), 'image/jpeg')
                }

        payload = {
            'apikey': api_key,
            'language': language,
            'OCREngine': '2',
            'scale': 'true',
            'isTable': 'false'
        }
            
        response = requests.post(
            'https://api.ocr.space/parse/image',
            files=files,
            data=payload,
            timeout=timeout  # Use configured timeout
        )
        
        if response.status_code == 200:
            result = response.json()
            if result.get('OCRExitCode') == 1:
                text = result.get('ParsedResults', [{}])[0].get('ParsedText', '')
                logger.info(f"OCR.space successful for {file_path}")
                return {
                    'success': True,
                    'text': text,
                    'error': None
                }
            else:
                error_msg = result.get('ErrorMessage', 'OCR.space processing failed')
                logger.error(f"OCR.space processing failed: {error_msg}")
                return {
                    'success': False,
                    'text': None,
                    'error': error_msg
                }
        else:
            error_msg = f"OCR.space request failed: {response.status_code}"
            logger.error(error_msg)
            return {
                'success': False,
                'text': None,
                'error': error_msg
            }

    except Exception as e:
        error_msg = str(e)
        logger.error(f"Error processing with OCR.space: {error_msg}")
        return {
            'success': False,
            'text': None,
            'error': error_msg
        }

def send_to_ocr(file_path, language='en'):
    """Send file to configured OCR service"""
    conn = get_postgres_connection()
    if not conn:
        return None

    try:
        with conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute("SELECT value FROM ocr_settings WHERE key = 'ocr_service'")
            result = cur.fetchone()
            service = result['value'] if result else 'local'
    finally:
        conn.close()

    if service == 'ocrspace':
        return send_to_ocrspace(file_path, language)
    else:
        return send_to_local_ocr(file_path, language) 