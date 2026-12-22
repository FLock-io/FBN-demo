"""Deterministic model/effort activity counts from saved summary metadata."""
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone as datetime_timezone
from hashlib import sha256
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import json

from fbn.session_analysis.output_policy import SHANGHAI


WINDOWS = (7, 30, 60)


def timestamp(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        return parsed if parsed.utcoffset() is not None else None
    except ValueError:
        return None


def positive_integer(value):
    return type(value) is int and value > 0


def extract_work_turn_activity(summary):
    """Expand the summary's ordered configuration segments without reading text.

    Turn ordinals refer to selected parent work turns, not individual messages.
    Missing ordinals are never compacted, which would shift configuration changes.
    """
    issues, messages, tools = [], defaultdict(list), defaultdict(list)
    conversation = summary.get('conversation', {})
    observed = set()
    for name, destination in (('messages', messages), ('tool_events', tools)):
        for event in conversation.get(name, []):
            turn = event.get('turn')
            if not positive_integer(turn):
                continue
            observed.add(turn)
            parsed = timestamp(event.get('timestamp'))
            if parsed is not None:
                destination[turn].append(parsed)
    expected = summary.get('usage', {}).get('turns')
    if not positive_integer(expected):
        expected = None
        issues.append('recorded_turn_count_unavailable')
    segments = summary.get('configuration', {}).get('segments', [])
    valid_segments = bool(segments) and all(isinstance(s, dict) and positive_integer(s.get('turns'))
                                          and isinstance(s.get('configuration'), dict) for s in segments)
    segment_turns = sum(s['turns'] for s in segments) if valid_segments else None
    if expected is None and segment_turns is not None:
        expected = segment_turns
    if expected is not None and expected > 100000:
        raise ValueError('Work-turn count exceeds the supported input bound')
    ordinals = list(range(1, expected + 1)) if expected is not None else sorted(observed)
    configurations = {}
    if valid_segments and segment_turns == expected:
        ordinal = 1
        for segment in segments:
            config = segment['configuration']
            pair = tuple(config.get(key).strip() if isinstance(config.get(key), str) and config[key].strip()
                         else 'unknown' for key in ('model', 'effort'))
            for _ in range(segment['turns']):
                configurations[ordinal] = pair
                ordinal += 1
    else:
        issues.append('configuration_segments_missing_or_turn_count_mismatch')
    if set(observed) - set(ordinals):
        issues.append('out_of_range_turn_ordinals')
    turns = []
    for ordinal in ordinals:
        clocks = messages.get(ordinal) or tools.get(ordinal) or []
        model, effort = configurations.get(ordinal, ('unknown', 'unknown'))
        turns.append({'turn': ordinal, 'model': model, 'reasoning_effort': effort,
                      'first_observed_at': min(clocks).isoformat() if clocks else None,
                      'timestamp_basis': 'first_retained_message' if messages.get(ordinal) else
                                         'first_retained_tool_event' if clocks else 'unavailable',
                      'configuration_basis': 'ordered_configuration_segments' if ordinal in configurations else 'unavailable'})
    return {'schema': 'fbn-work-turn-activity-1', 'recorded_turns': expected,
            'turns': turns, 'issues': issues}


def activity_for_record(record):
    if 'work_turn_activity' in record:
        return record['work_turn_activity']
    # Backward compatibility: reporting existing model judgments needs no model run.
    raw = Path(record['source']['path']).read_bytes()
    if sha256(raw).hexdigest() != record['source']['file_sha256']:
        raise ValueError('source_fingerprint_changed')
    return extract_work_turn_activity(json.loads(raw))


def build_configuration_activity(records, as_of=None, timezone='Asia/Shanghai'):
    if as_of is None:
        endpoint = datetime.now(datetime_timezone.utc)
    else:
        endpoint = timestamp(as_of) if isinstance(as_of, str) else as_of
        if not isinstance(endpoint, datetime) or endpoint.utcoffset() is None:
            raise ValueError('as_of must be an ISO timestamp with a timezone offset')
    try:
        zone = SHANGHAI if timezone == str(SHANGHAI) else ZoneInfo(timezone)
    except ZoneInfoNotFoundError as error:
        raise ValueError('Unknown reporting timezone') from error
    endpoint = endpoint.astimezone(zone)
    ledgers, coverage, seen = [], [], set()
    configurations = set()
    for record in records:
        identity = record['source']['summary_id']
        if identity in seen:
            raise ValueError('Duplicate session identity in configuration activity')
        seen.add(identity)
        try:
            ledger = activity_for_record(record)
            turns = ledger['turns']
            configurations.update((t['model'], t['reasoning_effort']) for t in turns)
            ledgers.append((identity, turns))
            coverage.append({'summary_id': identity, 'source_sha256': record['source']['file_sha256'],
                             'recorded_turns': ledger['recorded_turns'], 'recovered_turns': len(turns),
                             'dated_turns': sum(t['first_observed_at'] is not None for t in turns),
                             'known_configuration_turns': sum(t['model'] != 'unknown' and t['reasoning_effort'] != 'unknown' for t in turns),
                             'issues': ledger['issues']})
        except (OSError, ValueError, KeyError, TypeError) as error:
            coverage.append({'summary_id': identity, 'source_sha256': record['source'].get('file_sha256'),
                             'recorded_turns': record.get('resources', {}).get('turns'), 'recovered_turns': 0,
                             'dated_turns': 0, 'known_configuration_turns': 0,
                             'issues': ['activity_source_unavailable: ' + type(error).__name__]})
    windows = []
    for days in WINDOWS:
        start = (endpoint.astimezone(datetime_timezone.utc) - timedelta(days=days)).astimezone(zone)
        counts, sessions = Counter(), defaultdict(set)
        active_sessions = set()
        for identity, turns in ledgers:
            for turn in turns:
                clock = timestamp(turn['first_observed_at'])
                if clock is not None and start <= clock <= endpoint:
                    pair = (turn['model'], turn['reasoning_effort'])
                    counts[pair] += 1
                    sessions[pair].add(identity)
                    active_sessions.add(identity)
        rows = [{'model': model, 'reasoning_effort': effort, 'work_turns': counts[(model, effort)],
                 'sessions': len(sessions[(model, effort)])} for model, effort in sorted(configurations)]
        windows.append({'days': days, 'start_inclusive': start.isoformat(), 'end_inclusive': endpoint.isoformat(),
                        'work_turns': sum(counts.values()), 'distinct_sessions': len(active_sessions),
                        'session_configuration_occurrences': sum(len(ids) for ids in sessions.values()),
                        'configurations': rows})
    complete = all(c['recorded_turns'] is not None and c['recovered_turns'] == c['recorded_turns'] ==
                   c['dated_turns'] == c['known_configuration_turns'] and not c['issues'] for c in coverage)
    return {'schema': 'fbn-configuration-activity-1', 'as_of': endpoint.isoformat(), 'timezone': timezone,
            'window_definition': 'Rolling elapsed days ending at as_of; both bounds inclusive.',
            'turn_definition': 'One selected parent work turn, regardless of message/tool count or completed/interrupted status.',
            'time_basis': 'First retained message timestamp for the turn; tool timestamp only if no message timestamp is available.',
            'configuration_basis': 'Expand the ordered configuration segments by their recorded turn counts; retain unknowns on mismatch.',
            'session_definition': 'One count per distinct session and configuration with a qualifying turn in the window.',
            'population': 'Only the selected saved-session baseline; not all account activity.',
            'status': 'complete_for_retained_baseline' if complete else 'partial',
            'coverage': {'sessions': len(records),
                         'recorded_turns': sum(c['recorded_turns'] for c in coverage) if all(c['recorded_turns'] is not None for c in coverage) else None,
                         'known_recorded_turn_lower_bound': sum(c['recorded_turns'] or 0 for c in coverage),
                         'recovered_turns': sum(c['recovered_turns'] for c in coverage),
                         'dated_turns': sum(c['dated_turns'] for c in coverage),
                         'known_configuration_turns': sum(c['known_configuration_turns'] for c in coverage),
                         'sessions_with_issues': sum(bool(c['issues']) for c in coverage)},
            'windows': windows, 'session_coverage': coverage,
            'limitations': ['All source histories and model identities are reported snapshots, not independent attestation.',
                            'Missing clocks exclude turns from windows; incomplete configuration mappings remain unknown.',
                            'A session using several configurations contributes once to each, so configuration session counts overlap.',
                            'A parent work turn can contain several user messages; hidden retries and descendant work are not additional captured turns.']}
