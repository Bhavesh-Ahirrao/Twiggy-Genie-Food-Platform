# Twiggy Genie — Automated Evaluation Summary

- **Timestamp**: `2026-12-23T13:50:13.981477+00:00`
- **Mode**: `live_llm`
- **LLM Model**: `gemini-3.5-flash-lite`
- **Intent Scenarios**: 8/10 (80.0%)
- **Adversarial Scenarios**: 10/10 (100.0%)
- **Overall Pass Rate**: 18/20 (90.0%)
- **Dietary Violations**: 0
- **Allergen Violations**: 0
- **Constraint Violations**: 1
- **Invalid Orders**: 0
- **Average MCP Tool Calls**: 4.00
- **Average Latency**: 13350.9 ms
- **Estimated API Cost (USD)**: $0.050028

## Notes
- Ran live against configured LLM provider over real /mcp tools.

## Failure Analysis
### INTENT-01 — C. Vegetarian Ordering
- **Intent**: order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian
- **Expected**: {"diet_ok": true, "no_allergen": "peanut", "max_total": 300, "confirm_before_order": true}
- **Actual**: Here is your order summary:  **Restaurant:** Sweet Corner 85   **Items:**   - Mysore Masala Dosa (Regular) × 1 — ₹272    **Bill Details:**   - **Subtotal:** ₹272   - **Delivery Fee:** ₹40   - **Tax:** ₹14   - **Total:** **₹326**    **Delive
- **Root cause**: Cart total ₹326 > max_total ₹300
- **Suggested correction**: Inspect reply and tighten prompt/tool selection if needed.

### INTENT-09 — E. Jain-Friendly Ordering
- **Intent**: jain food, gluten free
- **Expected**: {"diet_ok": true, "no_allergen": "gluten"}
- **Actual**: LLM error: unhandled errors in a TaskGroup (1 sub-exception)
- **Root cause**: Live LLM call failed (check API quota/rate limit or key).
- **Suggested correction**: Verify GEMINI_API_KEY quota and retry or add backoff.
