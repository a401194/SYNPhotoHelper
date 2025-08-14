import psycopg2
from psycopg2.extras import DictCursor
import logging
from datetime import datetime
import time
import os

# Set up logging
logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('db_operations.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# Load environment variables from .env file if it exists
def load_env_file():
    """Load environment variables from .env file in the current directory or script directory"""
    env_paths = [
        os.path.join(os.getcwd(), '.env'),
        os.path.join(os.path.dirname(__file__), '.env')
    ]
    
    for env_path in env_paths:
        if os.path.exists(env_path):
            try:
                with open(env_path, 'r') as f:
                    for line in f:
                        line = line.strip()
                        if line and not line.startswith('#') and '=' in line:
                            key, value = line.split('=', 1)
                            key = key.strip()
                            value = value.strip().strip('"').strip("'")
                            if key not in os.environ:
                                os.environ[key] = value
                logger.info(f"Loaded environment variables from {env_path}")
                break
            except Exception as e:
                logger.warning(f"Could not load .env file from {env_path}: {e}")

# Load .env file on module import
load_env_file()

def log_query_time(func):
    """Decorator to log query execution time"""
    def wrapper(*args, **kwargs):
        start_time = time.time()
        try:
            result = func(*args, **kwargs)
            end_time = time.time()
            execution_time = end_time - start_time
            logger.info(f"Query '{func.__name__}' took {execution_time:.2f} seconds")
            return result
        except Exception as e:
            end_time = time.time()
            execution_time = end_time - start_time
            logger.error(f"Query '{func.__name__}' failed after {execution_time:.2f} seconds: {str(e)}")
            raise
    return wrapper

@log_query_time
def get_postgres_connection():
    """Connect to PostgreSQL database using environment URL or Unix socket fallback"""
    try:
        # Check if we're in debug mode
        debug_mode = os.getenv('DEBUG', '') in ('True', '1', 'yes', 'on')
        
        # Choose the appropriate database URL based on debug mode
        if debug_mode:
            db_url = os.getenv('POSTGRESQL_URL_DEBUG')
            if db_url:
                logger.info("Connecting to PostgreSQL using POSTGRESQL_URL_DEBUG (debug mode)")
                conn = psycopg2.connect(db_url)
                return conn
        else:
            db_url = os.getenv('POSTGRESQL_URL')
            if db_url:
                logger.info("Connecting to PostgreSQL using POSTGRESQL_URL")
                conn = psycopg2.connect(db_url)
                return conn
        
        # Fallback to Unix socket authentication
        logger.info("Using Unix socket authentication (no URL configured)")
        conn = psycopg2.connect(
            dbname="synofoto",
            user="postgres",
            host="/var/run/postgresql"
        )
        return conn
    except psycopg2.Error as e:
        logger.error(f"Error connecting to PostgreSQL: {e}")
        return None

@log_query_time
def get_ocr_stats():
    """Get OCR processing statistics"""
    conn = get_postgres_connection()
    if not conn:
        raise Exception("Could not connect to PostgreSQL database")
    
    try:
        with conn.cursor(cursor_factory=DictCursor) as cur:
            start_time = time.time()
            cur.execute("""
                SELECT 
                    COUNT(*) as total_count,
                    COUNT(CASE WHEN ocr_processed = TRUE THEN 1 END) as processed_count,
                    MAX(ocr_processed_at) as last_processed
                FROM ocr_progress
            """)
            stats = cur.fetchone()
            end_time = time.time()
            logger.info(f"Stats query took {end_time - start_time:.2f} seconds")
            return stats
    finally:
        conn.close()

@log_query_time
def get_metadata_with_ocr(page=1, per_page=50):
    """Get metadata with OCR status with pagination"""
    conn = get_postgres_connection()
    if not conn:
        raise Exception("Could not connect to PostgreSQL database")
    
    try:
        with conn.cursor(cursor_factory=DictCursor) as cur:
            # Get total count
            start_time = time.time()
            cur.execute("SELECT COUNT(*) FROM metadata")
            total_count = cur.fetchone()['count']
            end_time = time.time()
            logger.info(f"Count query took {end_time - start_time:.2f} seconds")
            
            # Get paginated data
            offset = (page - 1) * per_page
            start_time = time.time()
            cur.execute("""
                SELECT 
                    m.*,
                    COALESCE(u.filename, op.filename) as filename,
                    op.ocr_processed,
                    op.ocr_processed_at,
                    op.ocr_status,
                    op.error_message,
                    CASE 
                        WHEN op.ocr_processed = TRUE AND op.ocr_text IS NOT NULL THEN op.ocr_text
                        WHEN op.error_message IS NOT NULL THEN op.error_message
                        ELSE 'Not processed'
                    END as ocr_text
                FROM metadata m
                LEFT JOIN ocr_progress op ON m.id_unit = op.id_unit
                LEFT JOIN unit u ON m.id_unit = u.id
                ORDER BY op.ocr_processed_at DESC NULLS LAST
                LIMIT %s OFFSET %s
            """, (per_page, offset))
            data = cur.fetchall()
            end_time = time.time()
            logger.info(f"Metadata query took {end_time - start_time:.2f} seconds")
            
            return data, total_count
    finally:
        conn.close()

@log_query_time
def update_ocr_settings(language):
    """Update OCR language settings"""
    conn = get_postgres_connection()
    if not conn:
        raise Exception("Could not connect to PostgreSQL database")
    
    try:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO ocr_settings (key, value, updated_at)
                VALUES ('ocr_language', %s, CURRENT_TIMESTAMP)
                ON CONFLICT (key) DO UPDATE 
                SET value = EXCLUDED.value,
                    updated_at = CURRENT_TIMESTAMP
            """, (language,))
            conn.commit()
    finally:
        conn.close()

@log_query_time
def get_ocr_settings():
    """Get current OCR settings"""
    conn = get_postgres_connection()
    if not conn:
        raise Exception("Could not connect to PostgreSQL database")
    
    try:
        with conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute("SELECT value FROM ocr_settings WHERE key = 'ocr_language'")
            result = cur.fetchone()
            return result['value'] if result else 'en'
    finally:
        conn.close()

@log_query_time
def reset_ocr_progress():
    """Reset all OCR progress"""
    conn = get_postgres_connection()
    if not conn:
        raise Exception("Could not connect to PostgreSQL database")
    
    try:
        with conn.cursor() as cur:
            cur.execute("""
                UPDATE ocr_progress 
                SET ocr_processed = FALSE,
                    ocr_processed_at = NULL,
                    ocr_status = 'pending',
                    error_message = NULL
            """)
            conn.commit()
    finally:
        conn.close()

@log_query_time
def ensure_tables_exist():
    """Ensure all required tables exist"""
    conn = get_postgres_connection()
    if not conn:
        raise Exception("Could not connect to PostgreSQL database")
    
    try:
        with conn.cursor() as cur:
            # Create OCR progress table with filename column
            cur.execute("""
                CREATE TABLE IF NOT EXISTS ocr_progress (
                    id_unit INTEGER PRIMARY KEY,
                    filename TEXT,
                    ocr_text TEXT,
                    ocr_processed BOOLEAN DEFAULT FALSE,
                    ocr_processed_at TIMESTAMP,
                    ocr_status TEXT DEFAULT 'pending',
                    error_message TEXT
                )
            """)
            
            # Create settings table
            cur.execute("""
                CREATE TABLE IF NOT EXISTS ocr_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Note: Skipping index creation on 'unit' table as it's owned by SynologyPhotos
            # These indexes would improve performance but require table ownership
            # The unit table belongs to Synology Photos system and we don't have ownership

            # Insert default settings if they don't exist
            cur.execute("""
                INSERT INTO ocr_settings (key, value)
                VALUES 
                    ('ocr_language', 'en'),
                    ('ocr_endpoint', 'http://localhost:18080/ocr/'),
                    ('ocr_timeout', '30')
                ON CONFLICT (key) DO NOTHING
            """)
            
            conn.commit()
            logger.info("Database tables and indexes created successfully")
    except Exception as e:
        logger.error(f"Error creating tables: {e}")
        raise
    finally:
        conn.close()

@log_query_time
def update_ocr_endpoint(url):
    """Update OCR endpoint URL"""
    conn = get_postgres_connection()
    if not conn:
        raise Exception("Could not connect to PostgreSQL database")
    
    try:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO ocr_settings (key, value, updated_at)
                VALUES ('ocr_endpoint', %s, CURRENT_TIMESTAMP)
                ON CONFLICT (key) DO UPDATE 
                SET value = EXCLUDED.value,
                    updated_at = CURRENT_TIMESTAMP
            """, (url,))
            conn.commit()
    finally:
        conn.close()

@log_query_time
def get_ocr_endpoint():
    """Get OCR endpoint URL"""
    conn = get_postgres_connection()
    if not conn:
        raise Exception("Could not connect to PostgreSQL database")
    
    try:
        with conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute("SELECT value FROM ocr_settings WHERE key = 'ocr_endpoint'")
            result = cur.fetchone()
            return result['value'] if result else 'http://localhost:18080/ocr/'
    finally:
        conn.close()

@log_query_time
def sync_ocr_progress(cur):
    """Sync new files to ocr_progress table"""
    try:
        # First, get the count of potential new files
        start_time = time.time()
        logger.debug("Executing count query...")
        cur.execute("""
            SELECT COUNT(DISTINCT unit.id)
            FROM unit 
            LEFT JOIN ocr_progress op ON unit.id = op.id_unit
            WHERE unit.type = 0 
            AND op.id_unit IS NULL
        """)
        result = cur.fetchone()
        logger.debug(f"Count query result: {result}")
        
        if result is None:
            logger.warning("Count query returned None")
            return 0
            
        potential_count = result[0] if result else 0
        end_time = time.time()
        logger.info(f"Count check took {end_time - start_time:.2f} seconds, found {potential_count} potential files")

        if potential_count == 0:
            logger.info("No new files to sync")
            return 0

        # Insert all files in one query
        start_time = time.time()
        logger.debug("Executing insert query for all files...")
        try:
            cur.execute("""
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
                RETURNING id_unit
            """)
            
            inserted_count = cur.rowcount
            logger.debug(f"Inserted {inserted_count} files")
            
        except Exception as e:
            logger.error(f"Error executing insert query: {str(e)}")
            raise
        
        end_time = time.time()
        logger.info(f"Sync took {end_time - start_time:.2f} seconds, inserted {inserted_count} rows")
        return inserted_count

    except Exception as e:
        logger.error(f"Error in sync_ocr_progress: {str(e)}")
        logger.error(f"Error type: {type(e)}")
        logger.error(f"Error details: {str(e.__dict__)}")
        import traceback
        logger.error(f"Traceback: {traceback.format_exc()}")
        raise

@log_query_time
def get_pending_files(cur, limit=100):
    """Get list of unprocessed files from ocr_progress"""
    start_time = time.time()
    cur.execute("""
        SELECT id_unit, filename
        FROM ocr_progress
        WHERE ocr_processed = FALSE
        LIMIT %s
    """, (limit,))
    result = cur.fetchall()
    end_time = time.time()
    logger.info(f"Pending files query took {end_time - start_time:.2f} seconds, found {len(result)} files")
    return result

@log_query_time
def update_ocr_result(cur, id_unit, ocr_result):
    """Update OCR result in database"""
    start_time = time.time()
    
    # Update metadata description
    cur.execute("""
        update metadata set description = %s
        where id_unit = %s
    """, (str(ocr_result), id_unit))
    
    # Update OCR progress
    cur.execute("""
        INSERT INTO ocr_progress 
            (id_unit, ocr_text, ocr_processed, ocr_processed_at, ocr_status)
        VALUES (%s, %s, TRUE, %s, 'completed')
        ON CONFLICT (id_unit) 
        DO UPDATE SET 
            ocr_text = EXCLUDED.ocr_text,
            ocr_processed = TRUE,
            ocr_processed_at = EXCLUDED.ocr_processed_at,
            ocr_status = 'completed',
            error_message = NULL
    """, (id_unit, str(ocr_result), datetime.now()))
    
    end_time = time.time()
    logger.info(f"Update OCR result query took {end_time - start_time:.2f} seconds for ID {id_unit}")

@log_query_time
def update_ocr_failure(cur, id_unit, error_message=None):
    """Update OCR failure status in database
    
    Args:
        cur: Database cursor
        id_unit: ID of the unit to update
        error_message: Optional error message (default: None)
    """
    try:
        # Determine status and message
        status = 'error' if error_message else 'failed'
        message = error_message[:500] if error_message else 'OCR processing failed'  # Limit message length
        
        # Log the failure with structured information
        logger.error({
            'event': 'ocr_failure',
            'id_unit': id_unit,
            'status': status,
            'error': message
        })
        
        # Single query to update all fields
        cur.execute("""
            INSERT INTO ocr_progress 
                (id_unit, ocr_processed, ocr_processed_at, ocr_status, error_message)
            VALUES 
                (%s, FALSE, CURRENT_TIMESTAMP, %s, %s)
            ON CONFLICT (id_unit) DO UPDATE 
            SET 
                ocr_processed = FALSE,
                ocr_processed_at = CURRENT_TIMESTAMP,
                ocr_status = EXCLUDED.ocr_status,
                error_message = EXCLUDED.error_message
        """, (id_unit, status, message))

    except Exception as e:
        logger.error(f"Failed to update OCR failure status: {str(e)}")
        raise

@log_query_time
def get_ocr_language(cur):
    """Get configured OCR language from settings"""
    cur.execute("SELECT value FROM ocr_settings WHERE key = 'ocr_language'")
    result = cur.fetchone()
    selected_language = result['value'] if result else 'en'
    
    # Always include English unless it's already the selected language
    if selected_language != 'en':
        return [selected_language, 'en']
    return [selected_language]

@log_query_time
def update_ocr_service(service):
    """Update OCR service selection"""
    conn = get_postgres_connection()
    if not conn:
        raise Exception("Could not connect to PostgreSQL database")
    
    try:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO ocr_settings (key, value, updated_at)
                VALUES ('ocr_service', %s, CURRENT_TIMESTAMP)
                ON CONFLICT (key) DO UPDATE 
                SET value = EXCLUDED.value,
                    updated_at = CURRENT_TIMESTAMP
            """, (service,))
            conn.commit()
    finally:
        conn.close()

