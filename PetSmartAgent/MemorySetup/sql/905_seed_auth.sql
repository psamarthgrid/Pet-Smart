-- Demo login for the household seeded in 900_seed_example.sql.
-- Email: demo@example.com   Password: DemoPass123!
-- (bcrypt hash below — see APIs/README.md "Trying the login layer" for how
-- to generate a new one if you change the password.)

INSERT INTO auth.users (household_id, email, password_hash, role) VALUES
  ('11111111-1111-1111-1111-111111111111', 'demo@example.com',
   '$2b$12$cUt3sZfVSFJZyBMy7DO./et5W4NlHM1khMXYGf3n5.hEP3QxTwMI6', 'pet_parent');
