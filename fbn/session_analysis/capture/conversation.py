"""Private task conversation capture and deliberately simple, inspectable rules."""
import collections
import base64
import copy
import hashlib
import json
import re
from datetime import datetime
from fbn.session_analysis.capture.instructions import extract_user_content

METHOD = "rules-v3"
CONTENT_POLICY = "text-tools-v1"
IMAGE_OMITTED = "[image bytes omitted]"
IMAGE_DATA = re.compile(r"data:image/[^\s\"'<>\\)]+", re.I)
IMAGE_PREFIX = re.compile(r"(?:iVBORw0KGgo|/9j/|R0lGODlh|R0lGODdh)[A-Za-z0-9+/_-]{12,}={0,2}")
ENCODED_DATA = re.compile(r"[A-Za-z0-9+/_-]{80,}={0,2}")
OUTPUT_FIELDS = ("stdout", "aggregated_output", "formatted_output", "output")


def omit_encoded_image(match):
    """Recognize image file signatures even in bare or truncated encoded output."""
    header = base64.urlsafe_b64decode(match.group()[:32])
    image = header.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"GIF87a", b"GIF89a", b"II*\x00", b"MM\x00*"))
    image = image or header.startswith(b"RIFF") and header[8:12] == b"WEBP"
    return IMAGE_OMITTED if image else match.group()


def compact_content(value):
    """Keep image references and distinct output; never copy encoded image bytes."""
    if isinstance(value, str):
        # Raw tool outputs can themselves be serialized JSON containing image blocks.
        if value.lstrip().startswith(("{", "[")):
            try:
                parsed = json.loads(value)
            except (ValueError, RecursionError):
                pass
            else:
                cleaned = compact_content(parsed)
                if cleaned != parsed:
                    return json.dumps(cleaned, ensure_ascii=False, separators=(",", ":"))
        value = IMAGE_PREFIX.sub(IMAGE_OMITTED, IMAGE_DATA.sub(IMAGE_OMITTED, value))
        return ENCODED_DATA.sub(omit_encoded_image, value)
    if isinstance(value, list):
        return [compact_content(item) for item in value]
    if not isinstance(value, dict):
        return value
    image = value.get("type") in ("image", "input_image", "output_image", "image_url", "localImage", "local_image")
    image = image or "b64_json" in value or any(str(value.get(k, "")).startswith("image/") for k in ("mimeType", "mime_type", "media_type"))
    result = {k: IMAGE_OMITTED if image and k in {"data", "base64", "bytes", "b64_json"} else compact_content(v)
              for k, v in value.items()}
    # Keep stderr separately even when it happens to equal stdout.
    kept, aliases = [], dict(result["output_aliases"]) if isinstance(result.get("output_aliases"), dict) else {}
    for key in OUTPUT_FIELDS:
        if key not in result or not isinstance(result[key], str):
            continue
        match = next((prior for prior in kept if result[prior] == result[key]), None)
        if match:
            aliases[key] = match
            del result[key]
        else:
            kept.append(key)
    if aliases:
        result["output_aliases"] = aliases
    return result


def compact_conversation(conversation):
    result = compact_content(conversation)
    result["content_policy"] = CONTENT_POLICY
    limit = "Embedded image bytes are omitted; identical command-output fields use output_aliases."
    limitations = result.setdefault("coverage", {}).setdefault("limitations", [])
    if limit not in limitations:
        limitations.append(limit)
    return result
FINAL_PHASES = {"final", "final_answer"}
TOOL_TYPES = {"CommandExecution", "McpToolCall", "FileChange", "Extension", "WebSearch"}
SKILL = r"(?:\$?fbn-task-summary\b|(?:FBN-summary-skill|skills[/\\]fbn-task-summary|fbn[/\\]task_summary[/\\]skill)(?:[/\\]SKILL\.md)?|fbn\s+(?:task\s+)?summary\s+skill|fbn_summary\.py)"


