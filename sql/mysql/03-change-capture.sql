-- Change capture with triggers: every insert, update and delete records the table and primary key.
-- The sync process re-reads the current row from MySQL and applies it to PostgreSQL, so the order
-- and number of changes to one row don't matter, and replaying an entry twice is harmless.
USE legacy_shop;
CREATE TABLE IF NOT EXISTS _migration_changelog (
    seq        BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
    table_name VARCHAR(32)     NOT NULL,
    pk         BIGINT UNSIGNED NOT NULL,
    changed_at TIMESTAMP(6)    NOT NULL DEFAULT CURRENT_TIMESTAMP(6)
) ENGINE=InnoDB;
CREATE TRIGGER trg_users_insert_cdc AFTER INSERT ON users FOR EACH ROW INSERT INTO _migration_changelog (table_name, pk) VALUES ('users', NEW.id);
CREATE TRIGGER trg_users_update_cdc AFTER UPDATE ON users FOR EACH ROW INSERT INTO _migration_changelog (table_name, pk) VALUES ('users', NEW.id);
CREATE TRIGGER trg_users_delete_cdc AFTER DELETE ON users FOR EACH ROW INSERT INTO _migration_changelog (table_name, pk) VALUES ('users', OLD.id);
CREATE TRIGGER trg_products_insert_cdc AFTER INSERT ON products FOR EACH ROW INSERT INTO _migration_changelog (table_name, pk) VALUES ('products', NEW.id);
CREATE TRIGGER trg_products_update_cdc AFTER UPDATE ON products FOR EACH ROW INSERT INTO _migration_changelog (table_name, pk) VALUES ('products', NEW.id);
CREATE TRIGGER trg_products_delete_cdc AFTER DELETE ON products FOR EACH ROW INSERT INTO _migration_changelog (table_name, pk) VALUES ('products', OLD.id);
CREATE TRIGGER trg_orders_insert_cdc AFTER INSERT ON orders FOR EACH ROW INSERT INTO _migration_changelog (table_name, pk) VALUES ('orders', NEW.id);
CREATE TRIGGER trg_orders_update_cdc AFTER UPDATE ON orders FOR EACH ROW INSERT INTO _migration_changelog (table_name, pk) VALUES ('orders', NEW.id);
CREATE TRIGGER trg_orders_delete_cdc AFTER DELETE ON orders FOR EACH ROW INSERT INTO _migration_changelog (table_name, pk) VALUES ('orders', OLD.id);
CREATE TRIGGER trg_order_items_insert_cdc AFTER INSERT ON order_items FOR EACH ROW INSERT INTO _migration_changelog (table_name, pk) VALUES ('order_items', NEW.id);
CREATE TRIGGER trg_order_items_update_cdc AFTER UPDATE ON order_items FOR EACH ROW INSERT INTO _migration_changelog (table_name, pk) VALUES ('order_items', NEW.id);
CREATE TRIGGER trg_order_items_delete_cdc AFTER DELETE ON order_items FOR EACH ROW INSERT INTO _migration_changelog (table_name, pk) VALUES ('order_items', OLD.id);
