# OculUS Tool Registry

Daftar resmi tool yang tersedia untuk `oculus` dan `oculus-server`.

## Session Control
- `ping`
- `status`
- `reset_page`
- `shutdown` (server mode)
- `batch` / `run_steps` / `run_workflow`
- `generate_report`

## Navigation
- `open_url`
- `maps_and_wait`
- `wait_for`
- `get_page_info`

## Visual & Layout
- `capture_annotated_screenshot`
- `capture_full_page_screenshot`
- `screenshot`
- `get_element_bounding_box`
- `check_element_visibility`

## Discovery & Targeting
- `list_elements`
- `extract_text`
- `get_simplified_accessibility_tree`
- `get_element_attributes`

## Interaction
- `click_element`
- `click_by_visual_id`
- `click_by_text`
- `type_text`
- `press_key`
- `select_option`
- `fill_form_and_submit`
- `hover_and_wait`

## Debugging
- `extract_laravel_ignition`
- `extract_flash_messages`
- `get_browser_console_logs`
- `get_failed_network_requests`

## Assertions
- `assert_state` (URL/class active/element appears-or-not)

## Notes
- Tool names sensitif pada nama; gunakan persis seperti di atas.
- Untuk kebutuhan multi-step, gunakan `batch` agar state browser tidak putus.
- Untuk aturan operasional ketat, lihat `oculus help`.
