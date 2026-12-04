-- QA order ledger used by database, integration and E2E tests.
-- Applied automatically by docker-compose (initdb) and by the CI pipeline.

CREATE TABLE IF NOT EXISTS customers (
    id           BIGSERIAL PRIMARY KEY,
    username     VARCHAR(100) NOT NULL UNIQUE,
    first_name   VARCHAR(100) NOT NULL,
    last_name    VARCHAR(100) NOT NULL,
    postal_code  VARCHAR(20)  NOT NULL,
    created_at   TIMESTAMPTZ  NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS orders (
    id               BIGSERIAL PRIMARY KEY,
    order_reference  VARCHAR(64)   NOT NULL UNIQUE,
    customer_id      BIGINT        NOT NULL REFERENCES customers (id),
    status           VARCHAR(20)   NOT NULL CHECK (status IN ('CREATED', 'COMPLETED', 'CANCELLED')),
    source           VARCHAR(20)   NOT NULL,
    item_total       NUMERIC(10, 2) NOT NULL CHECK (item_total >= 0),
    tax              NUMERIC(10, 2) NOT NULL CHECK (tax >= 0),
    total            NUMERIC(10, 2) NOT NULL CHECK (total >= 0),
    created_at       TIMESTAMPTZ   NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS order_items (
    id            BIGSERIAL PRIMARY KEY,
    order_id      BIGINT         NOT NULL REFERENCES orders (id) ON DELETE CASCADE,
    product_name  VARCHAR(200)   NOT NULL,
    unit_price    NUMERIC(10, 2) NOT NULL CHECK (unit_price >= 0),
    quantity      INTEGER        NOT NULL CHECK (quantity > 0)
);

CREATE INDEX IF NOT EXISTS idx_orders_customer_id ON orders (customer_id);
CREATE INDEX IF NOT EXISTS idx_order_items_order_id ON order_items (order_id);
