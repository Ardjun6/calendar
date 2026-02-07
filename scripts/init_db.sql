-- Calendar Bot Database Initialization
-- This script runs automatically when the Postgres container starts

-- Enable UUID extension
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- Grant all privileges to the calendar user
GRANT ALL PRIVILEGES ON DATABASE calendar TO calendar;
GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA public TO calendar;
GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public TO calendar;

-- Log successful initialization
DO $$
BEGIN
    RAISE NOTICE 'Calendar Bot database initialized successfully';
END $$;
