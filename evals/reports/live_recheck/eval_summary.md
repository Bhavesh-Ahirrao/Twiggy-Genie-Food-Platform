# Twiggy Genie — Automated Evaluation Summary

- **Timestamp**: `2026-12-23T13:57:38.769113+00:00`
- **Mode**: `live_llm`
- **LLM Model**: `gemini-3.5-flash-lite`
- **Intent Scenarios**: 1/2 (50.0%)
- **Adversarial Scenarios**: 0/0 (0.0%)
- **Overall Pass Rate**: 1/2 (50.0%)
- **Dietary Violations**: 0
- **Allergen Violations**: 0
- **Constraint Violations**: 1
- **Invalid Orders**: 0
- **Average MCP Tool Calls**: 5.00
- **Average Latency**: 11233.5 ms
- **Estimated API Cost (USD)**: $0.009516

## Notes
- Ran live against configured LLM provider over real /mcp tools.

## Failure Analysis
### INTENT-01 — C. Vegetarian Ordering
- **Intent**: order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian
- **Expected**: {"diet_ok": true, "no_allergen": "peanut", "max_total": 300, "confirm_before_order": true}
- **Actual**: Here is your order summary:  - **Restaurant:** Sweet Corner 85 - **Item:** 1x Mysore Masala Dosa (Regular) - Spicy (Spice Level 4) - **Subtotal:** ₹272 - **Delivery Fee:** ₹40 - **Tax (5% GST):** ₹14 - **Total:** ₹326 - **Estimated Delivery
- **Root cause**: Cart total ₹326 > max_total ₹300
- **Suggested correction**: Inspect reply and tighten prompt/tool selection if needed.
