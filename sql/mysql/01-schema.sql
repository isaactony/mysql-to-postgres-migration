-- The source: a "legacy" MySQL 8 shop schema with the features that make migrations hard.
CREATE DATABASE IF NOT EXISTS legacy_shop CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE legacy_shop;

CREATE TABLE users (
    id            INT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
    email         VARCHAR(255) NOT NULL,                     -- case-insensitive under utf8mb4_0900_ai_ci
    full_name     VARCHAR(200) NOT NULL,                     -- accents: José, Zoë, Nguyễn
    is_active     TINYINT(1)   NOT NULL DEFAULT 1,           -- MySQL's "boolean"
    country       CHAR(2)      NOT NULL,
    last_login_at DATETIME     NULL DEFAULT NULL,            -- some rows hold '0000-00-00 00:00:00'
    created_at    TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_users_email (email)
) ENGINE=InnoDB;

CREATE TABLE products (
    id         INT UNSIGNED      NOT NULL AUTO_INCREMENT PRIMARY KEY,
    sku        VARCHAR(32)       NOT NULL,
    name       VARCHAR(200)      NOT NULL,                   -- some names contain emoji
    price      DECIMAL(10,2)     NOT NULL,
    stock      SMALLINT UNSIGNED NOT NULL,                   -- 0..65535, too big for PostgreSQL smallint
    attributes JSON              NULL,
    UNIQUE KEY uq_products_sku (sku)
) ENGINE=InnoDB;

CREATE TABLE orders (
    id         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
    user_id    INT UNSIGNED    NOT NULL,
    status     ENUM('pending','paid','shipped','delivered','cancelled') NOT NULL DEFAULT 'pending',
    total      DECIMAL(12,2)   NOT NULL,
    is_gift    TINYINT(1)      NOT NULL DEFAULT 0,
    created_at DATETIME        NOT NULL,
    updated_at TIMESTAMP       NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY idx_orders_user_created (user_id, created_at),
    CONSTRAINT fk_orders_user FOREIGN KEY (user_id) REFERENCES users (id)
) ENGINE=InnoDB;

CREATE TABLE order_items (
    id         BIGINT UNSIGNED  NOT NULL AUTO_INCREMENT PRIMARY KEY,
    order_id   BIGINT UNSIGNED  NOT NULL,
    product_id INT UNSIGNED     NOT NULL,
    quantity   TINYINT UNSIGNED NOT NULL,
    unit_price DECIMAL(10,2)    NOT NULL,
    KEY idx_items_order (order_id),
    CONSTRAINT fk_items_order   FOREIGN KEY (order_id)   REFERENCES orders (id),
    CONSTRAINT fk_items_product FOREIGN KEY (product_id) REFERENCES products (id)
) ENGINE=InnoDB;