def plain_content(content):
    if isinstance(content, str):
        return content, []
    texts, attachments = [], []
    for part in content if isinstance(content, list) else []:
        if not isinstance(part, dict):
            continue
        if isinstance(part.get("text"), str):
            texts.append(part["text"])
        elif part.get("type") in {"image", "input_image", "localImage", "local_image", "file", "input_file", "audio", "input_audio"}:
            item = {k: part[k] for k in ("type", "path", "url", "image_url", "file_id", "filename", "mime_type") if k in part}
            for key in ("url", "image_url"):
                if isinstance(item.get(key), str) and item[key].startswith("data:"):
                    item[key] = "embedded media; bytes not copied"
                elif isinstance(item.get(key), dict):
                    item[key] = {"url": "embedded media; bytes not copied"} if str(item[key].get("url", "")).startswith("data:") else item[key]
            attachments.append(item)
    return "\n".join(texts), attachments


def user_content(text):
    """Compatibility wrapper; detailed extraction decisions live on captured records."""
    result = extract_user_content(text)
    return result["text"], result["origin"]


def skill_invocation(text):
    """A request to run the summarizer, never a mere mention while building it."""
    text = text.strip()
    if re.match(r"^\$fbn-task-summary\b", text, re.I):
        return True
    if re.match(r"^(?:please\s+)?(?:build|implement|update|fix|test|debug|modify|create|improve|extend)\b", text, re.I):
        return False
    # Keep the recognition local to the invocation sentence, including paths.
    return bool(re.match(r"^(?:(?:can|could|would) you\s+)?(?:please\s+)?(?:use|invoke|run|call)\b[^\n!?]{0,800}" + SKILL, text, re.I))


def control_reply(text, origin):
    if origin == "question_answer":
        return True
    return bool(re.match(r"^(?:yes\b|no\b|confirm(?:ed)?\b|adjust\b|include\b|both\b|skip\b|leave (?:feedback|it)\b|"
                         r"(?:please )?(?:save|export|amend|preview) (?:it|this|the summary)\b|"
                         r"outcome\s*[:=]|experience\s*[:=]|reuse\s*[:=]|corrections\s*[:=])", text.strip(), re.I))


def intent(text):
    rules = (
        ("correction", r"\b(?:wrong|incorrect|doesn.t work|not working|please fix|fix (?:it|this|the)|you missed|should have)\b|不对|错误|修正"),
        ("clarification", r"\b(?:to clarify|i mean|what i meant|clarify|in other words)\b|澄清|我的意思"),
        ("new_requirement", r"\b(?:also|add|implement|build|commit|publish|deploy|please (?:create|include|save))\b|增加|实现|提交"),
        ("exploration", r"\b(?:what if|explore|compare|alternatives|could we|how would)\b|比较|探索"),
    )
    for label, pattern in rules:
        if re.search(pattern, text, re.I):
            return {"label": label, "source": "rule_based_poc", "rule": label + "_keywords", "confidence": None}
    return {"label": "unknown", "source": "rule_based_poc", "rule": "no_keyword_match", "confidence": None}


