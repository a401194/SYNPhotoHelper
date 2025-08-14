import logging
import time
from datetime import datetime
import threading
from db_operations import (
    get_postgres_connection, get_ocr_language, get_pending_files,
    update_ocr_result, update_ocr_failure, sync_ocr_progress
)
from ocr_services import send_to_ocr
from psycopg2.extras import DictCursor

# Set up logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('ocr_scheduler.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# Global stop event
stop_event = threading.Event()

def process_files():
    """Process files from metadata table"""
    conn = get_postgres_connection()
    if not conn:
        logger.error("Could not connect to database")
        return False
    
    try:
        with conn.cursor(cursor_factory=DictCursor) as cur:
            # First sync new files to ocr_progress
            new_files = sync_ocr_progress(cur)
            if new_files:
                logger.info(f"Added {new_files} new files to OCR queue")
            conn.commit()

            # Get configured languages
            languages = get_ocr_language(cur)
            logger.info(f"Using OCR languages: {languages}")
            
            # Get batch of pending files
            files = get_pending_files(cur)
            if not files:
                logger.info("No pending files found")
                return False
            
            logger.info(f"Found {len(files)} files to process")
            
            for file in files:
                # Check if stop was requested
                if stop_event.is_set():
                    logger.info("Stop requested, interrupting processing")
                    return False
                    
                filename = file['filename']
                id_unit = file['id_unit']
                
                logger.info(f"Processing file ID: {id_unit}, Path: {filename}")
                
                try:
                    ocr_result = send_to_ocr(filename, language=languages)
                    
                    if ocr_result['success']:
                        # Update as success even if no text was found
                        update_ocr_result(cur, id_unit, ocr_result['text'] or '')
                    else:
                        # Update as failure with specific error message
                        update_ocr_failure(cur, id_unit, ocr_result['error'])
                    
                    conn.commit()
                    logger.info(f"Updated OCR progress for file ID: {id_unit}")
                
                except Exception as e:
                    logger.error(f"Error processing file {id_unit}: {str(e)}")
                    update_ocr_failure(cur, id_unit, str(e))
                    conn.commit()
                
                # Check stop event again after processing each file
                if stop_event.is_set():
                    logger.info("Stop requested after processing file")
                    return False
                    
                time.sleep(1)  # Delay between files
            
            return True
                
    except Exception as e:
        logger.error(f"Error in process_files: {str(e)}")
        return False
    finally:
        conn.close()

def run_scheduler():
    """Run the scheduler continuously"""
    logger.info("Starting OCR scheduler")
    
    while not stop_event.is_set():
        try:
            has_processed = process_files()
            if stop_event.is_set():
                logger.info("Stop event detected, exiting scheduler")
                break
                
            if has_processed:
                logger.info("Batch completed, waiting 1 second before next batch")
                if stop_event.wait(1):  # Wait with timeout
                    logger.info("Stop requested during batch wait")
                    break
            else:
                logger.info("No files to process, waiting 60 seconds")
                if stop_event.wait(60):  # Wait with timeout
                    logger.info("Stop requested during idle wait")
                    break
                
        except KeyboardInterrupt:
            logger.info("Scheduler stopped by user")
            break
        except Exception as e:
            logger.error(f"Error in scheduler: {str(e)}")
            if stop_event.wait(60):  # Wait with timeout
                logger.info("Stop requested during error wait")
                break
    
    logger.info("Scheduler stopped")

def stop_scheduler():
    """Stop the scheduler"""
    logger.info("Requesting scheduler to stop")
    stop_event.set()

if __name__ == "__main__":
    run_scheduler()
