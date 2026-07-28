from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from core.db.models import AgentMemoryProfile


MAX_MEMORY_SUMMARY_CHARS = 4000
MAX_MEMORY_FACTS = 50


def default_memory_profile_payload(agent_id: int) -> dict:
    return {
        "agent_id": agent_id,
        "enabled": False,
        "summary": "",
        "facts": [],
        "preferences": {},
        "updated_at": None,
    }


def memory_profile_payload(profile: AgentMemoryProfile | None, *, agent_id: int | None = None) -> dict:
    if not profile:
        if agent_id is None:
            raise ValueError("agent_id is required for a default memory profile payload")
        return default_memory_profile_payload(agent_id)
    return {
        "agent_id": profile.agent_id,
        "enabled": bool(profile.enabled),
        "summary": profile.summary or "",
        "facts": normalize_facts(profile.facts),
        "preferences": normalize_preferences(profile.preferences),
        "updated_at": profile.updated_at.isoformat() if profile.updated_at else None,
    }


def get_memory_profile(
    db: Session,
    *,
    workspace_id: int,
    user_id: int,
    agent_id: int,
) -> AgentMemoryProfile | None:
    return (
        db.query(AgentMemoryProfile)
        .filter(
            AgentMemoryProfile.workspace_id == workspace_id,
            AgentMemoryProfile.user_id == user_id,
            AgentMemoryProfile.agent_id == agent_id,
        )
        .first()
    )


def upsert_memory_profile(
    db: Session,
    *,
    workspace_id: int,
    user_id: int,
    agent_id: int,
    payload: dict,
) -> AgentMemoryProfile:
    profile = get_memory_profile(db, workspace_id=workspace_id, user_id=user_id, agent_id=agent_id)
    if not profile:
        profile = AgentMemoryProfile(
            workspace_id=workspace_id,
            user_id=user_id,
            agent_id=agent_id,
        )
        db.add(profile)

    if "enabled" in payload:
        profile.enabled = bool(payload["enabled"])
    if "summary" in payload:
        profile.summary = normalize_summary(payload["summary"])
    if "facts" in payload:
        profile.facts = normalize_facts(payload["facts"])
    if "preferences" in payload:
        profile.preferences = normalize_preferences(payload["preferences"])
    profile.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(profile)
    return profile


def delete_memory_profile(
    db: Session,
    *,
    workspace_id: int,
    user_id: int,
    agent_id: int,
) -> bool:
    profile = get_memory_profile(db, workspace_id=workspace_id, user_id=user_id, agent_id=agent_id)
    if not profile:
        return False
    db.delete(profile)
    db.commit()
    return True


def memory_used_event(profile: AgentMemoryProfile | None, *, session_summary_used: bool) -> dict:
    return {
        "enabled": bool(profile.enabled) if profile else False,
        "profile_found": bool(profile),
        "summary_used": bool(profile and profile.enabled and (profile.summary or "").strip()),
        "facts_count": len(normalize_facts(profile.facts)) if profile and profile.enabled else 0,
        "preferences_keys": sorted(normalize_preferences(profile.preferences).keys()) if profile and profile.enabled else [],
        "session_summary_used": bool(session_summary_used),
    }


def format_profile_memory(profile: AgentMemoryProfile | None) -> str:
    if not profile or not profile.enabled:
        return ""
    parts = []
    summary = (profile.summary or "").strip()
    if summary:
        parts.append(f"Long-term memory summary:\n{summary}")
    facts = normalize_facts(profile.facts)
    if facts:
        parts.append("Long-term memory facts:\n" + "\n".join(f"- {item}" for item in facts))
    preferences = normalize_preferences(profile.preferences)
    if preferences:
        lines = [f"- {key}: {value}" for key, value in sorted(preferences.items())]
        parts.append("Long-term memory preferences:\n" + "\n".join(lines))
    return "\n\n".join(parts)


def normalize_summary(value) -> str:
    return str(value or "").strip()[:MAX_MEMORY_SUMMARY_CHARS]


def normalize_facts(value) -> list[str]:
    if not isinstance(value, list):
        return []
    facts = []
    for item in value:
        text = str(item or "").strip()
        if text:
            facts.append(text)
    return facts[:MAX_MEMORY_FACTS]


def normalize_preferences(value) -> dict:
    if not isinstance(value, dict):
        return {}
    normalized = {}
    for key, raw_value in value.items():
        clean_key = str(key or "").strip()
        if not clean_key:
            continue
        clean_value = normalize_preference_value(raw_value)
        if clean_value is not None:
            normalized[clean_key] = clean_value
    return normalized


