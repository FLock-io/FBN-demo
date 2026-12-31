"""Read Antigravity App's native transcript.jsonl without accessing attachments.

The format has no conversation header. Current-chat identity must be supplied by
an independently verified host adapter. This reader establishes file content
only. Step indexes identify messages within the selected transcript.
"""
from collections import Counter
from datetime import datetime, timezone
import json
import re
import uuid

from .sources import TOKEN_KEYS, opaque, stamp

MAX_BYTES = 32 * 1024 * 1024
_TYPES = {'USER_INPUT', 'PLANNER_RESPONSE', 'GENERIC', 'SYSTEM_MESSAGE', 'ERROR_MESSAGE'}
_STATUSES = {'DONE', 'ERROR', 'RUNNING', 'CANCELED'}
_TOOLS = {'run_command': 'shell', 'view_file': 'read_file', 'list_dir': 'read_file',
          'grep_search': 'read_file', 'find_by_name': 'read_file', 'write_to_file': 'write_file',
          'replace_file_content': 'apply_patch', 'multi_replace_file_content': 'apply_patch',
          'read_file': 'read_file', 'write_file': 'write_file', 'apply_patch': 'apply_patch',
          'edit_file': 'apply_patch', 'shell': 'shell', 'execute_command': 'shell',
          'search_web': 'search', 'browser_subagent': 'browser'}


class AntigravitySessionError(ValueError):
    """Content-free public failure."""
    def __init__(self, code='malformed_source_records', status='deferred'):
        super().__init__(code)
        self.code, self.status = code, status


def records(raw):
    if not isinstance(raw, bytes) or not raw:
        raise AntigravitySessionError('invalid_source_header')
    if len(raw) > MAX_BYTES:
        raise AntigravitySessionError('source_too_large')
    if not raw.endswith(b'\n'):
        raise AntigravitySessionError('incomplete_source_line')
    rows, previous = [], -1
    for line in raw.splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except (ValueError, UnicodeError, RecursionError):
            raise AntigravitySessionError() from None
        if not isinstance(row, dict):
            raise AntigravitySessionError()
        index = row.get('step_index')
        try:
            moment = stamp(row.get('created_at'))
            if moment is not None:
                datetime.fromtimestamp(moment, timezone.utc)
        except (ValueError, OSError, OverflowError):
            raise AntigravitySessionError() from None
        if (type(index) is not int or index <= previous
                or not isinstance(row.get('type'), str) or row['type'] not in _TYPES
                or not isinstance(row.get('status'), str) or row['status'] not in _STATUSES or moment is None
                or not isinstance(row.get('source'), str) or row['source'] not in {'USER_EXPLICIT', 'MODEL', 'SYSTEM'}):
            raise AntigravitySessionError()
        if 'content' in row and not isinstance(row['content'], str):
            raise AntigravitySessionError()
        if 'tool_calls' in row and (not isinstance(row['tool_calls'], list) or any(
                not isinstance(t, dict) or not isinstance(t.get('name'), str) for t in row['tool_calls'])):
            raise AntigravitySessionError()
        if 'truncated_fields' in row and (not isinstance(row['truncated_fields'], list)
                or any(not isinstance(v, str) for v in row['truncated_fields'])):
            raise AntigravitySessionError()
        if row['type'] == 'USER_INPUT' and row['source'] != 'USER_EXPLICIT':
            raise AntigravitySessionError('unsupported_source_context')
        if row['type'] == 'PLANNER_RESPONSE' and row['source'] != 'MODEL':
            raise AntigravitySessionError('unsupported_source_context')
        previous = index
        rows.append((row, moment))
    if not rows:
        raise AntigravitySessionError('invalid_source_header')
    return rows


def user_text(row):
    """Extract only the app's original request, excluding appended host context.

    Native current versions wrap requests and metadata. Plain requests remain
    supported for earlier exports and hand-written fixtures. An envelope prefix
    that cannot be parsed exactly is deferred instead of sent to an evaluator.
    """
    content = row.get('content', '')
    if not isinstance(content, str):
        raise AntigravitySessionError()
    if not content.startswith('<USER_REQUEST>'):
        if '<ADDITIONAL_METADATA>' in content or '<USER_REQUEST>' in content or '<USER_SETTINGS_CHANGE>' in content:
            raise AntigravitySessionError('malformed_user_envelope')
        return content
    match = re.fullmatch(r'<USER_REQUEST>\n?([\s\S]*?)\n?</USER_REQUEST>([\s\S]*)', content)
    if not match:
        raise AntigravitySessionError('malformed_user_envelope')
    request, tail = match.groups()
    while tail.strip():
        metadata = re.match(r'\s*<(ADDITIONAL_METADATA|USER_SETTINGS_CHANGE)>[\s\S]*?</\1>', tail)
        if metadata is None:
            raise AntigravitySessionError('malformed_user_envelope')
        tail = tail[metadata.end():]
    return request


