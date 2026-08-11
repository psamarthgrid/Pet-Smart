# Pet Family Agent — Field & Tool Name Reference

**Note on sourcing:** same caveat as the rest of this folder — the source deck doesn't enumerate an actual field or tool list. This is a working reference compiled from our conversation, meant to be a naming/scoping starting point, not a finalized spec. See `Pet Family - Tool & Memory Design Framework.md` in this same folder for *why* each item is dedicated vs. generic.

---

## Fields

### Household level

- `household_id`, `treats_loyalty_id`
- Contact info (name, email, phone)
- Payment methods (tokenized reference only)
- Preferred store / service location
- Channel & notification preferences (app/web/chat/voice)
- Household-level skills (e.g. "ask before any charge over $50")

### Pet level — structured / dedicated (safety, money, or ops consequence)

- Basic profile: name, species, breed, DOB/age, weight, sex, spay/neuter status, microchip ID
- Allergies / dietary restrictions
- Medical conditions (diabetes, arthritis, chronic conditions)
- Medications & dosages
- Vaccine / health records (read-only, from vet partner)
- Behavioral/safety flags ("reactive to other dogs," "bites when nail-trimmed") — safety-critical for groomers/boarding staff, not a "like"
- Mobility/accessibility needs
- Dietary preference (current brand/flavor/formula) — gray area; dedicated if it drives Autoship reorders
- Active subscriptions (Autoship IDs, next-ship date)
- Boarding preferences (preferred suite, anxiety notes)
- Grooming preferences (preferred groomer, style, frequency)
- Booking history (past grooming/boarding)
- Insurance info, if applicable

### Pet level — generic bucket (low-stakes, descriptive)

- Likes / favorite toys / favorite treats
- Dislikes (baths, thunder, nail trims)
- Personality notes ("shy," "energetic," "loves other dogs")
- Nicknames

---

## Tools — grouped by domain

**Profile & allergy**
- `get_pet_profile`, `update_pet_profile`
- `get_pet_allergies`, `add_pet_allergy`
- `get_pet_medical_conditions`, `add_pet_medical_condition`
- `get_pet_medications`, `add_pet_medication`
- `get_pet_behavioral_flags`, `add_pet_behavioral_flag`

**Vet / health (mostly read-only)**
- `get_pet_vaccine_records`
- `get_vet_partner_contact`

**Autoship / subscriptions**
- `get_pet_active_subscriptions`
- `expedite_autoship_order`
- `pause_autoship_subscription`
- `update_dietary_preference`

**Boarding**
- `get_pet_boarding_preferences`, `update_boarding_preferences`
- `hold_boarding_slot`, `cancel_boarding_hold`
- `get_pet_booking_history`

**Grooming**
- `get_pet_grooming_preferences`
- `book_grooming_appointment`, `reschedule_grooming_appointment`, `cancel_grooming_appointment`

**Loyalty / Treats**
- `get_treats_points_balance`
- `redeem_treats_points`

**Generic / soft attributes**
- `get_pet_attributes` (category param — likes, dislikes, notes)
- `set_pet_attribute`

**Semantic / memory**
- `search_pet_memory` (Vector Search wrapper — "anything related to X")

**Skills (governance mechanism)**
- `teach_skill`
- `list_skills`
- `revoke_skill`
- `update_skill`

**Outer-loop / governance** (mostly enforced automatically rather than agent-invoked, but named here as concepts)
- `check_policy_threshold`
- `request_human_approval`
- `log_action` / `rollback_action` / `replay_session`
