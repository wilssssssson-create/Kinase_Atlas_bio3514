CREATE TABLE species (
    taxon_id integer PRIMARY KEY CHECK (taxon_id > 0),
    scientific_name text NOT NULL CHECK (scientific_name <> ''),
    common_name text
);

CREATE TABLE import_batch (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    fingerprint text NOT NULL UNIQUE CHECK (fingerprint ~ '^[a-f0-9]{64}$'),
    acquired_at timestamptz NOT NULL,
    imported_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    input_annotations integer NOT NULL CHECK (input_annotations >= 0),
    inserted_annotations integer NOT NULL DEFAULT 0 CHECK (inserted_annotations >= 0),
    updated_annotations integer NOT NULL DEFAULT 0 CHECK (updated_annotations >= 0),
    duplicate_annotations integer NOT NULL DEFAULT 0 CHECK (duplicate_annotations >= 0),
    unchanged_annotations integer NOT NULL DEFAULT 0 CHECK (unchanged_annotations >= 0),
    rejected_annotations integer NOT NULL DEFAULT 0 CHECK (rejected_annotations >= 0),
    withdrawn_annotations integer NOT NULL DEFAULT 0 CHECK (withdrawn_annotations >= 0)
);

CREATE TABLE import_source (
    batch_id bigint NOT NULL REFERENCES import_batch(id),
    name text NOT NULL CHECK (name IN ('uniprot', 'quickgo', 'ontology')),
    url text NOT NULL,
    version text NOT NULL,
    file_name text NOT NULL,
    sha256 text NOT NULL CHECK (sha256 ~ '^[a-f0-9]{64}$'),
    request_details jsonb NOT NULL CHECK (jsonb_typeof(request_details) = 'object'),
    PRIMARY KEY (batch_id, name)
);

CREATE TABLE import_rejection (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    batch_id bigint NOT NULL REFERENCES import_batch(id),
    entity_type text NOT NULL CHECK (entity_type IN ('mapping', 'annotation')),
    source_id text,
    reason text NOT NULL,
    source_row jsonb NOT NULL
);

CREATE TABLE gene (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    namespace text NOT NULL CHECK (namespace IN ('HGNC', 'UniProtKB-gene')),
    source_id text NOT NULL CHECK (source_id <> ''),
    taxon_id integer NOT NULL REFERENCES species(taxon_id),
    symbol text NOT NULL CHECK (btrim(symbol) <> ''),
    UNIQUE (namespace, source_id)
);

CREATE TABLE gene_alias (
    gene_id bigint NOT NULL REFERENCES gene(id),
    alias text NOT NULL CHECK (btrim(alias) <> ''),
    batch_id bigint NOT NULL REFERENCES import_batch(id),
    PRIMARY KEY (gene_id, alias)
);

CREATE TABLE protein (
    accession text PRIMARY KEY CHECK (accession ~ '^[A-Z0-9]{6}([A-Z0-9]{4})?$'),
    entry_name text NOT NULL UNIQUE CHECK (entry_name <> ''),
    protein_name text NOT NULL CHECK (protein_name <> ''),
    taxon_id integer NOT NULL REFERENCES species(taxon_id),
    batch_id bigint NOT NULL REFERENCES import_batch(id)
);

CREATE TABLE gene_protein (
    gene_id bigint NOT NULL REFERENCES gene(id),
    accession text NOT NULL REFERENCES protein(accession),
    mapping_rule text NOT NULL CHECK (mapping_rule IN ('UniProtKB HGNC xref', 'UniProtKB named gene')),
    batch_id bigint NOT NULL REFERENCES import_batch(id),
    PRIMARY KEY (gene_id, accession)
);

CREATE VIEW current_protein AS
    SELECT * FROM protein WHERE batch_id = (SELECT max(id) FROM import_batch);
CREATE VIEW current_gene_protein AS
    SELECT * FROM gene_protein WHERE batch_id = (SELECT max(id) FROM import_batch);
CREATE VIEW current_gene_alias AS
    SELECT * FROM gene_alias WHERE batch_id = (SELECT max(id) FROM import_batch);

CREATE TABLE go_term (
    go_id text PRIMARY KEY CHECK (go_id ~ '^GO:[0-9]{7}$'),
    label text NOT NULL CHECK (label <> ''),
    aspect text NOT NULL CHECK (aspect IN ('MF', 'BP', 'CC')),
    batch_id bigint NOT NULL REFERENCES import_batch(id)
);

CREATE TABLE annotation (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_key text NOT NULL UNIQUE CHECK (source_key <> ''),
    accession text NOT NULL REFERENCES protein(accession),
    go_id text NOT NULL REFERENCES go_term(go_id),
    relation text,
    is_negative boolean NOT NULL,
    evidence_code text CHECK (evidence_code ~ '^[A-Z]{2,4}$'),
    eco_id text CHECK (eco_id ~ '^ECO:[0-9]{7}$'),
    reference_id text,
    assigned_by text,
    evidence_date date,
    with_from jsonb,
    extensions jsonb,
    batch_id bigint NOT NULL REFERENCES import_batch(id),
    withdrawn_batch_id bigint REFERENCES import_batch(id),
    CHECK (withdrawn_batch_id IS NULL OR withdrawn_batch_id > batch_id)
);

CREATE TABLE annotation_revision (
    annotation_id bigint NOT NULL REFERENCES annotation(id),
    changed_in_batch_id bigint NOT NULL REFERENCES import_batch(id),
    previous_batch_id bigint NOT NULL REFERENCES import_batch(id),
    change_kind text NOT NULL CHECK (change_kind IN ('updated', 'reactivated', 'withdrawn')),
    previous_payload jsonb NOT NULL,
    PRIMARY KEY (annotation_id, changed_in_batch_id),
    CHECK (previous_batch_id < changed_in_batch_id)
);

CREATE VIEW current_annotation AS
    SELECT * FROM annotation WHERE withdrawn_batch_id IS NULL;

CREATE TABLE app_user (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    username text NOT NULL UNIQUE CHECK (username ~ '^[a-zA-Z0-9_-]{1,40}$'),
    password_hash text NOT NULL
);

CREATE TABLE gene_set (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner_id bigint NOT NULL REFERENCES app_user(id),
    name text NOT NULL CHECK (name = btrim(name) AND char_length(name) BETWEEN 1 AND 80),
    description text CHECK (char_length(description) <= 500),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (owner_id, name)
);

CREATE TABLE gene_set_member (
    set_id bigint NOT NULL REFERENCES gene_set(id) ON DELETE CASCADE,
    gene_id bigint NOT NULL REFERENCES gene(id),
    added_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (set_id, gene_id)
);

CREATE INDEX gene_symbol_lookup ON gene (lower(symbol));
CREATE INDEX gene_alias_lookup ON gene_alias (lower(alias), gene_id);
CREATE INDEX protein_entry_name_lookup ON protein (lower(entry_name));
CREATE INDEX mapping_accession_lookup ON gene_protein (accession, gene_id);
CREATE INDEX annotation_accession_current ON annotation (accession, id) WHERE withdrawn_batch_id IS NULL;
CREATE INDEX annotation_go_positive ON annotation (go_id, accession)
    WHERE withdrawn_batch_id IS NULL AND NOT is_negative;
CREATE INDEX annotation_go_fk ON annotation (go_id);
CREATE INDEX annotation_accession_fk ON annotation (accession);
CREATE INDEX rejection_batch_lookup ON import_rejection (batch_id, id);
CREATE INDEX member_gene_fk ON gene_set_member (gene_id);
