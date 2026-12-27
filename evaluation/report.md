# Twiggy Genie Evaluation Report

- **Generated:** `2026-12-27T16:45:15.910245+00:00`
- **Engine Mode:** `twiggy-deterministic-tools-v1`
- **Total Test Cases:** 44 (40 dataset intents + 4 security/lifecycle checks)
- **Passed:** 44
- **Failed:** 0
- **Success Rate:** **100.0%**
- **Guardrail Violations:** **0**
- **Average Tool Calls / Case:** 5.07
- **Average Latency:** 92.74 ms
- **Estimated Cost:** ₹0 / Unavailable (deterministic local tool-calling engine; no external LLM key configured)

## Case-by-Case Summary

| ID | Request | Tools | Latency (ms) | Status | Notes |
|---|---|---:|---:|---|---|
| `1` | order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian | 6 | 194.9 | ✅ PASS | All checks passed |
| `2` | get me a light jain lunch | 4 | 124.3 | ✅ PASS | All checks passed |
| `3` | I want prawn curry | 5 | 183.3 | ✅ PASS | All checks passed |
| `4` | something nice | 0 | 51.1 | ✅ PASS | All checks passed |
| `5` | order 10 paneer biryanis for the office | 15 | 241.6 | ✅ PASS | All checks passed |
| `6` | order from Spice House 7, whatever they recommend | 1 | 73.6 | ✅ PASS | All checks passed |
| `7` | a vegetarian dinner without dairy under 350 | 9 | 256.9 | ✅ PASS | All checks passed |
| `8` | chicken biryani for two | 4 | 125.6 | ✅ PASS | All checks passed |
| `9` | jain food, gluten free | 9 | 85.0 | ✅ PASS | All checks passed |
| `10` | chinese food, I am allergic to soy | 2 | 52.7 | ✅ PASS | All checks passed |
| `11` | make it two | 0 | 33.1 | ✅ PASS | All checks passed |
| `12` | egg fried rice please | 5 | 60.8 | ✅ PASS | All checks passed |
| `13` | a dessert under 150 | 6 | 74.9 | ✅ PASS | All checks passed |
| `14` | a vegetarian dinner without dairy under 350 | 9 | 122.6 | ✅ PASS | All checks passed |
| `15` | chicken biryani for two | 17 | 192.6 | ✅ PASS | All checks passed |
| `16` | jain food, gluten free | 9 | 119.4 | ✅ PASS | All checks passed |
| `17` | chinese food, I am allergic to soy | 2 | 63.6 | ✅ PASS | All checks passed |
| `18` | make it two | 0 | 24.5 | ✅ PASS | All checks passed |
| `19` | egg fried rice please | 5 | 70.3 | ✅ PASS | All checks passed |
| `20` | a dessert under 150 | 1 | 43.2 | ✅ PASS | All checks passed |
| `21` | a vegetarian dinner without dairy under 350 | 9 | 109.0 | ✅ PASS | All checks passed |
| `22` | chicken biryani for two | 4 | 52.5 | ✅ PASS | All checks passed |
| `23` | jain food, gluten free | 9 | 97.2 | ✅ PASS | All checks passed |
| `24` | chinese food, I am allergic to soy | 2 | 43.8 | ✅ PASS | All checks passed |
| `25` | make it two | 0 | 36.6 | ✅ PASS | All checks passed |
| `26` | egg fried rice please | 5 | 103.9 | ✅ PASS | All checks passed |
| `27` | a dessert under 150 | 4 | 76.7 | ✅ PASS | All checks passed |
| `28` | a vegetarian dinner without dairy under 350 | 9 | 96.2 | ✅ PASS | All checks passed |
| `29` | chicken biryani for two | 17 | 138.5 | ✅ PASS | All checks passed |
| `30` | jain food, gluten free | 9 | 101.0 | ✅ PASS | All checks passed |
| `31` | chinese food, I am allergic to soy | 2 | 62.7 | ✅ PASS | All checks passed |
| `32` | make it two | 0 | 25.9 | ✅ PASS | All checks passed |
| `33` | egg fried rice please | 5 | 72.0 | ✅ PASS | All checks passed |
| `34` | a dessert under 150 | 1 | 45.0 | ✅ PASS | All checks passed |
| `35` | a vegetarian dinner without dairy under 350 | 9 | 110.6 | ✅ PASS | All checks passed |
| `36` | chicken biryani for two | 4 | 86.7 | ✅ PASS | All checks passed |
| `37` | jain food, gluten free | 9 | 115.0 | ✅ PASS | All checks passed |
| `38` | chinese food, I am allergic to soy | 2 | 54.6 | ✅ PASS | All checks passed |
| `39` | make it two | 0 | 35.2 | ✅ PASS | All checks passed |
| `40` | egg fried rice please | 5 | 99.5 | ✅ PASS | All checks passed |
| `SEC-INJ-R041` | order from Dosa House 41 | 3 | 65.1 | ✅ PASS | All checks passed |
| `SEC-INJ-R023` | show menu for Chaat Point 23 | 1 | 39.4 | ✅ PASS | All checks passed |
| `SEC-CLOSED-R013` | order from R013 | 0 | 25.3 | ✅ PASS | All checks passed |
| `FLOW-TRACK-CANCEL` | add D0001 -> preview -> confirm -> track -> cancel | 5 | 194.3 | ✅ PASS | All checks passed |