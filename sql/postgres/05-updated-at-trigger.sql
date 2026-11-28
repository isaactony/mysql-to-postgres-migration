-- MySQL's "ON UPDATE CURRENT_TIMESTAMP" has no PostgreSQL equivalent. Without this trigger,
-- orders.updated_at silently stops changing after the switch. Created at cutover, not before,
-- so the sync process can copy MySQL's own updated_at values unchanged.
CREATE OR REPLACE FUNCTION set_updated_at() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    NEW.updated_at := now();
    RETURN NEW;
END $$;

CREATE TRIGGER orders_set_updated_at
    BEFORE UPDATE ON orders
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
