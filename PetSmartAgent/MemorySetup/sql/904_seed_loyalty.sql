-- Demo data for loyalty, tied to the household seeded in 900_seed_example.sql
-- (treats_loyalty_id = 'demo-hh-9182'). Delete this file (or truncate the
-- tables) if you don't want demo rows.

INSERT INTO loyalty.accounts (household_id, points_balance, lifetime_points_earned, lifetime_points_redeemed, tier_name) VALUES
  ('11111111-1111-1111-1111-111111111111', 1850, 2350, 500, 'standard');

INSERT INTO loyalty.redemptions (household_id, points_redeemed, reward_description, reference, status, redeemed_at) VALUES
  ('11111111-1111-1111-1111-111111111111', 500, '$5 off next Autoship order',
   '{"discount_code": "TREATS5OFF", "order_id": "c0000000-0000-0000-0000-000000000201"}'::jsonb,
   'fulfilled', now() - interval '9 days');
