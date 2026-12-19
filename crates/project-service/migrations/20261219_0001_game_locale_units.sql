-- CATs game_locale_units（per CATs-DD-MOD-003 §10.1 / Sprint 4 T-38）
-- 挂载于既有 project_db，避免为低频域新增独立 PG 实例。
CREATE TABLE IF NOT EXISTS game_locale_units (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    engine TEXT NOT NULL CHECK (engine IN ('unity','unreal','godot')),
    engine_version_hint TEXT,
    unit_id TEXT NOT NULL,
    source_text TEXT NOT NULL,
    context_hint TEXT,
    placeholders JSONB NOT NULL DEFAULT '[]',
    plural_spec JSONB,
    ui_constraint JSONB,
    rich_text_dialect TEXT NOT NULL DEFAULT 'none',
    engine_meta JSONB NOT NULL DEFAULT '{}',
    content_hash TEXT NOT NULL,
    source_file_path TEXT,
    source_location TEXT,
    tm_id UUID,
    orphaned_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (project_id, engine, unit_id)
);
CREATE INDEX IF NOT EXISTS idx_glu_project_engine ON game_locale_units(project_id, engine);
CREATE INDEX IF NOT EXISTS idx_glu_content_hash ON game_locale_units(project_id, content_hash);
CREATE INDEX IF NOT EXISTS idx_glu_tm_id ON game_locale_units(tm_id) WHERE tm_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_glu_orphaned ON game_locale_units(orphaned_at) WHERE orphaned_at IS NOT NULL;
