-- Demo data for food_orders, tied to the household/pets seeded in 900_seed_example.sql.
-- Delete this file (or truncate the tables) if you don't want demo rows.

INSERT INTO food_orders.customers (customer_id, household_id, full_name, email, shipping_addresses)
VALUES (
  'c0000000-0000-0000-0000-000000000001',
  '11111111-1111-1111-1111-111111111111',
  'Demo Household',
  'demo@example.com',
  '[{"label": "home", "line1": "123 Main St", "city": "Bentonville", "state": "AR", "zip": "72712"}]'::jsonb
);

INSERT INTO food_orders.products (product_id, sku, name, brand, category, species_compatibility, description, price, attributes) VALUES
  ('c0000000-0000-0000-0000-000000000101', 'BB-GF-24', 'Blue Buffalo Grain-Free Chicken Formula, 24lb', 'Blue Buffalo', 'food', ARRAY['dog'],
   'Grain-free dry dog food with real chicken as the first ingredient, no corn, wheat, or soy.', 54.99,
   '{"grain_free": true, "weight_options": ["4lb", "24lb"]}'::jsonb),
  ('c0000000-0000-0000-0000-000000000102', 'GB-TR-12', 'Greenies Dental Treats, 12ct', 'Greenies', 'treat', ARRAY['dog'],
   'Dental chew treats that help reduce tartar buildup.', 12.49, '{}'::jsonb);

INSERT INTO food_orders.product_embeddings (product_id, source_text, embedding)
SELECT product_id, description,
       (SELECT array_agg(round((random() * 2 - 1)::numeric, 6)) FROM generate_series(1, 1536))::vector
FROM food_orders.products;

-- Bella's Autoship order, matching her grain-free dietary pref and the
-- active_subscriptions on her core pet record.
INSERT INTO food_orders.orders (order_id, household_id, customer_id, pet_id, order_type, autoship_id, status, total_amount, placed_at, expected_delivery_date)
VALUES (
  'c0000000-0000-0000-0000-000000000201',
  '11111111-1111-1111-1111-111111111111',
  'c0000000-0000-0000-0000-000000000001',
  '22222222-2222-2222-2222-222222222222',
  'autoship',
  'as_bella_001',
  'delivered',
  54.99,
  now() - interval '10 days',
  (now() - interval '3 days')::date
);

INSERT INTO food_orders.order_items (order_id, product_id, quantity, unit_price, line_total)
VALUES (
  'c0000000-0000-0000-0000-000000000201',
  'c0000000-0000-0000-0000-000000000101',
  1, 54.99, 54.99
);
