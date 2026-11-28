-- Rows were copied with their MySQL ids, so the identity sequences still start at 1.
-- Without this, the first INSERT after the switch fails with a duplicate key error.
SELECT setval(pg_get_serial_sequence('users', 'id'),       (SELECT max(id) FROM users));
SELECT setval(pg_get_serial_sequence('products', 'id'),    (SELECT max(id) FROM products));
SELECT setval(pg_get_serial_sequence('orders', 'id'),      (SELECT max(id) FROM orders));
SELECT setval(pg_get_serial_sequence('order_items', 'id'), (SELECT max(id) FROM order_items));
