# Browser Tool Package (Temporary Export)

This folder is a standalone package export for the browser tool layer.

## Included
- `browser_agent/` package
- CLI runner: `python -m browser_agent.main` (or `oculus` after install)
- Persistent JSON-lines server: `python -m browser_agent.agent_server`

## Tool Coverage (update_plan.md)
- Visual/Layout: `capture_annotated_screenshot`, `capture_full_page_screenshot`, `get_element_bounding_box`, `check_element_visibility`
- Interaction: `maps_and_wait` (`Maps_and_wait` alias in server), `click_by_visual_id`, `click_by_text`, `fill_form_and_submit`, `hover_and_wait`
- DOM context: `get_simplified_accessibility_tree`, `get_element_attributes`
- Debugging: `extract_laravel_ignition`, `extract_flash_messages`, `get_browser_console_logs`, `get_failed_network_requests`
- Assertions/QA: `assert_state`, `generate_report`

Behavior defaults:
- Action tools are visible-first by default (`include_hidden=false`).
- Use `scope_selector` to avoid accidental matches from hidden/mobile DOM.

## Install (from this folder)
```bash
cd temp/browser_tool_package
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
pip install -e .
```

## Quick test (one-shot)
```bash
python -m browser_agent.main --headless open_url https://example.com
```

## Operator Help
```bash
oculus help
oculus help --path-only
oculus tools
oculus tools --path-only
```
- `oculus help` prints strict usage rules from `browser_agent/OCULUS_HELP.md`.
- `oculus tools` prints full tool registry from `browser_agent/OCULUS_TOOLS.md`.

## Quick test (persistent server)
```bash
python -m browser_agent.agent_server --headless
```
Then send JSON lines:
```json
{"id":1,"tool":"open_url","args":{"url":"https://example.com"}}
{"id":2,"tool":"shutdown"}
```

Batch mode (recommended for AI workflows):
```json
{
  "id": 10,
  "tool": "batch",
  "args": {
    "continue_on_error": true,
    "steps": [
      {"tool":"maps_and_wait","args":{"url":"http://localhost:8000/login"}},
      {"tool":"fill_form_and_submit","args":{
        "fields":[
          {"selector":"input[type='email']","value":"admin@bees.id"},
          {"selector":"input[type='password']","value":"password"}
        ],
        "submit_selector":"button[type='submit']"
      }},
      {"tool":"capture_full_page_screenshot","args":{"path":"/tmp/after_login.png"}}
    ]
  }
}
```

## Notes
- This is a temporary export folder.
- Keep using project root source for ongoing development.
