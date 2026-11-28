-- Built after the bulk copy: one sorted build per index is far faster than updating
-- the index row by row during COPY.
CREATE UNIQUE INDEX uq_users_email        ON users (email);
CREATE UNIQUE INDEX uq_products_sku       ON products (sku);
CREATE INDEX idx_orders_user_created      ON orders (user_id, created_at);
CREATE INDEX idx_items_order              ON order_items (order_id);
CREATE INDEX idx_items_product            ON order_items (product_id);  -- MySQL created this one implicitly for the FK
ANALYZE users, products, orders, order_items;