def normalize_preference_value(value):
    if value is None:
        return None
    if isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, list):
        normalized = []
        for item in value:
            if isinstance(item, (str, int, float, bool)):
                normalized.append(item)
        return normalized
    return None


def auto_update_profile_from_dialog(
    db: Session,
    *,
    workspace_id: int,
    user_id: int,
    agent_id: int,
    user_message: str,
    answer_preview: str,
    provider: object = None,
) -> None:
    """Update the AgentMemoryProfile based on the latest dialog turn.

    Extracts facts and preferences from the user message and AI answer
    by calling the LLM provider, then merges them into the existing profile.
    This runs in a background thread and is designed to be resilient
    to failures.
    """
    profile = get_memory_profile(db, workspace_id=workspace_id, user_id=user_id, agent_id=agent_id)
    if not profile:
        profile = AgentMemoryProfile(
            workspace_id=workspace_id,
            user_id=user_id,
            agent_id=agent_id,
            enabled=True,
            summary='',
            facts=[],
            preferences={},
        )
        db.add(profile)
        db.flush()

    if not profile.enabled:
        # Enable the profile the first time we see dialog
        profile.enabled = True

    _extract_and_update_profile(db, profile, user_message, answer_preview, provider)


def _extract_and_update_profile(
    db: Session,
    profile: AgentMemoryProfile,
    user_message: str,
    answer_preview: str,
    provider: object,
) -> None:
    """Inner helper that calls the LLM to extract memory from the dialog."""
    if provider is None:
        return

    text_for_llm = f'User: {user_message[:600]}\nAssistant: {answer_preview[:600]}'
    current_summary = (profile.summary or '')[:400]
    current_facts = '\n'.join(f'- {f}' for f in normalize_facts(profile.facts)) if profile.facts else '(none)'
    current_prefs = str(dict(profile.preferences or {}))[:400]

    prompt = (
        'Based on the latest dialog turn below, update the user memory profile.\n\n'
        f'Current summary: {current_summary or "(none)"}\n'
        f'Current facts: {current_facts}\n'
        f'Current preferences: {current_prefs}\n\n'
        f'Latest dialog:\n{text_for_llm}\n\n'
        'Respond in JSON format ONLY with this structure:\n'
        '{"summary": "updated concise summary (max 200 chars)", '
        '"new_facts": ["fact1", "fact2"], '
        '"new_preferences": {"key": "value"}}\n'
        'If no update is needed, return an empty JSON: {"summary": "", "new_facts": [], "new_preferences": {}}'
    )

    try:
        if hasattr(provider, 'chat'):
            response = provider.chat([{'role': 'user', 'content': prompt}], temperature=0.1)
        elif hasattr(provider, 'chat_stream'):
            import json
            collected = []
            for token in provider.chat_stream([{'role': 'user', 'content': prompt}], temperature=0.1):
                collected.append(token)
            response = type('_', (), {'content': ''.join(collected)})()
        else:
            return

        if not response or not response.content:
            return

        import json as _json
        content = response.content.strip()
        # Try to extract JSON from markdown code block if present
        if '`json' in content:
            content = content.split('`json')[1].split('`')[0].strip()
        elif '`' in content:
            content = content.split('`')[1].split('`')[0].strip()

        updates = _json.loads(content)
        if not isinstance(updates, dict):
            return

        updated = False
        summary_text = (updates.get('summary') or '').strip()
        if summary_text:
            profile.summary = summary_text[:400]
            updated = True

        new_facts = updates.get('new_facts') or []
        if isinstance(new_facts, list):
            existing_facts = normalize_facts(profile.facts)
            for f in new_facts:
                f_text = str(f).strip()
                if f_text and f_text not in existing_facts:
                    existing_facts.append(f_text)
            if existing_facts != normalize_facts(profile.facts):
                profile.facts = existing_facts[:50]
                updated = True

        new_prefs = updates.get('new_preferences') or {}
        if isinstance(new_prefs, dict):
            existing_prefs = dict(profile.preferences or {})
            for key, val in new_prefs.items():
                if val is not None and str(val).strip():
                    existing_prefs[str(key)] = val
            profile.preferences = existing_prefs
            updated = True

        if updated:
            profile.updated_at = datetime.utcnow()
            db.commit()
    except Exception:
        db.rollback()
