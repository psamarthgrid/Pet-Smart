-- Risk class per MCP tool (../../MCP/app/tools/*.py) and the demo
-- household's policy thresholds. See ../../GATEWAY.md.
--
-- Assignment follows Pet Family Docs/outer-loop/gateway/02 - Risk Class:
-- read_only tools skip the policy check entirely; write_low_risk tools are
-- validated but never threshold-checked; write_operational tools have no
-- monetary amount in this system's schema, so nothing to threshold-check
-- either (see GATEWAY.md for the one place this diverges from the docs'
-- $86 Autoship example — our expedite_autoship_order has no charge amount
-- in the schema as built); write_financial tools always get checked
-- against the household's threshold.

INSERT INTO gateway.household_policy (household_id) VALUES
  ('11111111-1111-1111-1111-111111111111');

INSERT INTO gateway.tool_risk_classes (tool_name, risk_class) VALUES
  -- read_only
  ('resolve_household', 'read_only'),
  ('get_household_pets', 'read_only'),
  ('get_pet_profile', 'read_only'),
  ('get_pet_allergies', 'read_only'),
  ('get_pet_medical_conditions', 'read_only'),
  ('get_pet_medications', 'read_only'),
  ('get_pet_behavioral_flags', 'read_only'),
  ('get_pet_vaccine_records', 'read_only'),
  ('get_pet_boarding_preferences', 'read_only'),
  ('get_pet_grooming_preferences', 'read_only'),
  ('get_pet_active_subscriptions', 'read_only'),
  ('get_pet_attributes', 'read_only'),
  ('get_pet_booking_history', 'read_only'),
  ('get_pet_grooming_appointments', 'read_only'),
  ('get_pet_boarding_reservations', 'read_only'),
  ('search_pet_memory', 'read_only'),
  ('search_products', 'read_only'),
  ('get_pet_food_orders', 'read_only'),
  ('get_grooming_services', 'read_only'),
  ('search_grooming_services', 'read_only'),
  ('get_grooming_availability', 'read_only'),
  ('get_boarding_packages', 'read_only'),
  ('search_boarding_packages', 'read_only'),
  ('get_boarding_availability', 'read_only'),
  ('get_treats_points_balance', 'read_only'),

  -- write_low_risk — validated (e.g. taxonomy/shape), never threshold-checked
  ('update_pet_profile', 'write_low_risk'),
  ('add_pet_allergy', 'write_low_risk'),
  ('add_pet_medical_condition', 'write_low_risk'),
  ('add_pet_medication', 'write_low_risk'),
  ('add_pet_behavioral_flag', 'write_low_risk'),
  ('update_boarding_preferences', 'write_low_risk'),
  ('update_grooming_preferences', 'write_low_risk'),
  ('set_pet_attribute', 'write_low_risk'),
  ('add_pet_memory', 'write_low_risk'),
  ('update_dietary_preference', 'write_low_risk'),

  -- write_operational — real actions, but no monetary amount in our schema
  ('expedite_autoship_order', 'write_operational'),
  ('pause_autoship_subscription', 'write_operational'),
  ('cancel_grooming_appointment', 'write_operational'),
  ('cancel_boarding_hold', 'write_operational'),
  ('reschedule_grooming_appointment', 'write_operational'),

  -- write_financial — always checked against the household's threshold
  ('book_grooming_appointment', 'write_financial'),
  ('hold_boarding_slot', 'write_financial'),
  ('redeem_treats_points', 'write_financial');
