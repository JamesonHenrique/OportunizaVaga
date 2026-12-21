"""Migrations versionadas do Career Core (SQLite WAL, foreign_keys, UTC)."""
from __future__ import annotations

MIGRATIONS: list[tuple[int, str, str]] = [
    (
        1,
        "initial_career_os_core",
        """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS configuration (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL,
    updated_by TEXT NOT NULL DEFAULT 'system'
);

CREATE TABLE IF NOT EXISTS organisations (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    norm_name TEXT NOT NULL UNIQUE,
    sector TEXT,
    city TEXT,
    state TEXT,
    country TEXT DEFAULT 'BR',
    website_url TEXT,
    careers_url TEXT,
    is_local_rn INTEGER NOT NULL DEFAULT 0,
    is_tech INTEGER,
    hiring_hypothesis TEXT,
    evidence_notes TEXT,
    first_seen_at TEXT NOT NULL,
    last_verified_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS aliases (
    id TEXT PRIMARY KEY,
    organisation_id TEXT NOT NULL,
    alias TEXT NOT NULL,
    norm_alias TEXT NOT NULL,
    source TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(organisation_id, norm_alias),
    FOREIGN KEY (organisation_id) REFERENCES organisations(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS contacts (
    id TEXT PRIMARY KEY,
    organisation_id TEXT,
    name TEXT NOT NULL,
    role TEXT,
    contact_type TEXT NOT NULL,
    channel TEXT,
    public_url TEXT,
    source TEXT NOT NULL,
    permission_status TEXT NOT NULL DEFAULT 'PUBLIC_READONLY',
    opt_out INTEGER NOT NULL DEFAULT 0,
    opt_out_at TEXT,
    notes TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (organisation_id) REFERENCES organisations(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS sources (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL,
    base_url TEXT,
    policy_status TEXT NOT NULL DEFAULT 'ALLOWED',
    rate_limit_rpm INTEGER,
    enabled INTEGER NOT NULL DEFAULT 1,
    notes TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS source_health (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id TEXT NOT NULL,
    state TEXT NOT NULL,
    evidence TEXT,
    error_category TEXT,
    retry_after TEXT,
    circuit_open_until TEXT,
    observed_at TEXT NOT NULL,
    FOREIGN KEY (source_id) REFERENCES sources(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS opportunities (
    id TEXT PRIMARY KEY,
    organisation_id TEXT,
    title TEXT NOT NULL,
    company_name TEXT,
    area TEXT,
    seniority TEXT,
    location TEXT,
    work_mode TEXT DEFAULT 'DESCONHECIDO',
    eligibility_br_rn TEXT DEFAULT 'UNKNOWN',
    required_reqs_json TEXT NOT NULL DEFAULT '[]',
    preferred_reqs_json TEXT NOT NULL DEFAULT '[]',
    salary_text TEXT,
    benefits_text TEXT,
    schedule_text TEXT,
    canonical_url TEXT,
    portal_name TEXT,
    portal_job_id TEXT,
    published_at TEXT,
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    last_verified_at TEXT,
    deadline_at TEXT,
    verification_status TEXT NOT NULL DEFAULT 'LEAD',
    lifecycle_status TEXT NOT NULL DEFAULT 'NEW',
    confidence REAL,
    risks_json TEXT NOT NULL DEFAULT '[]',
    unknowns_json TEXT NOT NULL DEFAULT '[]',
    origin_agent TEXT,
    evidence TEXT,
    is_fixture INTEGER NOT NULL DEFAULT 0,
    gupy_blocked INTEGER NOT NULL DEFAULT 0,
    dedup_key TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (organisation_id) REFERENCES organisations(id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS idx_opp_dedup ON opportunities(dedup_key);
CREATE INDEX IF NOT EXISTS idx_opp_canon_url ON opportunities(canonical_url);
CREATE INDEX IF NOT EXISTS idx_opp_status ON opportunities(verification_status, lifecycle_status);

CREATE TABLE IF NOT EXISTS source_observations (
    id TEXT PRIMARY KEY,
    opportunity_id TEXT,
    source_name TEXT NOT NULL,
    source_url TEXT,
    agent TEXT,
    run_id TEXT,
    payload_hash TEXT NOT NULL,
    raw_summary_json TEXT NOT NULL,
    published_at_declared TEXT,
    observed_at TEXT NOT NULL,
    FOREIGN KEY (opportunity_id) REFERENCES opportunities(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_obs_opp ON source_observations(opportunity_id);

CREATE TABLE IF NOT EXISTS application_channels (
    id TEXT PRIMARY KEY,
    opportunity_id TEXT NOT NULL,
    name TEXT NOT NULL,
    url TEXT,
    resolved_url TEXT,
    verification TEXT NOT NULL DEFAULT 'NAO_CONFIRMADO',
    is_gupy INTEGER NOT NULL DEFAULT 0,
    blocked_reason TEXT,
    evidence TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (opportunity_id) REFERENCES opportunities(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_chan_opp ON application_channels(opportunity_id);

CREATE TABLE IF NOT EXISTS verification_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    opportunity_id TEXT NOT NULL,
    verifier TEXT NOT NULL,
    previous_status TEXT,
    new_status TEXT NOT NULL,
    recency_bucket TEXT,
    evidence TEXT,
    checked_at TEXT NOT NULL,
    FOREIGN KEY (opportunity_id) REFERENCES opportunities(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS match_scores (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    opportunity_id TEXT NOT NULL,
    profile_version TEXT NOT NULL DEFAULT 'v1',
    eligible INTEGER NOT NULL,
    review_required INTEGER NOT NULL DEFAULT 0,
    eliminator_reasons_json TEXT NOT NULL DEFAULT '[]',
    total_score INTEGER NOT NULL,
    priority TEXT NOT NULL,
    breakdown_json TEXT NOT NULL,
    scored_at TEXT NOT NULL,
    FOREIGN KEY (opportunity_id) REFERENCES opportunities(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_match_opp ON match_scores(opportunity_id);

CREATE TABLE IF NOT EXISTS decisions (
    id TEXT PRIMARY KEY,
    opportunity_id TEXT NOT NULL,
    decision TEXT NOT NULL,
    priority TEXT,
    rationale TEXT,
    decided_by TEXT NOT NULL,
    decided_at TEXT NOT NULL,
    FOREIGN KEY (opportunity_id) REFERENCES opportunities(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS applications (
    id TEXT PRIMARY KEY,
    opportunity_id TEXT,
    company_name TEXT,
    role_title TEXT,
    portal_name TEXT,
    channel_id TEXT,
    application_url TEXT,
    status TEXT NOT NULL,
    legacy_status TEXT,
    is_gupy_historical INTEGER NOT NULL DEFAULT 0,
    readonly_historical INTEGER NOT NULL DEFAULT 0,
    receipt_ref TEXT,
    submitted_at TEXT,
    applied_date_raw TEXT,
    cv_artifact_id TEXT,
    ats_summary_json TEXT,
    origin TEXT,
    notes TEXT,
    is_fixture INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (opportunity_id) REFERENCES opportunities(id) ON DELETE SET NULL,
    FOREIGN KEY (channel_id) REFERENCES application_channels(id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS idx_app_status ON applications(status);
CREATE INDEX IF NOT EXISTS idx_app_gupy ON applications(is_gupy_historical);

CREATE TABLE IF NOT EXISTS application_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    previous_status TEXT,
    new_status TEXT,
    source TEXT NOT NULL,
    evidence TEXT,
    occurred_at TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    FOREIGN KEY (application_id) REFERENCES applications(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_appev_app ON application_events(application_id);

CREATE TABLE IF NOT EXISTS interviews (
    id TEXT PRIMARY KEY,
    application_id TEXT,
    opportunity_id TEXT,
    stage TEXT NOT NULL,
    scheduled_at TEXT,
    location_or_mode TEXT,
    interviewer_info TEXT,
    status TEXT NOT NULL DEFAULT 'SCHEDULED',
    feedback TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (application_id) REFERENCES applications(id) ON DELETE SET NULL,
    FOREIGN KEY (opportunity_id) REFERENCES opportunities(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS deadlines (
    id TEXT PRIMARY KEY,
    opportunity_id TEXT,
    application_id TEXT,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    due_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'OPEN',
    source TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (opportunity_id) REFERENCES opportunities(id) ON DELETE SET NULL,
    FOREIGN KEY (application_id) REFERENCES applications(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS artifacts (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    opportunity_id TEXT,
    application_id TEXT,
    path TEXT,
    sha256 TEXT,
    version TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    approval_status TEXT NOT NULL DEFAULT 'DRAFT',
    created_at TEXT NOT NULL,
    FOREIGN KEY (opportunity_id) REFERENCES opportunities(id) ON DELETE SET NULL,
    FOREIGN KEY (application_id) REFERENCES applications(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS verified_cv_facts (
    id TEXT PRIMARY KEY,
    section TEXT NOT NULL,
    experience_key TEXT,
    statement TEXT NOT NULL,
    tags_json TEXT NOT NULL DEFAULT '[]',
    provenance TEXT NOT NULL,
    verified INTEGER NOT NULL DEFAULT 1,
    period_start TEXT,
    period_end TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS interview_kits (
    id TEXT PRIMARY KEY,
    opportunity_id TEXT,
    application_id TEXT,
    company_name TEXT,
    role_title TEXT,
    kit_json TEXT NOT NULL,
    artifact_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (opportunity_id) REFERENCES opportunities(id) ON DELETE SET NULL,
    FOREIGN KEY (application_id) REFERENCES applications(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS handoff_runs (
    id TEXT PRIMARY KEY,
    schema_name TEXT NOT NULL,
    agent TEXT NOT NULL,
    run_id TEXT NOT NULL,
    fixture INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL,
    payload_hash TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    coverage_notes TEXT,
    ack_status TEXT NOT NULL,
    accepted_count INTEGER NOT NULL DEFAULT 0,
    duplicate_count INTEGER NOT NULL DEFAULT 0,
    quarantined_count INTEGER NOT NULL DEFAULT 0,
    rejected_count INTEGER NOT NULL DEFAULT 0,
    errors_json TEXT NOT NULL DEFAULT '[]',
    received_at TEXT NOT NULL,
    UNIQUE(agent, run_id, payload_hash)
);

CREATE TABLE IF NOT EXISTS handoff_records (
    id TEXT PRIMARY KEY,
    handoff_run_id TEXT NOT NULL,
    record_key TEXT NOT NULL,
    record_type TEXT NOT NULL,
    disposition TEXT NOT NULL,
    reason TEXT,
    canonical_id TEXT,
    payload_hash TEXT NOT NULL,
    risk_flags_json TEXT NOT NULL DEFAULT '[]',
    raw_sanitized_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (handoff_run_id) REFERENCES handoff_runs(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_hrec_key ON handoff_records(record_key);

CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    dedup_key TEXT UNIQUE,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    priority TEXT NOT NULL DEFAULT 'P2',
    status TEXT NOT NULL DEFAULT 'OPEN',
    owner_agent TEXT,
    opportunity_id TEXT,
    application_id TEXT,
    due_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    queue_name TEXT NOT NULL DEFAULT 'default',
    is_heavy INTEGER NOT NULL DEFAULT 0,
    priority INTEGER NOT NULL DEFAULT 50,
    status TEXT NOT NULL DEFAULT 'QUEUED',
    idempotency_key TEXT NOT NULL UNIQUE,
    payload_json TEXT NOT NULL DEFAULT '{}',
    owner TEXT,
    lease_until TEXT,
    heartbeat_at TEXT,
    retry_after TEXT,
    deadline_at TEXT,
    attempt INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 3,
    external_action INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    error_category TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status, priority, retry_after);

CREATE TABLE IF NOT EXISTS job_attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL,
    attempt INTEGER NOT NULL,
    owner TEXT,
    status TEXT NOT NULL,
    error_category TEXT,
    error_message TEXT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    duration_ms INTEGER,
    FOREIGN KEY (job_id) REFERENCES jobs(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS approvals (
    id TEXT PRIMARY KEY,
    action_type TEXT NOT NULL,
    opportunity_id TEXT,
    application_id TEXT,
    channel_id TEXT,
    payload_hash TEXT NOT NULL,
    package_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'WAIT_APPROVAL',
    requested_at TEXT NOT NULL,
    decided_at TEXT,
    decided_by TEXT,
    decision_note TEXT,
    expires_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_approvals_status ON approvals(status);

CREATE TABLE IF NOT EXISTS audit_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    target_type TEXT,
    target_id TEXT,
    dry_run INTEGER NOT NULL DEFAULT 0,
    details_json TEXT NOT NULL DEFAULT '{}',
    occurred_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_time ON audit_events(occurred_at);

CREATE TABLE IF NOT EXISTS budget_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    provider TEXT NOT NULL,
    model TEXT,
    tokens_in INTEGER DEFAULT 0,
    tokens_out INTEGER DEFAULT 0,
    latency_ms INTEGER DEFAULT 0,
    cost_brl REAL NOT NULL DEFAULT 0.0,
    outcome TEXT NOT NULL,
    error_category TEXT,
    recorded_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS agent_status (
    agent_id TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    role TEXT NOT NULL,
    schedule_hint TEXT,
    status TEXT NOT NULL DEFAULT 'NÃO CONFIGURADO',
    last_run_id TEXT,
    last_success_at TEXT,
    last_delivery_at TEXT,
    last_error TEXT,
    quota_note TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS legacy_id_map (
    legacy_source TEXT NOT NULL,
    legacy_key TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    canonical_id TEXT NOT NULL,
    original_status TEXT,
    imported_at TEXT NOT NULL,
    PRIMARY KEY (legacy_source, legacy_key, entity_type)
);
        """,
    ),
    (
        2,
        "phase2_gateway_dlq_cache_and_indexes",
        """
CREATE TABLE IF NOT EXISTS result_cache (
    cache_key TEXT PRIMARY KEY,
    namespace TEXT NOT NULL,
    input_hash TEXT NOT NULL,
    value_json TEXT NOT NULL,
    prompt_version TEXT,
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_cache_exp ON result_cache(expires_at);

CREATE TABLE IF NOT EXISTS dead_letter_jobs (
    id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    error_category TEXT,
    error_message TEXT,
    payload_json TEXT NOT NULL,
    external_action INTEGER NOT NULL DEFAULT 0,
    replay_count INTEGER NOT NULL DEFAULT 0,
    failed_at TEXT NOT NULL,
    resolved_at TEXT,
    resolution_note TEXT,
    FOREIGN KEY (job_id) REFERENCES jobs(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_dlq_open ON dead_letter_jobs(resolved_at, failed_at);

CREATE TABLE IF NOT EXISTS agent_feedback_exports (
    id TEXT PRIMARY KEY,
    agent_id TEXT NOT NULL,
    feedback_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_fb_agent ON agent_feedback_exports(agent_id, created_at);

CREATE INDEX IF NOT EXISTS idx_opp_area_sen ON opportunities(area, seniority, work_mode);
CREATE INDEX IF NOT EXISTS idx_opp_pub ON opportunities(published_at);
CREATE INDEX IF NOT EXISTS idx_app_submitted ON applications(submitted_at);
CREATE INDEX IF NOT EXISTS idx_org_local ON organisations(is_local_rn, norm_name);
CREATE INDEX IF NOT EXISTS idx_contacts_org ON contacts(organisation_id, opt_out);
CREATE INDEX IF NOT EXISTS idx_hrun_agent_time ON handoff_runs(agent, received_at);
""",
    ),
    (
        3,
        "phase6_agent_hub_client_mailbox",
        """
CREATE TABLE IF NOT EXISTS hub_messages (
    event_id TEXT PRIMARY KEY,
    direction TEXT NOT NULL CHECK (direction IN ('OUT','IN')),
    correlation_id TEXT NOT NULL,
    causation_id TEXT,
    sender TEXT NOT NULL,
    recipient TEXT NOT NULL,
    operation TEXT NOT NULL,
    payload_schema TEXT NOT NULL,
    priority TEXT NOT NULL DEFAULT 'P2',
    subject TEXT,
    body_json TEXT NOT NULL DEFAULT '{}',
    hop_count INTEGER NOT NULL DEFAULT 0,
    idempotency_key TEXT NOT NULL UNIQUE,
    delivery_state TEXT NOT NULL,
    transport TEXT,
    spool_path TEXT,
    risk_flags_json TEXT NOT NULL DEFAULT '[]',
    expires_at TEXT,
    hub_receipt_status TEXT,
    hub_receipt_checked_at TEXT,
    acked_at TEXT,
    created_at TEXT NOT NULL,
    recorded_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_hubmsg_corr ON hub_messages(correlation_id, created_at);
CREATE INDEX IF NOT EXISTS idx_hubmsg_state ON hub_messages(direction, delivery_state);

CREATE TABLE IF NOT EXISTS hub_delegations (
    delegation_id TEXT PRIMARY KEY,
    correlation_id TEXT NOT NULL UNIQUE,
    requester TEXT NOT NULL,
    assignee TEXT NOT NULL,
    title TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('CREATED','QUEUED','DELIVERED','ACCEPTED','RUNNING','COMPLETED','REJECTED','FAILED','EXPIRED','CANCELLED','BLOCKED')),
    depth INTEGER NOT NULL DEFAULT 0,
    parent_delegation_id TEXT,
    deadline_at TEXT,
    result_json TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_hubdel_status ON hub_delegations(status, assignee);
""",
    ),
]
