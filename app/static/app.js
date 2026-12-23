'use strict';
const $ = id => document.getElementById(id);
let incident = null,
  investigation = null,
  offset = 0,
  total = 0,
  poll = null,
  epoch = 0;
const labels = {
  pending: 'Pending',
  running: 'Running',
  awaiting_review: 'Awaiting review',
  approved: 'Approved',
  rejected: 'Rejected',
  failed: 'Failed',
};
function message(text, success = false) {
  $('message').textContent = text;
  $('message').className = success ? 'message success' : 'message';
  $('message').hidden = !text;
}
async function api(path, options = {}) {
  const headers = { ...options.headers };
  if (options.body && !(options.body instanceof FormData)) headers['Content-Type'] = 'application/json';
  const response = await fetch(`/api/v1${path}`, { ...options, headers });
  const data = await response
    .json()
    .catch(() => ({ error: { message: 'The server returned an unreadable response.' } }));
  if (!response.ok) throw new Error(data.error?.message || 'Request failed');
  return data;
}
function safe(handler) {
  return async event => {
    try {
      await handler(event);
    } catch (error) {
      message(error.message);
    }
  };
}
function stopPoll() {
  clearTimeout(poll);
  epoch++;
}
function textNode(tag, text, className) {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}
function showForm() {
  stopPoll();
  incident = null;
  investigation = null;
  $('create-panel').hidden = false;
  $('incident-detail').hidden = true;
  $('report-panel').hidden = true;
  message('');
}
async function loadIncidents() {
  const filter = $('severity-filter').value;
  const page = await api(
    `/incidents?limit=8&offset=${offset}${filter ? '&severity=' + encodeURIComponent(filter) : ''}`,
  );
  total = page.total;
  $('incidents').replaceChildren();
  if (!page.items.length)
    $('incidents').append(
      textNode('p', 'No incidents here yet. Capture your first signal to begin.', 'empty'),
    );
  page.items.forEach(item => {
    const button = textNode('button', '', 'incident-item' + (incident?.id === item.id ? ' selected' : ''));
    button.type = 'button';
    button.append(textNode('strong', item.title), textNode('span', item.service, 'small'));
    const meta = textNode('div', '', 'item-meta');
    meta.append(
      textNode('span', item.severity, 'severity-mark ' + item.severity),
      textNode('span', new Date(item.created_at).toLocaleDateString(), 'small'),
    );
    button.append(meta);
    button.addEventListener(
      'click',
      safe(() => openIncident(item)),
    );
    $('incidents').append(button);
  });
  $('prev').disabled = offset === 0;
  $('next').disabled = offset + 8 >= total;
  $('page-info').textContent = total
    ? `${offset + 1}–${Math.min(offset + 8, total)} of ${total}`
    : '0 incidents';
}
async function openIncident(item) {
  stopPoll();
  incident = item;
  investigation = null;
  $('create-panel').hidden = true;
  $('incident-detail').hidden = false;
  $('report-panel').hidden = true;
  $('incident-title').textContent = item.title;
  $('incident-service').textContent = item.service;
  $('incident-severity').textContent = item.severity;
  $('incident-description').textContent = item.description;
  $('incident-logs').textContent = item.logs;
  await loadHistory();
  await loadIncidents();
}
async function deleteIncident() {
  if (!incident) return;
  const title = incident.title;
  if (
    !window.confirm(`Delete “${title}” and all its investigations and saved history? This cannot be undone.`)
  )
    return;
  $('delete-incident').disabled = true;
  try {
    await api(`/incidents/${incident.id}`, { method: 'DELETE' });
    stopPoll();
    incident = null;
    investigation = null;
    offset = 0;
    $('incident-detail').hidden = true;
    $('report-panel').hidden = true;
    $('create-panel').hidden = false;
    message(`Deleted “${title}” and its investigation history.`, true);
    await loadIncidents();
  } finally {
    $('delete-incident').disabled = false;
  }
}
async function loadHistory() {
  if (!incident) return;
  const selectedIncident = incident.id;
  const rows = await api(`/incidents/${selectedIncident}/investigations`);
  if (incident?.id !== selectedIncident) return;
  $('investigation-history').replaceChildren();
  if (!rows.length) $('investigation-history').append(new Option('No investigations yet', ''));
  rows.forEach(row =>
    $('investigation-history').append(
      new Option(
        `${labels[row.status]} · ${new Date(row.created_at).toLocaleString()} · revision ${row.revision_count}`,
        row.id,
      ),
    ),
  );
  $('investigate').disabled = rows.some(row =>
    ['pending', 'running', 'awaiting_review'].includes(row.status),
  );
  if (rows.length) {
    const chosen = rows.find(row => row.id === investigation?.id) || rows[0];
    $('investigation-history').value = chosen.id;
    showReport(chosen);
  }
}
// Long quotes (often a whole runbook) are shortened, with the full text one click away.
function excerptNode(text, limit = 200) {
  if (text.length <= limit) return textNode('p', text);
  const details = textNode('details', '', 'excerpt');
  details.append(textNode('summary', text.slice(0, limit).trimEnd() + '…  Show full excerpt'), textNode('p', text));
  return details;
}
const shorten = (text, chars) => (text.length > chars ? text.slice(0, chars).trimEnd() + '…' : text);
// Compact by default: the first `limit` items, each cut to `chars`; one button reveals everything.
function section(title, items, limit = 2, chars = 220) {
  const div = textNode('section', '', 'report-section');
  div.append(textNode('h3', title));
  const list = Array.isArray(items) ? items : [items];
  if (!list.length) {
    div.append(textNode('p', 'None established.'));
    return div;
  }
  const body = Array.isArray(items) ? document.createElement('ul') : document.createElement('div');
  const render = expanded => {
    const shown = expanded ? list : list.slice(0, limit);
    body.replaceChildren(
      ...shown.map(item => textNode(Array.isArray(items) ? 'li' : 'p', expanded ? item : shorten(item, chars))),
    );
  };
  render(false);
  div.append(body);
  const hidden = list.length - limit;
  if (hidden > 0 || list.some(item => item.length > chars)) {
    const more = hidden > 0 ? `Show ${hidden} more` : 'Show more';
    const button = textNode('button', more, 'quiet show-more');
    button.type = 'button';
    let expanded = false;
    button.addEventListener('click', () => {
      expanded = !expanded;
      render(expanded);
      button.textContent = expanded ? 'Show less' : more;
    });
    div.append(button);
  }
  return div;
}
function showReport(row) {
  investigation = row;
  $('report-panel').hidden = false;
  $('report-title').textContent = row.report ? 'Findings & next steps' : 'Building the evidence trail';
  $('investigation-status').textContent = labels[row.status] || row.status;
  $('investigation-status').dataset.status = row.status;
  let revision = 0;
  $('status-history').replaceChildren(
    ...row.status_history.map(event =>
      event.feedback
        ? textNode('span', `Revision ${++revision}: ${labels[event.status] || event.status}`, 'revision')
        : textNode('span', labels[event.status] || event.status),
    ),
  );
  const content = $('report-content');
  content.replaceChildren();
  const report = row.report;
  if (report) {
    // Most useful first: what happened, how sure, the likely cause and what to do.
    content.append(
      section('Incident summary', report.incident_summary, 1, 400),
      section(`Confidence: ${report.confidence}`, report.confidence_explanation, 1, 200),
      section('Most likely cause', report.hypotheses, 1, 400),
      section('Suggested remediation', report.suggested_remediation, 2),
      section(
        'Evidence-backed observations',
        report.observations.map(x => x.text),
        2,
        180,
      ),
      section('Detected errors', report.detected_errors, 3),
      section('Potential root causes', report.potential_root_causes, 2),
    );
    const sources = section(
      'Internal evidence',
      report.internal_evidence.length
        ? 'Verified references to retrieved runbooks and shared history.'
        : 'No internal sources cited.',
    );
    report.internal_evidence.forEach(source => {
      const node = textNode('div', '', 'evidence');
      node.append(
        textNode('strong', source.title),
        excerptNode(source.excerpt),
        textNode('div', `Document ${source.document_id} · Chunk ${source.chunk_id}`, 'source-id'),
      );
      sources.append(node);
    });
    content.append(sources);
    const external = section(
      'External references',
      report.external_references.length
        ? 'Documentation context; not proof of this incident’s root cause.'
        : report.missing_information.find(item => item.startsWith('Official documentation search')) ||
          'No external references were needed.',
    );
    report.external_references.forEach(source => {
      const node = textNode('div', '', 'evidence');
      let url;
      try {
        url = new URL(source.url);
      } catch {
        return;
      }
      if (url.protocol !== 'https:') return;
      const a = textNode('a', source.title);
      a.href = url.href;
      a.target = '_blank';
      a.rel = 'noopener noreferrer';
      node.append(a, excerptNode(source.excerpt));
      external.append(node);
    });
    content.append(external);
    content.append(
      section('Recommended diagnostic actions', report.diagnostic_actions, 2),
      section('Missing information', report.missing_information, 2),
    );
  } else
    content.append(
      textNode(
        'p',
        row.status === 'failed'
          ? row.status_history.at(-1)?.error ||
              'Investigation failed. Check the configured services and start a new investigation.'
          : 'The workflow is collecting context and checking sources. This page updates automatically.',
        'loading',
      ),
    );
  $('review-controls').hidden = row.status !== 'awaiting_review';
  document.querySelector('[data-review="request_revision"]').disabled = row.revision_count >= 2;
  stopPoll();
  if (['pending', 'running'].includes(row.status)) {
    const currentEpoch = epoch;
    poll = setTimeout(
      safe(async () => {
        const updated = await api(`/investigations/${row.id}`);
        if (currentEpoch !== epoch) return;
        showReport(updated);
        if (!['pending', 'running'].includes(updated.status)) await loadHistory();
      }),
      1500,
    );
  }
}
$('new-incident').addEventListener('click', showForm);
$('workspace-nav').addEventListener('click', showForm);
$('delete-incident').addEventListener('click', safe(deleteIncident));
$('refresh').addEventListener('click', safe(loadIncidents));
$('severity-filter').addEventListener(
  'change',
  safe(async () => {
    offset = 0;
    await loadIncidents();
  }),
);
$('prev').addEventListener(
  'click',
  safe(async () => {
    offset = Math.max(0, offset - 8);
    await loadIncidents();
  }),
);
$('next').addEventListener(
  'click',
  safe(async () => {
    offset += 8;
    await loadIncidents();
  }),
);
$('incident-form').addEventListener(
  'submit',
  safe(async event => {
    event.preventDefault();
    const button = event.target.querySelector('button[type=submit]');
    button.disabled = true;
    try {
      const data = Object.fromEntries(new FormData(event.target));
      const item = await api('/incidents', { method: 'POST', body: JSON.stringify(data) });
      event.target.reset();
      offset = 0;
      message('Incident saved. Start an investigation when you are ready.', true);
      await openIncident(item);
    } finally {
      button.disabled = false;
    }
  }),
);
$('screenshot').addEventListener(
  'change',
  safe(async event => {
    const file = event.target.files[0];
    if (!file) return;
    if (file.size > 5 * 1024 * 1024) throw new Error('Screenshot must be at most 5 MB.');
    const body = new FormData();
    body.append('file', file);
    message('Extracting screenshot text…');
    const result = await api('/ocr/extract', { method: 'POST', body });
    $('logs').value = result.text;
    message(result.warning || 'Text extracted. Review and correct it before saving.', !result.warning);
    event.target.value = '';
  }),
);
$('investigate').addEventListener(
  'click',
  safe(async () => {
    $('investigate').disabled = true;
    try {
      const row = await api(`/incidents/${incident.id}/investigations`, {
        method: 'POST',
        body: JSON.stringify({}),
      });
      message('');
      showReport(row);
    } catch (error) {
      $('investigate').disabled = false;
      throw error;
    }
  }),
);
$('investigation-history').addEventListener(
  'change',
  safe(async event => {
    if (event.target.value) showReport(await api(`/investigations/${event.target.value}`));
  }),
);
document.querySelectorAll('[data-review]').forEach(button =>
  button.addEventListener(
    'click',
    safe(async () => {
      const notes = $('review-notes').value;
      if (button.dataset.review === 'request_revision' && !notes.trim())
        throw new Error('Add reviewer notes before requesting a revision.');
      document.querySelectorAll('[data-review]').forEach(node => (node.disabled = true));
      try {
        const row = await api(`/investigations/${investigation.id}/review`, {
          method: 'POST',
          body: JSON.stringify({ decision: button.dataset.review, notes }),
        });
        $('review-notes').value = '';
        showReport(row);
        await loadHistory();
        message('Review saved.', true);
      } finally {
        document.querySelectorAll('[data-review]').forEach(node => (node.disabled = false));
        if (investigation?.revision_count >= 2)
          document.querySelector('[data-review="request_revision"]').disabled = true;
      }
    }),
  ),
);
async function initialize() {
  $('mode').textContent = 'Live analysis';
  showForm();
  await loadIncidents();
}
initialize().catch(error => message(error.message));
