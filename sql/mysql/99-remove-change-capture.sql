-- After the switch: MySQL no longer receives writes, so the triggers and log can go.
USE legacy_shop;
DROP TRIGGER IF EXISTS trg_users_insert_cdc;
DROP TRIGGER IF EXISTS trg_users_update_cdc;
DROP TRIGGER IF EXISTS trg_users_delete_cdc;
DROP TRIGGER IF EXISTS trg_products_insert_cdc;
DROP TRIGGER IF EXISTS trg_products_update_cdc;
DROP TRIGGER IF EXISTS trg_products_delete_cdc;
DROP TRIGGER IF EXISTS trg_orders_insert_cdc;
DROP TRIGGER IF EXISTS trg_orders_update_cdc;
DROP TRIGGER IF EXISTS trg_orders_delete_cdc;
DROP TRIGGER IF EXISTS trg_order_items_insert_cdc;
DROP TRIGGER IF EXISTS trg_order_items_update_cdc;
DROP TRIGGER IF EXISTS trg_order_items_delete_cdc;
DROP TABLE IF EXISTS _migration_changelog;
