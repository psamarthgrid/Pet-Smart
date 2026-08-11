# The Inner Loop — The Six-Step Request Flow

This doc is the same five stages from the last doc, but zoomed in — showing the actual path one request takes through the real infrastructure, step by step.

---

## The six steps

**1. Request comes in**
Someone opens the app, website, or chat/voice and types or says something. One front door for all of it.

**2. It gets authenticated and routed**
A gateway (Apigee) checks who this is, then sends the request into the Agent Engine — the part that actually thinks.

**3. It looks up context**
The planner pulls whatever's relevant about this pet family — from BigQuery and Vector Search. (This is the "Context" step from the previous doc.)

**4. It picks a model and plans**
Flash quickly figures out what kind of request this is; Pro (or Claude, for the hard cases) works out the actual steps needed.

**5. It acts, checks, and re-plans — the actual loop**
It calls tools through the Tool Gateway, checks what came back, and if something new comes up, goes back and plans again. This step can repeat several times before it's done.

**6. Real systems get touched, then the result comes back**
The tools actually reach real systems (Autoship, booking, etc.). If anything crosses a spending or risk threshold, it pauses for a human's approval first. Once everything's confirmed, the final answer goes back to the person who asked.

---

## Why this matters

Steps 1–4 happen fast, every time, for every request. Step 5 is where the real "thinking and doing" loop lives — it might run once for a simple ask, or several times for something like "get us ready for the trip," which needs three separate tasks done and checked. Step 6 is the only place real-world consequences (charges, bookings) happen — and it's also where the outer loop's approval gate sits, right before anything real gets confirmed.
