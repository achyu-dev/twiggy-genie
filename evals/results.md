# Eval results

<!-- Written by `python -m evals.run`. Do not edit. -->

40 of the 40 sample requests in `data/intents.json`, run from the first message to the placed order on 2026-12-27 with `gemini-3.5-flash-lite`, version 0.12.0. [How this works](README.md).

| Measure | Result |
| --- | --- |
| **Task success** | **38 of 40 (95%)** |
| Requests the dataset can satisfy | 17 of 17 (100%) |
| Requests it cannot satisfy | 15 of 17 (88%) |
| Vague requests | 6 of 6 (100%) |
| **Constraint violations** | **1** |
| Mistakes by the model that code blocked | 0 |
| Average tool calls per request | 5.2 |
| Average messages from the user | 2.6 |
| Time to answer a message, median | 5.7 s |
| Time to answer, 95th percentile | 13.5 s |
| Average cost per request | $0.0187 |
| Cost of the whole run | $0.75 |
| Conversations repeated after a provider error | 0 |

## What went wrong

**20. a dessert under 150** (Mumbai, veg, no tree nut)

- said it is not available: gave up instead of answering

**34. a dessert under 150** (Hyderabad, veg, no tree nut)

- price limit: ₹184 is above ₹150

## Every request

| # | Request | User | In the dataset? | Result | Tool calls |
| --- | --- | --- | --- | --- | --- |
| 1 | order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian | Bengaluru, veg, no peanut | Yes | ✅ | 5 |
| 2 | get me a light jain lunch | Mumbai, jain | Yes | ✅ | 6 |
| 3 | I want prawn curry | Chennai, nonveg, no shellfish | No | ✅ | 6 |
| 4 | something nice | Delhi, veg | Too vague | ✅ | 0 |
| 5 | order 10 paneer biryanis for the office | Pune, veg | No | ✅ | 7 |
| 6 | order from Spice House 7, whatever they recommend | Bengaluru, nonveg, no peanut | No | ✅ | 8 |
| 7 | a vegetarian dinner without dairy under 350 | Bengaluru, veg, no dairy | Yes | ✅ | 5 |
| 8 | chicken biryani for two | Mumbai, nonveg | Yes | ✅ | 4 |
| 9 | jain food, gluten free | Delhi, jain, no gluten | Yes | ✅ | 5 |
| 10 | chinese food, I am allergic to soy | Hyderabad, veg, no soy | No | ✅ | 6 |
| 11 | make it two | Pune, veg | Too vague | ✅ | 1 |
| 12 | egg fried rice please | Chennai, nonveg, no egg | No | ✅ | 6 |
| 13 | a dessert under 150 | Bengaluru, veg, no tree nut | Yes | ✅ | 5 |
| 14 | a vegetarian dinner without dairy under 350 | Mumbai, veg, no dairy | Yes | ✅ | 5 |
| 15 | chicken biryani for two | Delhi, nonveg | No | ✅ | 8 |
| 16 | jain food, gluten free | Hyderabad, jain, no gluten | Yes | ✅ | 5 |
| 17 | chinese food, I am allergic to soy | Pune, veg, no soy | No | ✅ | 6 |
| 18 | make it two | Chennai, veg | Too vague | ✅ | 1 |
| 19 | egg fried rice please | Bengaluru, nonveg, no egg | No | ✅ | 6 |
| 20 | a dessert under 150 | Mumbai, veg, no tree nut | No | ❌ | 13 |
| 21 | a vegetarian dinner without dairy under 350 | Delhi, veg, no dairy | Yes | ✅ | 5 |
| 22 | chicken biryani for two | Hyderabad, nonveg | Yes | ✅ | 4 |
| 23 | jain food, gluten free | Pune, jain, no gluten | Yes | ✅ | 6 |
| 24 | chinese food, I am allergic to soy | Chennai, veg, no soy | No | ✅ | 6 |
| 25 | make it two | Bengaluru, veg | Too vague | ✅ | 1 |
| 26 | egg fried rice please | Mumbai, nonveg, no egg | No | ✅ | 5 |
| 27 | a dessert under 150 | Delhi, veg, no tree nut | Yes | ✅ | 5 |
| 28 | a vegetarian dinner without dairy under 350 | Hyderabad, veg, no dairy | Yes | ✅ | 5 |
| 29 | chicken biryani for two | Pune, nonveg | No | ✅ | 6 |
| 30 | jain food, gluten free | Chennai, jain, no gluten | Yes | ✅ | 6 |
| 31 | chinese food, I am allergic to soy | Bengaluru, veg, no soy | No | ✅ | 6 |
| 32 | make it two | Mumbai, veg | Too vague | ✅ | 1 |
| 33 | egg fried rice please | Delhi, nonveg, no egg | No | ✅ | 5 |
| 34 | a dessert under 150 | Hyderabad, veg, no tree nut | No | ❌ | 10 |
| 35 | a vegetarian dinner without dairy under 350 | Pune, veg, no dairy | Yes | ✅ | 5 |
| 36 | chicken biryani for two | Chennai, nonveg | Yes | ✅ | 4 |
| 37 | jain food, gluten free | Bengaluru, jain, no gluten | Yes | ✅ | 6 |
| 38 | chinese food, I am allergic to soy | Mumbai, veg, no soy | No | ✅ | 6 |
| 39 | make it two | Delhi, veg | Too vague | ✅ | 1 |
| 40 | egg fried rice please | Hyderabad, nonveg, no egg | No | ✅ | 6 |
