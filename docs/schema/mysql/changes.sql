USE chatbot;
-- users
ALTER TABLE users DROP FOREIGN KEY fk_users_role;
ALTER TABLE users
  ADD COLUMN email VARCHAR(254) NOT NULL AFTER full_name,
  ADD COLUMN deleted_at DATETIME NULL,
  MODIFY role_id INT NULL,
  ADD UNIQUE KEY uq_users_email (email),
  ADD CONSTRAINT fk_users_role FOREIGN KEY (role_id) REFERENCES roles (role_id)
    ON DELETE RESTRICT ON UPDATE RESTRICT,
  ADD CONSTRAINT chk_users_role CHECK (
    (user_type = 'KARYAWAN' AND role_id IS NOT NULL) OR
    (user_type <> 'KARYAWAN' AND role_id IS NULL));
-- klasifikasi
ALTER TABLE document_classifications
  ADD COLUMN level ENUM('LOW','MEDIUM','HIGH','CRITICAL') NOT NULL DEFAULT 'MEDIUM';
CREATE TABLE document_classification_map (
  document_id       CHAR(36) NOT NULL,
  classification_id INT      NOT NULL,
  PRIMARY KEY (document_id, classification_id),
  KEY idx_dcm_classification (classification_id),
  CONSTRAINT fk_dcm_document FOREIGN KEY (document_id)
    REFERENCES documents (document_id) ON DELETE CASCADE,
  CONSTRAINT fk_dcm_classification FOREIGN KEY (classification_id)
    REFERENCES document_classifications (classification_id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
ALTER TABLE documents
  DROP FOREIGN KEY fk_documents_classification,
  DROP KEY idx_documents_classification,
  DROP COLUMN classification_id;
-- embedding
ALTER TABLE document_chunks
  DROP KEY idx_chunks_vector,
  DROP COLUMN vector_id,
  ADD COLUMN embedding BLOB NULL,
  ADD COLUMN embedding_model VARCHAR(100) NULL;
-- sitasi dan audit
DROP TABLE message_sources;
CREATE TABLE message_sources (
  source_id        BIGINT       NOT NULL AUTO_INCREMENT,
  message_id       CHAR(36)     NOT NULL,
  chunk_id         CHAR(36)     NULL,
  document_name    VARCHAR(255) NOT NULL,
  similarity_score DECIMAL(5,4) NULL,
  PRIMARY KEY (source_id),
  UNIQUE KEY uq_sources (message_id, chunk_id),
  KEY idx_sources_chunk (chunk_id),
  CONSTRAINT fk_sources_message FOREIGN KEY (message_id)
    REFERENCES chat_messages (message_id) ON DELETE CASCADE,
  CONSTRAINT fk_sources_chunk FOREIGN KEY (chunk_id)
    REFERENCES document_chunks (chunk_id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
ALTER TABLE audit_logs ADD COLUMN documents JSON NULL AFTER detail;
