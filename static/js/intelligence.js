'use strict';
const printButton = document.getElementById('print-report');
if (printButton) printButton.addEventListener('click', () => window.print());
const period = document.getElementById('period');
function updateDateFields() {
  if (!period) return;
  for (const [id, value] of [['ms-month-fields', 'month'], ['ms-date-fields', 'custom']]) {
    const block = document.getElementById(id);
    if (!block) continue;
    const visible = period.value === value;
    block.hidden = !visible;
    for (const field of block.querySelectorAll('input')) { field.disabled = !visible; field.required = visible; }
  }
}
if (period) { period.addEventListener('change', updateDateFields); updateDateFields(); }
// Keep native selects as source of truth and preserve their submitted values.
for (const select of document.querySelectorAll('.ms-report select[multiple]')) {
  const tools = document.createElement('div'); tools.className = 'ms-filter-tools';
  const search = document.createElement('input'); search.type = 'search'; search.placeholder = 'Search options…'; search.setAttribute('aria-label', 'Search ' + select.id); tools.append(search);
  const count = document.createElement('span'); count.className = 'ms-filter-count'; count.setAttribute('aria-live', 'polite');
  function updateCount() { count.textContent = select.selectedOptions.length ? select.selectedOptions.length + ' selected' : 'All (no restriction)'; }
  for (const [label, mode] of [['Select visible', 'visible'], ['Clear selection', 'clear']]) {
    const button = document.createElement('button'); button.type = 'button'; button.textContent = label;
    button.addEventListener('click', () => { for (const o of select.options) { if (mode === 'clear') o.selected = false; else if (!o.hidden) o.selected = true; } updateCount(); }); tools.append(button);
  }
  search.addEventListener('input', () => { const q = search.value.trim().toLowerCase(); for (const o of select.options) o.hidden = !o.selected && !o.textContent.toLowerCase().includes(q); });
  select.addEventListener('change', updateCount); select.before(tools); select.after(count); updateCount();
}
