from triggers.base import Trigger

# Illustrative only — per Pet Family Docs/inner-loop/04 - Iteration and
# Long-Running Workflows.md ("Monthly Restock", "Grooming Day"). No real
# scheduler is wired up here; this just proves the mechanism (a goal can
# come from a named routine, not a chat message) so whatever scheduler you
# pick later (cron, APScheduler, a cloud scheduler) only needs to build a
# Trigger and call InnerLoop.run(trigger) — nothing in the loop itself
# changes. Add new routines here as they're actually needed.
ROUTINES = {
    "monthly_restock": "Check food levels for all pets in this household and top off any Autoship order running low.",
    "grooming_day": "Book each pet's usual grooming appointment for this month and remind the owner.",
}


def from_scheduled_routine(routine_name: str, household_id: str) -> Trigger:
    goal_text = ROUTINES.get(routine_name)
    if not goal_text:
        raise KeyError(f"Unknown scheduled routine '{routine_name}' — add it to triggers/scheduled.py ROUTINES")
    return Trigger(type="scheduled", household_id=household_id, goal_text=goal_text, source=routine_name)
