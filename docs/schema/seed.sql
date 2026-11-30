INSERT INTO document_classifications (classification_id,name,level) VALUES
 (1,'Public','LOW'),(2,'HR','MEDIUM'),(3,'Finance','HIGH'),(4,'Legal','HIGH'),(5,'IT','MEDIUM'),(6,'Sales','MEDIUM'),(7,'Confidential','CRITICAL');
INSERT INTO roles (role_id,role_name) VALUES (1,'CEO'),(2,'Finance'),(3,'HRD'),(4,'Legal Counsel'),(5,'IT Security'),(6,'Karyawan Umum');
INSERT INTO role_permissions VALUES (1,1),(1,2),(1,3),(1,4),(1,5),(1,6),(1,7),(2,1),(2,3),(3,1),(3,2),(4,1),(4,4),(5,1),(5,5),(6,1);
-- ID di atas diisi manual, jadi sequence harus dimajukan.
SELECT setval(pg_get_serial_sequence('roles', 'role_id'), (SELECT max(role_id) FROM roles));
SELECT setval(pg_get_serial_sequence('document_classifications', 'classification_id'), (SELECT max(classification_id) FROM document_classifications));
