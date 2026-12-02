-- RevenuePulse Seed & Read-Only Role Setup Reference
-- Note: Primary transactional data is loaded via the Python ETL pipeline:
--   python -m backend.app.etl.pipeline
--
-- Optional: Create a dedicated read-only PostgreSQL role for AI SQL tools:
--   CREATE ROLE revenuepulse_ro WITH LOGIN PASSWORD 'change_me_readonly';
--   GRANT CONNECT ON DATABASE revenuepulse_db TO revenuepulse_ro;
--   GRANT USAGE ON SCHEMA public TO revenuepulse_ro;
--   GRANT SELECT ON ALL TABLES IN SCHEMA public TO revenuepulse_ro;
--   ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO revenuepulse_ro;

INSERT INTO product_categories (category_name, category_name_english)
VALUES ('uncategorized', 'uncategorized')
ON CONFLICT (category_name) DO NOTHING;
