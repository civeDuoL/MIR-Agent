-- 新环境初始化。已有表会保留，已有数据不变。
CREATE DATABASE IF NOT EXISTS music_agent CHARACTER SET utf8mb4;
USE music_agent;

CREATE TABLE IF NOT EXISTS documents (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    display_name TEXT NOT NULL,
    content_sha256 CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL UNIQUE,
    pdf_metadata_title TEXT NULL
) ENGINE=InnoDB DEFAULT CHARACTER SET utf8mb4;

CREATE TABLE IF NOT EXISTS document_files (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    document_id INT UNSIGNED NOT NULL,
    file_path TEXT NOT NULL,
    CONSTRAINT fk_document_files_document
        FOREIGN KEY (document_id) REFERENCES documents(id)
) ENGINE=InnoDB DEFAULT CHARACTER SET utf8mb4;

CREATE TABLE IF NOT EXISTS document_pages (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    document_id INT UNSIGNED NOT NULL,
    page_number INT UNSIGNED NOT NULL,
    page_text MEDIUMTEXT NOT NULL,
    extraction_error TEXT NULL,
    CONSTRAINT fk_document_pages_document
        FOREIGN KEY (document_id) REFERENCES documents(id),
    CONSTRAINT uq_document_page UNIQUE (document_id, page_number),
    CONSTRAINT chk_page_number CHECK (page_number >= 1)
) ENGINE=InnoDB DEFAULT CHARACTER SET utf8mb4;

CREATE TABLE IF NOT EXISTS library_catalog (
    document_id INT UNSIGNED PRIMARY KEY,
    category VARCHAR(150) NOT NULL,
    local_pdf TEXT NOT NULL,
    FOREIGN KEY (document_id) REFERENCES documents(id)
) ENGINE=InnoDB DEFAULT CHARACTER SET utf8mb4;