def is_fbn_invocation(text):
    """Recognize direct skill invocations and explicit read-and-follow requests."""
    return bool(re.match(
        r'^[/\$]fbn-session-analysis(?:-antigravity)?(?:\s|$)|'
        r'^(?:(?:can|could|would) you\s+)?(?:please\s+)?(?:run|invoke|use|call)\s+(?:the\s+)?'
        r'(?:[/\$]?fbn-session-analysis-antigravity\b|fbn[- ]session[- ]analysis(?: skill)?[.!]?$)|'
        r'^(?:please\s+)?read\b[^\n]{0,1200}fbn-session-analysis-antigravity/SKILL\.md\b'
        r'[^\n]{0,300}\b(?:follow|execute|run|use)\b', text.strip(), re.I))


def _control_reply(text):
    # Only standalone replies after an invocation are controls. "No, change
    # the layout" and "Normally..." are work even when a review preceded them.
    return bool(re.fullmatch(
        r"(?:yes|no|skip|positive|neutral|negative|[1-5]|upload|don't upload|decline|ask|auto|never|"
        r"(?:yes|no|skip)[, /]+(?:positive|neutral|negative|skip)[, /]+(?:[1-5]|skip))"
        r"[.!]?", text.strip(), re.I))


def _iso(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat(timespec='milliseconds')


def _number(value):
    return value if type(value) is int and value >= 0 else None


def _sum(values):
    found = [v for v in values if v is not None]
    return sum(found) if found else None


def _usage(row):
    # App 2.39 reports fresh input and cache reads separately. FBN counts
    # cache reads within input. A missing component gives only a lower bound.
    fresh, cached = _number(row.get('input_tokens')), _number(row.get('cache_read_tokens'))
    # Zero cached tokens alone give no measurement of fresh input.
    measured_input = _sum((fresh, cached)) if fresh is not None or cached else None
    return dict(zip(TOKEN_KEYS, (measured_input, cached, _number(row.get('output_tokens')), None, None)))


def _totals(rows):
    return {k: _sum(r[k] for r in rows) for k in TOKEN_KEYS}


def _coverage(resources):
    return {'status': 'unavailable' if all(v is None for v in resources.values()) else 'partial_lower_bound'}


def read_session(raw, physical_fingerprint, *, cutoff=None, source_key=None):
    """Read a selected transcript, excluding FBN control turns and hidden content.

    A cutoff is a Unix timestamp. It excludes subsequent rows and unfinished
    work. A complete selected file ending in unfinished work is deferred.
    """
    rows = records(raw)
    turns, current = [], None
    for row, moment in rows:
        if cutoff is not None and moment >= cutoff:
            break
        kind, source = row['type'], row['source']
        if kind == 'USER_INPUT':
            if source != 'USER_EXPLICIT':
                continue
            text = user_text(row)
            invocation = is_fbn_invocation(text)
            control = invocation or bool(current and current['control'] and _control_reply(text))
            if current is None or current['status'] is not None or invocation or current['control']:
                current = {'rows': [], 'status': None, 'start': moment, 'end': moment, 'control': control}
                turns.append(current)
            current['rows'].append((row, moment))
        elif kind == 'PLANNER_RESPONSE' and source == 'MODEL':
            # History beginning with an assistant is incomplete, never an invented task.
            if current is None:
                continue
            current['rows'].append((row, moment))
            if row['status'] in {'ERROR', 'CANCELED'}:
                current['status'] = 'interrupted'
            elif (row['status'] == 'DONE' and not row.get('tool_calls')
                  and 'tool_calls' not in row.get('truncated_fields', []) and row.get('content', '').strip()):
                current['status'] = 'completed'
            else:
                current['status'] = None
        elif (kind == 'ERROR_MESSAGE' and row['status'] in {'ERROR', 'CANCELED'}
              or kind == 'GENERIC' and row['status'] == 'CANCELED') and current is not None:
            current['status'] = 'interrupted'
        if current is not None:
            current['end'] = moment
    eligible = [turn for turn in turns if not turn['control']]
    if eligible and eligible[-1]['status'] is None:
        if cutoff is None:
            raise AntigravitySessionError('unfinished_work')
        eligible.pop()
    if any(turn['status'] is None for turn in eligible):
        raise AntigravitySessionError('ambiguous_turn_boundary')
    if not eligible:
        raise AntigravitySessionError('no_eligible_work')
    # No chat header exists. Anchor private references to the selected source
    # and first event across appends. Content hashes still check exact versions.
    anchor = source_key or physical_fingerprint
    identity = str(uuid.uuid5(uuid.NAMESPACE_URL, 'fbn-antigravity:' + anchor + ':' + rows[0][0]['created_at']))
    dialogue, tools, segments, usages, tool_events = [], Counter(), [], [], []
    human_count = 0
    partial_history = rows[0][0]['step_index'] != 0 or any(
        b[0]['step_index'] != a[0]['step_index'] + 1 for a, b in zip(rows, rows[1:]))
    complete_tools = not partial_history
    statuses = Counter()
    for number, turn in enumerate(eligible, 1):
        statuses[turn['status']] += 1
        counted = False
        for row, moment in turn['rows']:
            user = row['type'] == 'USER_INPUT'
            body = user_text(row) if user else row.get('content', '')
            if 'content' in row.get('truncated_fields', []):
                raise AntigravitySessionError('incomplete_source_content')
            if user:
                human_count += 1
            else:
                usage = _usage(row)
                usages.append(usage)
                config = {'effort': 'unknown', 'permission': {}}
                if isinstance(row.get('model'), str) and row['model']:
                    config['model'] = row['model']
                if not segments or segments[-1]['configuration'] != config:
                    segments.append({'configuration': config, 'turns': 0, 'status_counts': Counter(), '_usage': []})
                segment = segments[-1]
                segment['_usage'].append(usage)
                if not counted:
                    segment['turns'] += 1
                    segment['status_counts'][turn['status']] += 1
                    counted = True
                if 'tool_calls' in row.get('truncated_fields', []):
                    complete_tools = False
                for call in row.get('tool_calls', []):
                    name = _TOOLS.get(call['name'], 'other')
                    tools[name] += 1
                    tool_events.append({'turn': number, 'name': name})
            if body.strip():
                dialogue.append({'ref': 'm' + str(len(dialogue) + 1), 'turn': number,
                                 'message_key': opaque(identity, str(row['step_index'])),
                                 'timestamp': _iso(moment), 'role': 'user' if user else 'assistant',
                                 'origin': 'human' if user else 'assistant',
                                 'kind': ('task_request' if human_count == 1 else 'followup') if user else
                                         ('assistant_update' if row.get('tool_calls') else 'assistant_final'),
                                 'text': body, 'attachments': []})
    for segment in segments:
        segment['resources'] = _totals(segment.pop('_usage'))
        segment['resource_coverage'] = _coverage(segment['resources'])
        segment['status_counts'] = dict(segment['status_counts'])
    resources = _totals(usages)
    start, end = eligible[0]['start'], eligible[-1]['end']
    return {'schema': 'fbn-session-summary-1', 'scope': {'type': 'session'}, 'summary_id': identity, 'revision': 1,
            'capture': {'state': 'final', 'source': 'antigravity_transcript', 'source_sha256': physical_fingerprint,
                        'partial_history': partial_history},
            'session': {'started_at': _iso(start), 'ended_at': _iso(end), 'elapsed_minutes': max(0, end-start)/60,
                        'final_status': eligible[-1]['status'], 'interval_complete': True, 'status_counts': dict(statuses)},
            'conversation': {'mode': 'detailed', 'messages': dialogue, 'tool_events': tool_events, 'coverage': {'status': 'partial'}},
            'configuration': {'harness': {'name': 'antigravity'}, 'segments': segments,
                              'configurations': list(dict.fromkeys(s['configuration'].get('model', 'unknown') + ' · unknown' for s in segments))},
            'usage': {'turns': len(eligible), 'user_followups': max(0, human_count-1), 'tool_calls': sum(tools.values()) if complete_tools else None,
                      'tool_names': dict(tools), 'resources': resources, 'resource_coverage': _coverage(resources)}}
