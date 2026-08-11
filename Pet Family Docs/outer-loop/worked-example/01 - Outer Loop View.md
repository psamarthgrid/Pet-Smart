# The Outer Loop — Worked Example

Same request as the inner-loop worked example — but this time, narrated from the outer loop's point of view: what gets checked, and by which of the six pieces, at each moment.

---

**The request:**
> "Get us ready for the trip next week — Bella and Max."

---

**1. Before anything else — identity check**
Silently, before any lookup happens, the system confirms this session really belongs to this household. Nothing downstream runs otherwise.

**2. Registry check**
The three tools the inner loop wants to use — reorder food, hold boarding, pull the vaccine record — get checked against the registry: is this session actually allowed to call these? Yes, all three are within scope for a pet parent.

**3. Policy engine checks each action**
- Reorder food ($86) → crosses the approval threshold
- Hold boarding → no threshold crossed, proceeds
- Pull vaccine record → read-only, nothing to approve

**4. Human approval gate**
Only the $86 action pauses. The person is asked once: *"Confirm the $86 Autoship top-off?"* Nothing fires until they answer.

**5. Skill check, applied automatically**
If "Bella = grain-free" already existed as a saved skill, it would silently apply right here — making sure the reorder can't substitute a grain product, without anyone having to ask again.

**6. The person approves — the charge fires**
Only now does the $86 actually go through.

**7. Observability logs each action separately**
Three log entries, not one: the reorder, the boarding hold, and the vaccine pull — each independently recorded.

**8. If something needs undoing later**
Only the reorder, say, could be individually rolled back — the boarding hold and the vaccine pull would stay exactly as they are.

---

**The takeaway:** every one of the six governance pieces touched this single request — quietly, in the background, in under a second for most of them — and the person only ever noticed one moment where they were actually asked something.
