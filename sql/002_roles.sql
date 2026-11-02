DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'book_agent_readonly') THEN
        CREATE ROLE book_agent_readonly LOGIN PASSWORD 'readonly';
    END IF;
END
$$;

GRANT CONNECT ON DATABASE book_catalogue TO book_agent_readonly;
GRANT USAGE ON SCHEMA public TO book_agent_readonly;
GRANT SELECT ON TABLE catalogue_snapshots, books TO book_agent_readonly;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO book_agent_readonly;
