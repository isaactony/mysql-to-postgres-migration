-- Bulk-load the generated TSV files. sql_mode is relaxed for this session so the legacy
-- zero dates ('0000-00-00 00:00:00') can go in, the way old MySQL installations allowed.
USE legacy_shop;
SET SESSION sql_mode = '';
SET SESSION foreign_key_checks = 0;
SET SESSION unique_checks = 0;
LOAD DATA LOCAL INFILE '/root/migration/data/users.tsv'       INTO TABLE users       CHARACTER SET utf8mb4;
LOAD DATA LOCAL INFILE '/root/migration/data/products.tsv'    INTO TABLE products    CHARACTER SET utf8mb4;
LOAD DATA LOCAL INFILE '/root/migration/data/orders.tsv'      INTO TABLE orders      CHARACTER SET utf8mb4;
LOAD DATA LOCAL INFILE '/root/migration/data/order_items.tsv' INTO TABLE order_items CHARACTER SET utf8mb4;
SET SESSION foreign_key_checks = 1;
SET SESSION unique_checks = 1;
ANALYZE TABLE users, products, orders, order_items;
