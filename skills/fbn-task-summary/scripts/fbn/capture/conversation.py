"""Private task conversation capture and deliberately simple, inspectable rules."""
import collections
import copy
import hashlib
import json
import re
from datetime import datetime

METHOD = "rules-v2"
FINAL_PHASES = {"final", "final_answer"}
TOOL_TYPES = {"CommandExecution", "McpToolCall", "FileChange", "Extension", "WebSearch"}
SKILL = r"(?:\$?fbn-task-summary\b|(?:FBN-summary-skill|skills[/\\]fbn-task-summary)(?:[/\\]SKILL\.md)?|fbn\s+(?:task\s+)?summary\s+skill|fbn_summary\.py)"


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
    """Return substantive text/origin; host-injected bodies never become prompts."""
    if '<codex_internal_context source="goal">' in text:
        objective = re.search(r"<objective>\s*(.*?)\s*</objective>", text, re.S)
        return (objective.group(1), "user_provided_goal") if objective else ("", "injected_context")
    if text.lstrip().startswith("<send_user_message_question_reply>"):
        try:
            body = re.search(r"<send_user_message_question_reply>\s*(.*?)\s*</send_user_message_question_reply>", text, re.S).group(1)
            replies = json.loads(body)
            return "\n".join("Question: %s\nAnswer: %s" % (r.get("question", ""), r.get("answer", "")) for r in replies), "question_answer"
        except (ValueError, AttributeError, TypeError):
            return text, "question_answer"
    if "## My request:" in text:
        text = text.split("## My request:", 1)[1]
    elif text.lstrip().startswith(("# AGENTS.md instructions", "<environment_context>", "<INSTRUCTIONS>")):
        return "", "injected_context"
    for tag in ("in-app-browser-context", "external_codex_apps_open_page", "environment_context"):
        text = re.sub(r"<%s\b[^>]*>.*?</%s>" % (tag, tag), "", text, flags=re.S)
    text = re.sub(r"<image\b[^>]*>\s*</image>", "", text, flags=re.S)
    return text.strip(), "user_message" if text.strip() else "injected_context"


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
    return bool(re.match(r"^(?:yes|no|confirm(?:ed)?|adjust\b|include\b|both\b|skip\b|leave (?:feedback|it)\b|"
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
                                   "completed_at_ms": p.get("completed_at_ms"), "detail": {k: item[k] for k in fields if k in item}})
        elif kind == "response_item" and typ in {"function_call", "custom_tool_call", "function_call_output", "custom_tool_call_output"}:
            fields = ("type", "name", "namespace", "arguments", "input", "output", "status")
            self.tools.append({"turn_id": turn, "timestamp": ts, "offset": offset, "representation": "raw_tool_record",
                               "identity": p.get("call_id") or p.get("id"), "detail": {k: p[k] for k in fields if k in p}})

    def message(self, data, turn, ts, offset, representation):
        text, attachments = plain_content(data.get("content", data.get("text", "")))
        origin = "assistant_message"
        if data["role"] == "user":
            text, origin = user_content(text)
        else:
            # Host memory-citation bookkeeping is not another assistant response.
            text = re.sub(r"<oai-mem-citation>.*?</oai-mem-citation>", "", text, flags=re.S).strip()
        self.messages.append({"turn_id": turn, "timestamp": ts, "offset": offset, "role": data["role"], "text": text,
                              "attachments": attachments, "origin": origin, "phase": data.get("phase"),
                              "representation": representation, "identity": data.get("id")})

    def finish(self):
        # Goal-event updates and goal wrappers are two views of one user objective.
        for goal in self.goals:
            matches = [m for m in self.messages if m["origin"] == "user_provided_goal" and m["text"].strip() == goal["text"].strip()]
            if matches:
                continue
            next_turn = next((turn for offset, turn in self.starts if offset > goal["offset"]), goal["previous_turn"])
            self.messages.append({"turn_id": next_turn, "timestamp": goal["timestamp"], "offset": goal["offset"], "role": "user",
                                  "text": goal["text"].strip(), "attachments": [], "origin": "user_provided_goal", "phase": None,
                                  "representation": "goal_event", "identity": None})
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
            if message["role"] != "user" or message["origin"] == "injected_context":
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
        messages, excluded, users, finals = [], collections.Counter(), [], []
        last_assistant, last_user = None, None
        for source in self.messages:
            if not included(source):
                continue
            if source["origin"] == "injected_context":
                excluded["injected_context"] += 1
                continue
            if source["role"] == "assistant" and source["phase"] not in FINAL_PHASES | {"commentary", None}:
                continue
            if not source["text"] and not source["attachments"]:
                continue
            ref = "m%d" % (len(messages)+1)
            classification = intent(source["text"]) if source["role"] == "user" and users else None
            kind = ("followup" if users else "task_request") if source["role"] == "user" else "assistant_final" if source["phase"] in FINAL_PHASES else "assistant_update"
            stable = hashlib.sha256((str(source["turn_id"])+"\0"+str(source["offset"])).encode()).hexdigest()[:24]
            message = {"ref": ref, "message_key": stable, "turn": selected[source["turn_id"]], "timestamp": source["timestamp"],
                       "role": source["role"], "kind": kind, "origin": source["origin"], "text": source["text"],
                       "attachments": copy.deepcopy(source["attachments"]), "classification": classification,
                       "responds_to": last_assistant if source["role"] == "user" else last_user}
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
        return {"mode": "detailed", "classification_method": METHOD, "messages": messages, "tool_events": tools,
                "user_reactions": [{"message_ref": m["ref"], "responds_to": m["responds_to"], "suggested_intent": m["classification"], "user_reviewed": False} for m in users[1:]],
                "coverage": {"status": "recorded_messages", "user_instructions": len(users), "assistant_messages": len(messages)-len(users),
                             "assistant_finals": len(finals), "attachment_references": sum(len(m["attachments"]) for m in messages),
                             "tool_event_scope": "typed_operations_with_raw_fallback", "excluded_context_records": sum(excluded.values()),
                             "limitations": ["Rule-based origin and intent classification can be wrong.", "Only retained local records are available; attachments are references, not extracted contents.", "Tool details retain source truncation and do not establish complete nested or delegated coverage."]}}


def describe(conversation):
    users = [m for m in conversation["messages"] if m["role"] == "user"]
    finals = [m for m in conversation["messages"] if m["kind"] == "assistant_final"]
    return {"source": "recorded_messages", "objective": users[0]["text"] if users else None,
            "requirements": [m["text"] for m in users[1:]], "work_summary": "\n\n".join(m["text"] for m in finals) or None,
            "request_refs": [m["ref"] for m in users], "output_refs": [m["ref"] for m in finals]}