class ConversationCapture:
    """Separate from the companion's metadata store; retains no reasoning items."""
    def __init__(self):
        self.messages, self.tools, self.goals, self.starts = [], [], [], []
        self.current = None

    def add(self, record, offset):
        kind, p = record.get("type"), record.get("payload", {})
        if not isinstance(p, dict):
            return
        typ, ts = p.get("type"), record.get("timestamp")
        if kind == "event_msg" and typ == "task_started":
            self.current = p.get("turn_id")
            self.starts.append((offset, self.current))
        elif kind == "turn_context":
            self.current = p.get("turn_id") or self.current
        turn = p.get("turn_id") or self.current
        if kind == "event_msg" and typ == "thread_goal_updated":
            goal = p.get("goal") or {}
            if isinstance(goal.get("objective"), str) and goal.get("status") == "active":
                self.goals.append({"text": goal["objective"], "timestamp": ts, "offset": offset, "previous_turn": turn})
        if kind == "response_item" and typ == "message" and p.get("role") in {"user", "assistant"}:
            self.message(p, turn, ts, offset, "raw_message")
        elif kind == "event_msg" and typ == "item_completed":
            item = p.get("item") or {}
            if item.get("type") in {"UserMessage", "AgentMessage"}:
                data = dict(item, role="user" if item["type"] == "UserMessage" else "assistant")
                self.message(data, turn, ts, offset, "typed_message")
            elif item.get("type") in TOOL_TYPES:
                fields = ("type", "command", "cwd", "status", "exit_code", "stdout", "stderr", "aggregated_output", "formatted_output",
                          "changes", "server", "tool", "arguments", "result", "duration", "kind", "query", "action", "results")
                self.tools.append({"turn_id": turn, "timestamp": ts, "offset": offset, "representation": "typed_operation",
                                   "identity": item.get("id"), "started_at_ms": p.get("started_at_ms"),
                                   "completed_at_ms": p.get("completed_at_ms"), "detail": compact_content({k: item[k] for k in fields if k in item})})
        elif kind == "response_item" and typ in {"function_call", "custom_tool_call", "function_call_output", "custom_tool_call_output"}:
            fields = ("type", "name", "namespace", "arguments", "input", "output", "status")
            self.tools.append({"turn_id": turn, "timestamp": ts, "offset": offset, "representation": "raw_tool_record",
                               "identity": p.get("call_id") or p.get("id"), "detail": compact_content({k: p[k] for k in fields if k in p})})

    def message(self, data, turn, ts, offset, representation):
        text, attachments = plain_content(data.get("content", data.get("text", "")))
        origin = "assistant_message"
        extraction = None
        if data["role"] == "user":
            extraction = extract_user_content(text, data)
            text, origin = extraction.pop("text"), extraction.pop("origin")
        else:
            # Host memory-citation bookkeeping is not another assistant response.
            text = re.sub(r"<oai-mem-citation>.*?</oai-mem-citation>", "", text, flags=re.S).strip()
        self.messages.append({"turn_id": turn, "timestamp": ts, "offset": offset, "role": data["role"], "text": text,
                              "attachments": attachments, "origin": origin, "phase": data.get("phase"),
                              "representation": representation, "identity": data.get("id"),
                              "extraction": extraction, "source_records": [{
                                  "representation": representation, "byte_offset": offset,
                                  "record_id": data.get("id")}],
                              "message_key": data.get("_message_key")})

    def finish(self):
        # Goal-event updates and goal wrappers are two views of one user objective.
        for goal in self.goals:
            matches = [m for m in self.messages if m["origin"] == "user_provided_goal" and m["text"].strip() == goal["text"].strip()]
            if matches:
                continue
            next_turn = next((turn for offset, turn in self.starts if offset > goal["offset"]), goal["previous_turn"])
            self.messages.append({"turn_id": next_turn, "timestamp": goal["timestamp"], "offset": goal["offset"], "role": "user",
                                  "text": goal["text"].strip(), "attachments": [], "origin": "user_provided_goal", "phase": None,
                                  "representation": "goal_event", "identity": None,
                                  "extraction": {"classification": "user_instruction", "source_kinds": ["goal.internal_context"],
                                      "source_text_sha256": hashlib.sha256(goal["text"].encode()).hexdigest(),
                                      "segments": [{"start": 0, "end": len(goal["text"]), "kind": "user_instruction", "rule": "goal_event_objective"}],
                                      "transformation": None},
                                  "source_records": [{"representation": "goal_event", "byte_offset": goal["offset"], "record_id": None}]})
        result, mirrors, identities = [], {}, {}
        for message in sorted(self.messages, key=lambda m: m["offset"]):
            identity = (message["turn_id"], message["representation"], message["identity"])
            if message["identity"] and identity in identities:
                continue
            signature = (message["turn_id"], message["role"], message["text"], message["phase"] in FINAL_PHASES)
            # Deduplicate only mirrored representations. Repeated human text stays repeated.
            mirror = next((m for m in mirrors.get(signature, []) if message["representation"] not in m["representations"]), None)
            if mirror is not None:
                mirror["representations"].append(message["representation"])
                mirror["source_records"].extend(message.get("source_records", []))
                for attachment in message["attachments"]:
                    if attachment not in mirror["attachments"]:
                        mirror["attachments"].append(attachment)
            else:
                message["representations"] = [message["representation"]]
                result.append(message)
                mirrors.setdefault(signature, []).append(message)
            identities[identity] = True
        self.messages = result
        controls, controlling = set(), False
        for message in result:
            if message["role"] != "user" or message["origin"] in {"injected_context", "unknown"}:
                continue
            if skill_invocation(message["text"]):
                controlling = True
                controls.add(message["turn_id"])
            elif controlling and control_reply(message["text"], message["origin"]):
                controls.add(message["turn_id"])
            else:
                controlling = False
        self.control_turns = controls
        return self

    def project(self, raw_turns, cutoff=None):
        selected = {raw: i+1 for i, raw in enumerate(raw_turns) if raw not in self.control_turns}
        def included(row):
            if row["turn_id"] not in selected:
                return False
            if cutoff and row.get("timestamp"):
                try:
                    return datetime.fromisoformat(row["timestamp"].replace("Z", "+00:00")) <= datetime.fromisoformat(cutoff.replace("Z", "+00:00"))
                except (ValueError, TypeError):
                    pass
            return True
        messages, excluded, users, finals, extraction_records = [], collections.Counter(), [], [], []
        last_assistant, last_user = None, None
        for source in self.messages:
            if not included(source):
                continue
            stable = source.get("message_key") or hashlib.sha256((str(source["turn_id"])+"\0"+str(source["offset"])).encode()).hexdigest()[:24]
            if source["role"] == "user":
                extraction_records.append(dict(copy.deepcopy(source.get("extraction") or {}),
                    message_key=stable, turn=selected[source["turn_id"]],
                    source_records=copy.deepcopy(source.get("source_records", []))))
            if source["origin"] in {"injected_context", "unknown"}:
                excluded[source["origin"]] += 1
                continue
            if source["role"] == "assistant" and source["phase"] not in FINAL_PHASES | {"commentary", None}:
                continue
            if not source["text"] and not source["attachments"]:
                continue
            ref = "m%d" % (len(messages)+1)
            classification = intent(source["text"]) if source["role"] == "user" and users else None
            kind = ("followup" if users else "task_request") if source["role"] == "user" else "assistant_final" if source["phase"] in FINAL_PHASES else "assistant_update"
            message = {"ref": ref, "message_key": stable, "turn": selected[source["turn_id"]], "timestamp": source["timestamp"],
                       "role": source["role"], "kind": kind, "origin": source["origin"], "text": source["text"],
                       "attachments": copy.deepcopy(source["attachments"]), "classification": classification,
                       "responds_to": last_assistant if source["role"] == "user" else last_user,
                       "source_records": copy.deepcopy(source.get("source_records", []))}
            if source.get("extraction"):
                message["extraction"] = copy.deepcopy(source["extraction"])
            messages.append(message)
            if source["role"] == "user":
                users.append(message)
                last_user = ref
            else:
                last_assistant = ref
                if kind == "assistant_final":
                    finals.append(ref)
        typed_turns = {r["turn_id"] for r in self.tools if included(r) and r["representation"] == "typed_operation"}
        tools, seen = [], set()
        for row in self.tools:
            if not included(row) or row["representation"] == "raw_tool_record" and row["turn_id"] in typed_turns:
                continue
            key = (row["turn_id"], row["representation"], row["identity"], row["detail"].get("type"))
            if row["identity"] and key in seen:
                continue
            seen.add(key)
            tools.append(dict({k: copy.deepcopy(v) for k, v in row.items() if k not in {"turn_id", "identity", "offset"}},
                              ref="e%d" % (len(tools)+1), turn=selected[row["turn_id"]]))
        return compact_conversation({"mode": "detailed", "classification_method": METHOD, "messages": messages, "tool_events": tools,
                "extraction_records": extraction_records,
                "user_reactions": [{"message_ref": m["ref"], "responds_to": m["responds_to"], "suggested_intent": m["classification"], "user_reviewed": False} for m in users[1:]],
                "coverage": {"status": "recorded_messages", "user_instructions": len(users), "assistant_messages": len(messages)-len(users),
                             "assistant_finals": len(finals), "attachment_references": sum(len(m["attachments"]) for m in messages),
                             "tool_event_scope": "typed_operations_with_raw_fallback", "excluded_context_records": sum(excluded.values()),
                             "uncertain_user_records": excluded["unknown"],
                             "limitations": ["Rule-based origin and intent classification can be wrong.", "Only retained local records are available; attachments are references, not extracted contents.", "Tool details retain source truncation and do not establish complete nested or delegated coverage."]}})


def describe(conversation):
    users = [m for m in conversation["messages"] if m["role"] == "user" and m["text"].strip()]
    finals = [m for m in conversation["messages"] if m["kind"] == "assistant_final"]
    return {"source": "recorded_messages", "objective": users[0]["text"] if users else None,
            "requirements": [m["text"] for m in users[1:]], "work_summary": "\n\n".join(m["text"] for m in finals) or None,
            "request_refs": [m["ref"] for m in users], "output_refs": [m["ref"] for m in finals]}