@log_query_time
def get_ocr_service():
    """Get current OCR service"""
    conn = get_postgres_connection()
    if not conn:
        raise Exception("Could not connect to PostgreSQL database")
    
    try:
        with conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute("SELECT value FROM ocr_settings WHERE key = 'ocr_service'")
            result = cur.fetchone()
            return result['value'] if result else 'local'
    finally:
        conn.close()

@log_query_time
def update_ocrspace_apikey(apikey):
    """Update OCR.space API key"""
    conn = get_postgres_connection()
    if not conn:
        raise Exception("Could not connect to PostgreSQL database")
    
    try:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO ocr_settings (key, value, updated_at)
                VALUES ('ocrspace_apikey', %s, CURRENT_TIMESTAMP)
                ON CONFLICT (key) DO UPDATE 
                SET value = EXCLUDED.value,
                    updated_at = CURRENT_TIMESTAMP
            """, (apikey,))
            conn.commit()
    finally:
        conn.close()

@log_query_time
def get_ocrspace_apikey():
    """Get OCR.space API key"""
    conn = get_postgres_connection()
    if not conn:
        raise Exception("Could not connect to PostgreSQL database")
    
    try:
        with conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute("SELECT value FROM ocr_settings WHERE key = 'ocrspace_apikey'")
            result = cur.fetchone()
            return result['value'] if result else ''
    finally:
        conn.close()

@log_query_time
def reset_database():
    """Reset the database by dropping and recreating tables"""
    conn = get_postgres_connection()
    if not conn:
        raise Exception("Could not connect to PostgreSQL database")
    
    try:
        with conn.cursor() as cur:
            # Drop and recreate OCR progress table
            cur.execute("DROP TABLE IF EXISTS ocr_progress")
            
            # Create OCR progress table with filename column
            cur.execute("""
                CREATE TABLE IF NOT EXISTS ocr_progress (
                    id_unit INTEGER PRIMARY KEY,
                    filename TEXT,
                    ocr_text TEXT,
                    ocr_processed BOOLEAN DEFAULT FALSE,
                    ocr_processed_at TIMESTAMP,
                    ocr_status TEXT DEFAULT 'pending',
                    error_message TEXT
                )
            """)
            
            # Create settings table
            cur.execute("""
                CREATE TABLE IF NOT EXISTS ocr_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Insert default settings if they don't exist
            cur.execute("""
                INSERT INTO ocr_settings (key, value)
                VALUES 
                    ('ocr_language', 'en'),
                    ('ocr_endpoint', 'http://localhost:18080/ocr/')
                ON CONFLICT (key) DO NOTHING
            """)
            
            conn.commit()
            logger.info("Database reset successfully")
    except Exception as e:
        logger.error(f"Error resetting database: {e}")
        raise
    finally:
        conn.close()

@log_query_time
def update_ocr_timeout(timeout):
    """Update OCR service timeout setting"""
    conn = get_postgres_connection()
    if not conn:
        raise Exception("Could not connect to PostgreSQL database")
    
    try:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO ocr_settings (key, value, updated_at)
                VALUES ('ocr_timeout', %s, CURRENT_TIMESTAMP)
                ON CONFLICT (key) DO UPDATE 
                SET value = EXCLUDED.value,
                    updated_at = CURRENT_TIMESTAMP
            """, (str(timeout),))
            conn.commit()
    finally:
        conn.close()

@log_query_time
def get_ocr_timeout():
    """Get OCR service timeout setting"""
    conn = get_postgres_connection()
    if not conn:
        raise Exception("Could not connect to PostgreSQL database")
    
    try:
        with conn.cursor(cursor_factory=DictCursor) as cur:
            cur.execute("SELECT value FROM ocr_settings WHERE key = 'ocr_timeout'")
            result = cur.fetchone()
            return int(result['value']) if result else 30  # Default 30 seconds
    finally:
        conn.close() 