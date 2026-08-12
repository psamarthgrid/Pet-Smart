-- Food orders domain. See ../schema-design-orders-salon-petshotel.md §1.

CREATE SCHEMA IF NOT EXISTS food_orders;

CREATE TABLE food_orders.customers (
  customer_id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  household_id             UUID NOT NULL UNIQUE REFERENCES public.households(household_id) ON DELETE CASCADE,
  full_name                TEXT,
  email                    TEXT,
  phone                    TEXT,
  shipping_addresses       JSONB NOT NULL DEFAULT '[]'::jsonb,
  default_payment_method   JSONB NOT NULL DEFAULT '{}'::jsonb,   -- tokenized reference only
  created_at               TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at               TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE food_orders.products (
  product_id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  sku                      TEXT NOT NULL UNIQUE,
  name                     TEXT NOT NULL,
  brand                    TEXT,
  category                 TEXT,     -- 'food' | 'treat' | 'supplement' | ...
  species_compatibility    TEXT[],   -- {'dog','cat',...}
  description              TEXT,
  price                    NUMERIC(10, 2) NOT NULL,
  currency                 TEXT NOT NULL DEFAULT 'USD',
  attributes               JSONB NOT NULL DEFAULT '{}'::jsonb,   -- e.g. {"grain_free": true, "weight_options": ["4lb","24lb"]}
  is_active                BOOLEAN NOT NULL DEFAULT true,
  created_at               TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at               TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_products_category ON food_orders.products(category);

-- Semantic search over product text (description, title, ...).
-- vector(1536) matches public.memory_embeddings — see design doc.
CREATE TABLE food_orders.product_embeddings (
  id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  product_id   UUID NOT NULL REFERENCES food_orders.products(product_id) ON DELETE CASCADE,
  source_text  TEXT NOT NULL,
  metadata     JSONB NOT NULL DEFAULT '{}'::jsonb,
  embedding    vector(1536) NOT NULL,
  created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_product_embeddings_product_id ON food_orders.product_embeddings(product_id);
CREATE INDEX idx_product_embeddings_hnsw ON food_orders.product_embeddings USING hnsw (embedding vector_cosine_ops);

CREATE TABLE food_orders.orders (
  order_id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  household_id             UUID NOT NULL REFERENCES public.households(household_id) ON DELETE CASCADE,
  customer_id              UUID NOT NULL REFERENCES food_orders.customers(customer_id) ON DELETE CASCADE,
  pet_id                   UUID REFERENCES public.pets(pet_id) ON DELETE SET NULL,
  order_type               TEXT NOT NULL DEFAULT 'one_time',   -- 'one_time' | 'autoship'
  autoship_id              TEXT,   -- free-text link to public.pet_subscriptions.autoship_id, see design doc open questions
  status                   TEXT NOT NULL DEFAULT 'placed',     -- 'placed'|'processing'|'shipped'|'delivered'|'cancelled'|'returned'
  shipping_address         JSONB NOT NULL DEFAULT '{}'::jsonb,
  payment_method           JSONB NOT NULL DEFAULT '{}'::jsonb,
  subtotal                 NUMERIC(10, 2) NOT NULL DEFAULT 0,
  total_amount             NUMERIC(10, 2) NOT NULL DEFAULT 0,
  currency                 TEXT NOT NULL DEFAULT 'USD',
  placed_at                TIMESTAMPTZ NOT NULL DEFAULT now(),
  expected_delivery_date   DATE,
  delivered_at             TIMESTAMPTZ,
  created_at               TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at               TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_orders_household_id ON food_orders.orders(household_id);
CREATE INDEX idx_orders_pet_id ON food_orders.orders(pet_id);
CREATE INDEX idx_orders_status ON food_orders.orders(status);

CREATE TABLE food_orders.order_items (
  order_item_id  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  order_id       UUID NOT NULL REFERENCES food_orders.orders(order_id) ON DELETE CASCADE,
  product_id     UUID NOT NULL REFERENCES food_orders.products(product_id),
  quantity       INTEGER NOT NULL DEFAULT 1 CHECK (quantity > 0),
  unit_price     NUMERIC(10, 2) NOT NULL,
  line_total     NUMERIC(10, 2) NOT NULL
);
CREATE INDEX idx_order_items_order_id ON food_orders.order_items(order_id);
CREATE INDEX idx_order_items_product_id ON food_orders.order_items(product_id);
