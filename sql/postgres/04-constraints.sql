-- Foreign keys are added NOT VALID at cutover (instant: no table scan, only new rows are checked)
-- and validated afterwards with VALIDATE CONSTRAINT, which doesn't block reads or writes.
ALTER TABLE orders      ADD CONSTRAINT fk_orders_user    FOREIGN KEY (user_id)    REFERENCES users (id)    NOT VALID;
ALTER TABLE order_items ADD CONSTRAINT fk_items_order    FOREIGN KEY (order_id)   REFERENCES orders (id)   NOT VALID;
ALTER TABLE order_items ADD CONSTRAINT fk_items_product  FOREIGN KEY (product_id) REFERENCES products (id) NOT VALID;
