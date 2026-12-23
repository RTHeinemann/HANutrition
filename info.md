# HANutrition 🍎

Nutrition diary for Home Assistant — local, multi-user, and agent-ready
via WebSocket API and MCP adapter.

## Features

- **Diary**: breakfast, lunch, dinner and snacks; compact meal cards with
  ring diagrams showing each meal's share of the day
- **Foods**: private foods with immutable revisions, portions, aliases,
  favorites, images and archiving
- **Nutrients**: macros plus extras (fiber, sugars, salt, sodium, alcohol
  in g/100 ml with % vol display, vitamins, minerals); estimated values
  always marked with a method
- **Recipes**: combine several foods into a recipe and book it in one step
- **Units**: basis in grams or milliliters (drinks)
- **Multi-User**: per-user lanes with Auto-Trust on first write, scoped
  access control
- **Agents**: versioned WebSocket API and a separate MCP stdio adapter
  with 13 tools

## Installation

### Via HACS (recommended)

1. Open HACS in Home Assistant
2. Click "Integrations"
3. Click "Explore & Add Repositories"
4. Add `https://github.com/RTHeinemann/HANutrition` as custom repository
   (category: Integration)
5. Click "Download"
6. Restart Home Assistant
7. Go to Settings → Devices & Services → Add Integration
8. Search for "HANutrition" and configure

### Manual Installation

1. Copy the `custom_components/hanutrition` folder to your Home Assistant
   `custom_components` directory
2. Restart Home Assistant
3. Go to Settings → Devices & Services → Add Integration → HANutrition
