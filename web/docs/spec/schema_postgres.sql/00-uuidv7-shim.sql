-- PostgreSQL 16 shim: uuidv7() is native in PG 18.
-- IDs are generated in Java (UuidGenerator.v7), so DB-level default is fallback only.
CREATE OR REPLACE FUNCTION uuidv7() RETURNS UUID LANGUAGE SQL AS $$
    SELECT gen_random_uuid();
$$;
